"""Copilot 测试套件公共 fixtures。

保证测试不依赖真实模型/网络/GUI；需要模型的测试用 mock 或跳过。
"""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def tmp_replay_dir(tmp_path):
    """隔离的牌谱目录，避免污染项目 replays/。"""
    return tmp_path / 'replays'


@pytest.fixture
def sample_hand():
    """一副 13 张的 mjai 手牌。"""
    return ['1m', '2m', '3m', '4m', '5m', '6m', '7m', '8m', '9m', '1p', '2p', '3p', '4p']


@pytest.fixture
def settings_tmp(tmp_path, monkeypatch):
    """在临时目录里构造 Settings，避免写项目 settings.json。"""
    from common.settings import Settings
    monkeypatch.chdir(tmp_path)
    s = Settings('settings.json')
    return s
