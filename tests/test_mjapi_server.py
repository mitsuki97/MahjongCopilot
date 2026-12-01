"""自托管 MJAPI 兼容端点协议测试。

用假 bot 注入 MjapiState，验证 注册/登录/list/start/act/batch/stop 全流程，
以及 MjapiClient 能够真实对接（HTTP 层，不依赖模型文件）。
"""
import json
import threading

import pytest

from mjapi_server import MjapiHandler, MjapiState, MjapiSession
from bot.mjapi.mjapi import MjapiClient
from http.server import ThreadingHTTPServer


class FakeBot:
    def __init__(self):
        self.seen = []

    def react(self, msg):
        self.seen.append(msg)
        if msg.get('type') == 'dahai':
            return {'type': 'dahai', 'actor': msg.get('actor', 0), 'pai': '5m'}
        return None


@pytest.fixture
def server_with_fake_bot():
    state = MjapiState('unused.pth', models=['baseline', 'aggressive'])

    def fake_ensure(self):
        if self.bot is None:
            self.bot = FakeBot()

    original = MjapiSession.ensure_bot
    MjapiSession.ensure_bot = fake_ensure

    class Server(ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True

    httpd = Server(('127.0.0.1', 0), MjapiHandler)
    httpd.mjapi_state = state
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f'http://127.0.0.1:{httpd.server_address[1]}'
    httpd.shutdown()
    httpd.server_close()
    MjapiSession.ensure_bot = original


def test_full_protocol_flow(server_with_fake_bot):
    base = server_with_fake_bot
    c = MjapiClient(base, timeout=3)

    assert c.probe() is True
    assert c.list_models() == ['baseline', 'aggressive']

    reg = c.register('tester')
    assert 'secret' in reg
    c.login('tester', reg['secret'])

    c.start_bot(0, 256, 'baseline')
    act = c.act(0, {'type': 'start_kyoku', 'actor': 0})
    assert act is None

    reaction = c.act(1, {'type': 'dahai', 'actor': 0, 'pai': '1m'})
    assert reaction['pai'] == '5m'

    # 重复 seq 返回缓存动作
    dup = c.act(1, {'type': 'dahai', 'actor': 0, 'pai': '1m'})
    assert dup['pai'] == '5m'

    # batch
    res = c.batch([
        {'seq': 2, 'data': {'type': 'tsumo', 'actor': 0, 'pai': '2m'}},
        {'seq': 3, 'data': {'type': 'dahai', 'actor': 0, 'pai': '3m'}},
    ])
    assert res['pai'] == '5m'

    assert c.get_usage() >= 3
    c.stop_bot()
    c.logout()
    c.close()


def test_trial_login_and_bound_zero(server_with_fake_bot):
    base = server_with_fake_bot
    c = MjapiClient(base, timeout=3)
    token = c.trial_login('ANY_CODE')
    assert token
    assert c.list_models()

    # bound=0：seq 单调递增且重复返回缓存
    c.start_bot(0, 0, 'baseline')
    r1 = c.act(1, {'type': 'dahai', 'actor': 0, 'pai': '1m'})
    r2 = c.act(1, {'type': 'dahai', 'actor': 0, 'pai': 'other'})
    assert r1['pai'] == r2['pai'] == '5m'
    c.close()


def test_probe_failure_on_dead_endpoint():
    c = MjapiClient('http://127.0.0.1:1', timeout=0.3)
    assert c.probe(timeout=0.3) is False
    c.close()


def test_settings_new_fields_default():
    import tempfile
    from common.settings import Settings
    d = tempfile.mkdtemp(prefix='mjapi_settings_')
    # Settings.__init__ 会把相对路径解析为 cwd 下的绝对路径；这里用不存在的
    # 文件名触发默认值即可（save_json 写文件可能被沙箱拦，用 monkeypatch 绕过）。
    original_save = Settings.save_json
    Settings.save_json = lambda self: None
    try:
        s = Settings('__nonexistent_mjapi_settings__.json')
        assert s.mjapi_url == 'http://127.0.0.1:4001'
        assert s.mjapi_trial_code == ''
        assert s.shadow_mjapi_enabled is False
        assert s.shadow_mjapi_url == 'http://127.0.0.1:4001'
        assert s.hud_show_winrate is True
    finally:
        Settings.save_json = original_save
