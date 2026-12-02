"""Mortal ONNX 推理引擎（A-1）

用 onnxruntime 替代 torch 做前向，体积从 1.2 GB 降到 ~54 MB。
与 `bot.local.engine.MortalEngine` **接口完全一致**，可直接传给
`libriichi.mjai.Bot(engine, seat)`（它只调用 `engine.react_batch`）。

本模块**不 import torch**，装 onnxruntime 即可运行。
生成文件：`python scripts/export_onnx.py models/mortal_official.pth`
"""
from __future__ import annotations

import json
import os

import numpy as np

from common.log_helper import LOGGER


class OnnxEngine:
    """Mortal 推理引擎（ONNX Runtime 后端）。接口与 MortalEngine 保持一致。"""

    engine_type = 'mortal-onnx'

    def __init__(self, onnx_path: str, meta_path: str | None = None,
                 name: str = 'mortal', device: str = 'auto'):
        """params:
            onnx_path: 导出的 .onnx 文件
            meta_path: 元数据 .json（默认同目录同名）
            device: 'auto'|'cpu'|'cuda' —— 决定 providers
        """
        import onnxruntime as ort   # 延迟导入，避免未安装时影响其它后端

        if not os.path.isfile(onnx_path):
            raise FileNotFoundError(f'ONNX model not found: {onnx_path}')
        self.model_path = onnx_path
        self.name = name

        meta_path = meta_path or os.path.splitext(onnx_path)[0] + '.json'
        self.meta = {}
        if os.path.isfile(meta_path):
            try:
                with open(meta_path, encoding='utf-8') as f:
                    self.meta = json.load(f)
            except Exception as e:
                LOGGER.warning('ONNX meta load failed (%s): %s', meta_path, e)
        self.version = int(self.meta.get('version', 4))
        self.obs_shape = tuple(self.meta.get('obs_shape', (1012, 34)))
        self.action_space = int(self.meta.get('action_space', 46))

        # 引擎属性对齐 MortalEngine（mjai.Bot 可能读取）
        self.is_oracle = False
        self.stochastic_latent = False
        self.enable_amp = False
        self.enable_quick_eval = True
        self.enable_rule_based_agari_guard = False
        self.boltzmann_epsilon = 0
        self.boltzmann_temp = 1
        self.top_p = 1

        providers = self._resolve_providers(ort, device)
        so = ort.SessionOptions()
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(onnx_path, sess_options=so, providers=providers)
        self._input_names = [i.name for i in self.session.get_inputs()]
        LOGGER.info('ONNX engine ready: %s (providers=%s, version=%s)',
                    os.path.basename(onnx_path), providers, self.version)

    @staticmethod
    def _resolve_providers(ort, device: str) -> list:
        available = set(ort.get_available_providers())
        want_cuda = (device == 'cuda') or (device == 'auto' and 'CUDAExecutionProvider' in available)
        if want_cuda and 'CUDAExecutionProvider' in available:
            return ['CUDAExecutionProvider', 'CPUExecutionProvider']
        if device == 'cuda':
            LOGGER.warning('CUDA requested but onnxruntime CUDA provider unavailable; using CPU')
        return ['CPUExecutionProvider']

    # ------------------------------------------------------------------
    # 与 MortalEngine.react_batch 完全一致的契约
    # ------------------------------------------------------------------
    def react_batch(self, obs, masks, invisible_obs):
        """params:
            obs: list of ndarray, each shape = obs_shape (e.g. (1012,34))
            masks: list of ndarray, each shape = (action_space,) bool
            invisible_obs: 仅 oracle 模型使用；本引擎忽略
        returns: (actions, q_out, masks, is_greedy)  —— 与 torch 引擎同构
        """
        obs_np = np.stack(obs, axis=0).astype(np.float32, copy=False)
        mask_np = np.stack(masks, axis=0).astype(bool, copy=False)

        feed = {'obs': obs_np, 'mask': mask_np}
        out = self.session.run(['q_out'], feed)[0]     # (batch, action_space)
        out = np.asarray(out)

        actions = out.argmax(axis=-1).tolist()
        is_greedy = [True] * len(actions)
        # masks 原样返回（与 torch 引擎行为一致：返回输入的 mask 列表）
        masks_out = [np.asarray(m) for m in masks]
        return actions, out.tolist(), masks_out, is_greedy

    def __repr__(self) -> str:
        return f'OnnxEngine({os.path.basename(self.model_path)}, v{self.version})'


def get_onnx_engine(model_file: str, device: str = 'auto', name: str = 'mortal') -> OnnxEngine:
    """便捷构造：优先用 <model>.onnx，找不到则用同名 .pth 换扩展名。"""
    onnx_path = model_file
    if not onnx_path.lower().endswith('.onnx'):
        onnx_path = os.path.splitext(model_file)[0] + '.onnx'
    return OnnxEngine(onnx_path, name=name, device=device)
