"""bot_manager 运行时模式切换请求逻辑单测（用 bare 实例，不启线程）。"""
from bot_manager import BotManager


class FakeSetting:
    enable_mitm = True
    auto_launch_browser = False
    vision_root = ''
    def save_json(self):
        self.saved = True


def bare_manager():
    bm = object.__new__(BotManager)
    bm.st = FakeSetting()
    bm.pending_mode_switch = None
    return bm


def test_request_mode_sets_flag():
    bm = bare_manager()
    bm.request_mode(False)
    assert bm.st.enable_mitm is False
    assert bm.pending_mode_switch is False


def test_duplicate_request_ignored():
    bm = bare_manager()
    bm.request_mode(False)
    bm.pending_mode_switch = None
    bm.request_mode(False)   # 目标与当前一致
    assert bm.pending_mode_switch is None


def test_toggle_back_to_mitm():
    bm = bare_manager()
    bm.request_mode(False)
    bm.pending_mode_switch = None
    bm.request_mode(True)
    assert bm.pending_mode_switch is True
    assert bm.st.enable_mitm is True
