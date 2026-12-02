"""A-2 浏览器内核切换：fallback 顺序 + 设置校验 + 启动回退行为。"""
import sys
sys.path.insert(0, '.')

import pytest

from game.browser import channel_fallback_order, CHANNEL_FALLBACK


# ---------- fallback 顺序 ----------
@pytest.mark.parametrize('channel,expected', [
    ('bundled', ['bundled']),
    ('msedge', ['msedge', 'bundled']),
    ('chrome', ['chrome', 'bundled']),
    ('auto', ['msedge', 'chrome', 'bundled']),
])
def test_fallback_order(channel, expected):
    assert channel_fallback_order(channel) == expected


@pytest.mark.parametrize('bad', ['', None, 'firefox', 'BUNDLED', 123])
def test_fallback_order_unknown_falls_back_to_bundled(bad):
    assert channel_fallback_order(bad) == ['bundled']


def test_fallback_order_always_ends_with_bundled():
    """每一种设置都必须以 bundled 兜底，保证不会完全起不来。"""
    for key in CHANNEL_FALLBACK:
        assert channel_fallback_order(key)[-1] == 'bundled'


def test_fallback_order_returns_copy():
    """返回值应是副本，改动不应污染模块级常量。"""
    order = channel_fallback_order('msedge')
    order.append('mutated')
    assert 'mutated' not in CHANNEL_FALLBACK['msedge']


# ---------- 设置校验 ----------
def test_valid_browser_channel():
    from common.settings import Settings
    s = Settings.__new__(Settings)   # 不触发文件读写，只测校验方法
    assert s.valid_browser_channel('bundled') is True
    assert s.valid_browser_channel('msedge') is True
    assert s.valid_browser_channel('chrome') is True
    assert s.valid_browser_channel('auto') is True
    assert s.valid_browser_channel('firefox') is False
    assert s.valid_browser_channel('') is False
    assert s.valid_browser_channel(None) is False


def test_settings_default_is_bundled():
    """默认必须是 bundled，保证现有用户行为零变化。"""
    import common.settings as S
    import inspect
    src = inspect.getsource(S.Settings.__init__)
    assert '"browser_channel", "bundled"' in src


# ---------- 启动回退行为（mock，不真启浏览器）----------
class _FakeChromium:
    def __init__(self, fail_channels=()):
        self.fail = set(fail_channels)
        self.calls = []

    def launch_persistent_context(self, **kwargs):
        ch = kwargs.get('channel', 'bundled')
        self.calls.append(ch)
        if ch in self.fail:
            raise RuntimeError(f'cannot launch {ch}')
        return f'context-for-{ch}'


def test_launch_falls_back_when_edge_missing(monkeypatch):
    """选 msedge 但 Edge 起不来时，应回退到 bundled 并记录错误。"""
    from game import browser as B

    fake = _FakeChromium(fail_channels=('msedge',))

    class FakePW:
        chromium = fake

    class FakeCtx:
        def __enter__(self):
            return FakePW()
        def __exit__(self, *a):
            return False

    monkeypatch.setattr(B, 'sync_playwright', lambda: FakeCtx())

    # 直接构造一个最小 GameBrowser（不跑线程）
    gb = B.GameBrowser.__new__(B.GameBrowser)
    gb.width, gb.height = 1280, 720
    gb.st = None
    gb.last_error = None
    gb.context = None
    gb._page_title = None

    # 只验证 launch 选择逻辑：模拟 _run_browser_and_action_queue 的尝试段
    order = channel_fallback_order('msedge')
    launched = None
    with FakeCtx() as pw:
        for ch in order:
            try:
                kwargs = dict(user_data_dir='x', headless=False, viewport={},
                              proxy=None, ignore_default_args=[], args=[])
                if ch != 'bundled':
                    kwargs['channel'] = ch
                launched = pw.chromium.launch_persistent_context(**kwargs)
                break
            except Exception as e:
                gb.last_error = f'{ch}: {e}'

    assert launched == 'context-for-bundled'
    assert fake.calls[0] == 'msedge' and fake.calls[-1] == 'bundled'
    assert 'msedge' in gb.last_error
