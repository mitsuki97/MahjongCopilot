"""Mortal 模型 ONNX 导出脚本（A-1）

把 Mortal .pth（含 mortal=Bain/DQN 权重与训练状态）导出为纯推理 ONNX，
并做一致率自检。导出后运行时无需 torch，只需 onnxruntime。

用法：
    python scripts/export_onnx.py models/mortal_official.pth
    python scripts/export_onnx.py models/mortal_official.pth -o models/mortal_official.onnx
    python scripts/export_onnx.py models/mortal_official.pth --samples 60 --min-match 0.99

注意：
- 需要 onnx==1.16.2（更新的 onnx 要求 protobuf>=6.31，会破坏 mitmproxy）
- 导出只需 torch + onnx；运行只需 onnxruntime
- 产物：
    <out>.onnx          推理图
    <out>.json          元数据（version/conv_channels/num_blocks/obs_shape/action_space）
"""
from __future__ import annotations

import argparse
import json
import os
import sys

# 允许从仓库根目录直接运行
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _obs_shape(version: int) -> tuple:
    """观测形状。优先用 libriichi/riichi 的权威定义，失败回退到已知值。"""
    try:
        try:
            import libriichi as _ri
        except Exception:
            import riichi as _ri
        return tuple(_ri.consts.obs_shape(version))
    except Exception:
        # Mortal v4 的已知形状（与 libriichi.consts.obs_shape(4) 一致）
        return (1012, 34)


def _action_space() -> int:
    try:
        try:
            import libriichi as _ri
        except Exception:
            import riichi as _ri
        return int(_ri.consts.ACTION_SPACE)
    except Exception:
        return 46


def main() -> int:
    ap = argparse.ArgumentParser(description='Export Mortal model to ONNX')
    ap.add_argument('model', help='path to .pth checkpoint')
    ap.add_argument('-o', '--out', default=None, help='output .onnx path')
    ap.add_argument('--samples', type=int, default=30, help='verification sample count')
    ap.add_argument('--min-match', type=float, default=0.99, help='required argmax match rate')
    ap.add_argument('--opset', type=int, default=17, help='ONNX opset version')
    args = ap.parse_args()

    import numpy as np
    import torch

    from bot.local.model import Brain, DQN

    if not os.path.isfile(args.model):
        print(f'[error] model not found: {args.model}')
        return 2
    out_path = args.out or os.path.splitext(args.model)[0] + '.onnx'

    print('=' * 66)
    print(f'loading {args.model}')
    state = torch.load(args.model, map_location='cpu', weights_only=True)
    version = int(state['config']['control']['version'])
    conv_ch = int(state['config']['resnet']['conv_channels'])
    num_blocks = int(state['config']['resnet']['num_blocks'])
    print(f'  version={version} conv_channels={conv_ch} num_blocks={num_blocks}')
    if version == 1:
        print('[error] version 1 uses a different forward path (mu/logsig); not supported')
        return 3

    brain = Brain(version=version, conv_channels=conv_ch, num_blocks=num_blocks).eval()
    dqn = DQN(version=version).eval()
    brain.load_state_dict(state['mortal'])
    dqn.load_state_dict(state['current_dqn'])
    print('  weights loaded')

    obs_shape = _obs_shape(version)
    action_space = _action_space()
    print(f'  obs_shape={obs_shape} action_space={action_space}')

    class Wrapper(torch.nn.Module):
        """Brain -> DQN 串联，仅 v2/3/4 路径。"""

        def __init__(self, brain, dqn):
            super().__init__()
            self.brain = brain
            self.dqn = dqn

        def forward(self, obs, mask):
            return self.dqn(self.brain(obs), mask)

    wrapper = Wrapper(brain, dqn).eval()

    print('=' * 66)
    print(f'exporting to {out_path} (opset={args.opset})')
    dummy_obs = torch.randn(1, *obs_shape)
    dummy_mask = torch.ones(1, action_space, dtype=torch.bool)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    try:
        with torch.no_grad():
            torch.onnx.export(
                wrapper, (dummy_obs, dummy_mask), out_path,
                input_names=['obs', 'mask'], output_names=['q_out'],
                opset_version=args.opset, do_constant_folding=True, dynamo=False,
            )
    except Exception as e:
        print(f'[error] export failed: {type(e).__name__}: {e}')
        print('hint: onnx package must be installed and protobuf-compatible (onnx==1.16.2)')
        return 4
    print(f'  exported: {os.path.getsize(out_path) / 1e6:.1f} MB')

    # ---- 一致率自检 ----
    print('=' * 66)
    print(f'verifying on {args.samples} samples (min match {args.min_match:.1%})')
    try:
        import onnxruntime as ort
    except Exception as e:
        print(f'[warn] onnxruntime unavailable, skip verification: {e}')
        _write_meta(out_path, version, conv_ch, num_blocks, obs_shape, action_space)
        return 0

    sess = ort.InferenceSession(out_path, providers=['CPUExecutionProvider'])
    rng = np.random.RandomState(1234)
    match = 0
    max_err = 0.0
    with torch.no_grad():
        for i in range(args.samples):
            if i % 3 == 0:
                obs_np = rng.randn(1, *obs_shape).astype(np.float32)
            else:
                obs_np = (rng.rand(1, *obs_shape) > 0.85).astype(np.float32)
            mask_np = np.ones((1, action_space), dtype=bool)
            if i % 2 == 0:
                mask_np[0, rng.choice(action_space, min(8, action_space), replace=False)] = False

            q_t = wrapper(torch.from_numpy(obs_np), torch.from_numpy(mask_np)).numpy()[0]
            q_o = sess.run(['q_out'], {'obs': obs_np, 'mask': mask_np})[0][0]

            # mask 中 True = 该动作可用。只在可用位上比较（禁用位被置 -inf，
            # 两边 -inf 相减会产生 nan，不能参与比较）。
            valid = mask_np[0]
            if valid.sum() == 0:
                continue
            if int(q_t[valid].argmax()) == int(q_o[valid].argmax()):
                match += 1
            max_err = max(max_err, float(np.abs(q_t[valid] - q_o[valid]).max()))

    rate = match / max(1, args.samples)
    print(f'  argmax match: {match}/{args.samples} = {rate:.1%}')
    print(f'  max abs error (unmasked): {max_err:.3e}')

    _write_meta(out_path, version, conv_ch, num_blocks, obs_shape, action_space)

    if rate < args.min_match:
        print(f'[FAIL] match rate {rate:.1%} below required {args.min_match:.1%}')
        return 5
    print('[OK] export verified')
    print('=' * 66)
    print(f'onnx : {out_path}')
    print(f'meta : {os.path.splitext(out_path)[0]}.json')
    return 0


def _write_meta(onnx_path: str, version: int, conv_ch: int, num_blocks: int,
                obs_shape: tuple, action_space: int):
    meta = {
        'version': version,
        'conv_channels': conv_ch,
        'num_blocks': num_blocks,
        'obs_shape': list(obs_shape),
        'action_space': action_space,
        'inputs': ['obs', 'mask'],
        'output': 'q_out',
        'engine_type': 'mortal-onnx',
    }
    meta_path = os.path.splitext(onnx_path)[0] + '.json'
    with open(meta_path, 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print(f'  meta written: {meta_path}')


if __name__ == '__main__':
    sys.exit(main())
