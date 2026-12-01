"""回归测试：BotMortalLocal.react_batch 持锁调用 react 不能死锁。

之前 self.lock = threading.Lock()（不可重入），react_batch() 拿锁后
调用 self.react() 再次拿同一把锁 → 永久死锁，BotThread 卡死无输出。
"""
import threading
import time
import pytest


def test_react_batch_does_not_deadlock(monkeypatch):
    from bot.local.bot_local import BotMortalLocal

    # 构造一个不需要真实模型的实例，替换 mjai_bot 为假对象
    bot = object.__new__(BotMortalLocal)
    bot.lock = threading.RLock()

    calls = []

    class FakeEngine:
        pass

    class FakeMjaiBot:
        def __init__(self):
            self.state = None

        def react(self, s):
            import json
            msg = json.loads(s)
            calls.append(msg.get('type'))
            if msg.get('type') == 'tsumo':
                return json.dumps({'type': 'dahai', 'actor': 0, 'pai': '9s'})
            return None

    bot.mjai_bot = FakeMjaiBot()
    bot.ignore_next_turn_self_reach = False

    result = {}
    err = {}

    def run():
        try:
            result['r'] = bot.react_batch([
                {'type': 'start_kyoku', 'scores': [25000]*4},
                {'type': 'tsumo', 'actor': 0, 'pai': 'C'},
            ])
        except Exception as e:
            err['e'] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(timeout=5)

    assert not t.is_alive(), 'react_batch deadlocked (thread still alive after 5s)'
    assert 'e' not in err, err.get('e')
    assert result['r']['pai'] == '9s'
    assert calls == ['start_kyoku', 'tsumo']


def test_lock_is_reentrant():
    """确保源码里用的是 RLock 而非 Lock。"""
    import inspect
    import bot.local.bot_local as mod
    src = inspect.getsource(mod)
    assert 'RLock()' in src, 'lock must be reentrant (RLock)'
