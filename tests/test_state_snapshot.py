"""bot_manager 状态快照机制单测：GUI 线程只读纯数据，不碰 Rust 对象。"""
import threading
from bot_manager import BotManager


class FakeState:
    """模拟 mjai_bot.state（34 长度 tehai + at_furiten）。"""
    def __init__(self):
        self.tehai = [1] * 34
        self.at_furiten = False
        self.self_riichi_accepted = True


class FakeMjaiBot:
    def __init__(self):
        self.state = FakeState()


class FakeBot:
    def __init__(self):
        self.mjai_bot = FakeMjaiBot()


class FakeKyoku:
    my_tehai = ['1m'] * 13
    my_tsumohai = None


class FakeGS:
    kyoku_state = FakeKyoku()
    seat = 0


def bare_manager():
    bm = object.__new__(BotManager)
    bm.bot = FakeBot()
    bm.game_state = FakeGS()
    bm._state_snapshot = {}
    bm._snapshot_lock = threading.Lock()
    return bm


def test_snapshot_captures_plain_data():
    bm = bare_manager()
    bm._refresh_state_snapshot()
    snap = bm._get_state_snapshot()
    assert snap['tehai'] == [1] * 34
    assert snap['at_furiten'] is False
    assert snap['self_riichi_accepted'] is True
    # snapshot is a copy — mutating it doesn't touch the source
    snap['tehai'][0] = 0
    assert bm.bot.mjai_bot.state.tehai[0] == 1


def test_snapshot_read_is_copy():
    bm = bare_manager()
    bm._refresh_state_snapshot()
    a = bm._get_state_snapshot()
    b = bm._get_state_snapshot()
    assert a == b and a is not b


def test_snapshot_without_bot_is_empty():
    bm = object.__new__(BotManager)
    bm.bot = None
    bm.game_state = None
    bm._state_snapshot = {}
    bm._snapshot_lock = threading.Lock()
    bm._refresh_state_snapshot()
    assert bm._get_state_snapshot() == {}


def test_snapshot_survives_state_disappearing():
    bm = bare_manager()
    bm._refresh_state_snapshot()
    bm.game_state = None
    # GUI 读快照仍可用
    assert bm._get_state_snapshot()['tehai'] == [1] * 34
