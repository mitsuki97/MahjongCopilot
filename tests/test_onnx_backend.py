"""A-1 ONNX 后端：引擎契约、后端选择与回退、元数据。"""
import sys
sys.path.insert(0, '.')

import json
import os
import pytest

np = pytest.importorskip('numpy')


# ---------- OnnxEngine 契约 ----------
def _make_onnx_model(tmp_path, action_space=6, obs_shape=(4, 3)):
    """构造一个极小 ONNX 模型（identity-ish），用于验证引擎契约，无需真模型。

    图: q_out = mask ? obs_flat_padded : -inf
    简化：直接把 mask 转 float 再取负，保证 argmax 与 mask 相关且可预测。
    """
    ort = pytest.importorskip('onnxruntime')
    onnx = pytest.importorskip('onnx')
    from onnx import helper, TensorProto

    # 输入 obs: [batch, *obs_shape], mask: [batch, action_space]
    obs_vi = helper.make_tensor_value_info('obs', TensorProto.FLOAT, [None, *obs_shape])
    mask_vi = helper.make_tensor_value_info('mask', TensorProto.BOOL, [None, action_space])
    out_vi = helper.make_tensor_value_info('q_out', TensorProto.FLOAT, [None, action_space])

    # q_out = Cast(mask) * 1.0  -> 可用位置=1，禁用=0；argmax 落在第一个可用位
    cast = helper.make_node('Cast', ['mask'], ['q_out'], to=TensorProto.FLOAT)
    graph = helper.make_graph([cast], 'stub', [obs_vi, mask_vi], [out_vi])
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid('', 17)])
    model.ir_version = 8
    path = str(tmp_path / 'stub.onnx')
    onnx.save(model, path)
    return path, obs_shape, action_space


def test_onnx_engine_contract(tmp_path):
    """react_batch 必须返回 (actions, q_out, masks, is_greedy) 四元组。"""
    from bot.local.onnx_engine import OnnxEngine

    path, obs_shape, action_space = _make_onnx_model(tmp_path)
    eng = OnnxEngine(path)

    obs = [np.random.randn(*obs_shape).astype(np.float32) for _ in range(2)]
    masks = [np.array([True, False, True, False, True, False]) for _ in range(2)]
    result = eng.react_batch(obs, masks, None)

    assert isinstance(result, tuple) and len(result) == 4
    actions, q_out, masks_out, is_greedy = result
    assert len(actions) == 2
    assert len(q_out) == 2 and len(q_out[0]) == action_space
    assert len(masks_out) == 2
    assert len(is_greedy) == 2
    # mask 为 [T,F,T,F,T,F] -> 第一个可用位 index 0
    assert actions == [0, 0]


def test_onnx_engine_meta(tmp_path):
    from bot.local.onnx_engine import OnnxEngine

    path, obs_shape, action_space = _make_onnx_model(tmp_path)
    meta = {'version': 4, 'obs_shape': list(obs_shape),
            'action_space': action_space, 'conv_channels': 192, 'num_blocks': 40}
    with open(os.path.splitext(path)[0] + '.json', 'w', encoding='utf-8') as f:
        json.dump(meta, f)

    eng = OnnxEngine(path)
    assert eng.version == 4
    assert eng.obs_shape == tuple(obs_shape)
    assert eng.action_space == action_space
    assert eng.is_oracle is False
    assert eng.engine_type == 'mortal-onnx'


def test_onnx_engine_missing_file():
    from bot.local.onnx_engine import OnnxEngine
    with pytest.raises(FileNotFoundError):
        OnnxEngine('no/such/model.onnx')


# ---------- 后端选择与回退 ----------
class _FakeEngine:
    def __init__(self, tag):
        self.tag = tag


def _make_bot(tmp_path, backend, has_onnx, monkeypatch, torch_ok=True, onnx_ok=True):
    """构造 BotMortalLocal，mock 掉两种引擎的构造，观察选了哪个后端。"""
    import bot.local.bot_local as BL

    pth = tmp_path / 'm.pth'
    pth.write_bytes(b'x')
    if has_onnx:
        (tmp_path / 'm.onnx').write_bytes(b'x')
        (tmp_path / 'm.json').write_text('{}', encoding='utf-8')

    calls = []

    def fake_onnx(model_file, device='auto', name='mortal'):
        calls.append('onnx')
        if not onnx_ok:
            raise RuntimeError('onnx boom')
        return _FakeEngine('onnx')

    def fake_torch(model_file, device='auto'):
        calls.append('torch')
        if not torch_ok:
            raise RuntimeError('torch boom')
        return _FakeEngine('torch')

    # get_engine 现在是延迟导入（bot.local.bot_local 内 `from bot.local.engine import get_engine`），
    # 所以必须 patch 到来源模块 bot.local.engine 上。
    import bot.local.engine as EN
    monkeypatch.setattr(EN, 'get_engine', fake_torch, raising=False)
    import bot.local.onnx_engine as OE
    monkeypatch.setattr(OE, 'get_onnx_engine', fake_onnx)

    from common.utils import GameMode
    bot = BL.BotMortalLocal({GameMode.MJ4P: str(pth)}, backend=backend)
    return bot, calls


def test_backend_torch_default(tmp_path, monkeypatch):
    """backend=torch 时即使有 .onnx 也用 torch。"""
    from common.utils import GameMode
    bot, calls = _make_bot(tmp_path, 'torch', has_onnx=True, monkeypatch=monkeypatch)
    assert bot.used_backend[GameMode.MJ4P] == 'torch'
    assert calls == ['torch']


def test_backend_onnx_when_available(tmp_path, monkeypatch):
    from common.utils import GameMode
    bot, calls = _make_bot(tmp_path, 'onnx', has_onnx=True, monkeypatch=monkeypatch)
    assert bot.used_backend[GameMode.MJ4P] == 'onnx'
    assert calls == ['onnx']


def test_backend_auto_prefers_onnx(tmp_path, monkeypatch):
    from common.utils import GameMode
    bot, calls = _make_bot(tmp_path, 'auto', has_onnx=True, monkeypatch=monkeypatch)
    assert bot.used_backend[GameMode.MJ4P] == 'onnx'


def test_backend_auto_without_onnx_uses_torch(tmp_path, monkeypatch):
    from common.utils import GameMode
    bot, calls = _make_bot(tmp_path, 'auto', has_onnx=False, monkeypatch=monkeypatch)
    assert bot.used_backend[GameMode.MJ4P] == 'torch'


def test_backend_onnx_failure_falls_back_to_torch(tmp_path, monkeypatch):
    """onnx 构造失败必须无痛回退 torch，不抛异常。"""
    from common.utils import GameMode
    bot, calls = _make_bot(tmp_path, 'onnx', has_onnx=True,
                           monkeypatch=monkeypatch, onnx_ok=False)
    assert bot.used_backend[GameMode.MJ4P] == 'torch'
    assert calls == ['onnx', 'torch']


def test_onnx_path_helper():
    from bot.local.bot_local import BotMortalLocal
    assert BotMortalLocal._onnx_path_for('models/a.pth').endswith('a.onnx')
    assert BotMortalLocal._onnx_path_for('') is None


def test_settings_model_backend_default():
    import common.settings as S
    import inspect
    src = inspect.getsource(S.Settings.__init__)
    assert '"model_backend", "torch"' in src


def test_valid_model_backend():
    from common.settings import Settings
    s = Settings.__new__(Settings)
    assert s.valid_model_backend('torch') is True
    assert s.valid_model_backend('onnx') is True
    assert s.valid_model_backend('auto') is True
    assert s.valid_model_backend('tensorrt') is False
