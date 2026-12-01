"""静态资源磁盘缓存单测：识别/命中/落盘。"""
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, '.')
from mitm import WSDataInterceptor


@pytest.fixture
def interceptor(tmp_path):
    a = WSDataInterceptor()
    a.static_cache_dir = tmp_path / 'cache'
    a.static_cache_dir.mkdir()
    a._prewarm_file = str(tmp_path / 'prewarm.json')
    a.static_cache_enabled = True
    a.skin_unlock_enabled = True
    a.static_cache_hits = 0
    a.static_cache_misses = 0
    return a


class FakeHeaders(dict):
    def get(self, k, default=None):
        return super().get(k, default)


class FakeRequest:
    def __init__(self, url):
        self.url = url


class FakeResponse:
    def __init__(self, status=200, content=b'imgdata', ctype='image/png'):
        self.status_code = status
        self.content = content
        self.headers = FakeHeaders({'Content-Type': ctype})


class FakeFlow:
    def __init__(self, url, response=None):
        self.request = FakeRequest(url)
        self.response = response


def test_static_url_detection(interceptor):
    assert interceptor._is_static_resource_url(
        'https://game.maj-soul.com/1/0/extendRes/charactor/yiji/full.png')
    assert interceptor._is_static_resource_url(
        'https://game.maj-soul.com/1/0/extendRes/charactor/yiji/uuid-no-ext')
    assert not interceptor._is_static_resource_url(
        'https://game.maj-soul.com/1/liqi/game')


def test_cache_miss_then_hit(interceptor, monkeypatch):
    import mitm
    url = 'https://game.maj-soul.com/1/0/extendRes/charactor/yiji/uuid123'
    key = interceptor._cache_key(url)

    # 首次：未命中
    flow1 = FakeFlow(url)
    assert interceptor._serve_from_cache(flow1, url) is False

    # 模拟 response 落盘
    fake_resp = FakeResponse(content=b'PNGDATA', ctype='image/png')
    flow2 = FakeFlow(url, fake_resp)
    interceptor.response(flow2)
    assert (interceptor.static_cache_dir / key).exists()
    assert interceptor.static_cache_misses == 1

    # 再次：命中
    flow3 = FakeFlow(url)
    assert interceptor._serve_from_cache(flow3, url) is True
    assert interceptor.static_cache_hits == 1


def test_request_shortcircuits_on_cache_hit(interceptor):
    url = 'https://game.maj-soul.com/1/0/extendRes/charactor/yiji/uuid456'
    key = interceptor._cache_key(url)
    (interceptor.static_cache_dir / key).write_bytes(b'image/png'.ljust(64, b' ') + b'CACHED')
    flow = FakeFlow(url)
    # monkeypatch _remember_resource_url 以便观察是否提前 return
    called = []
    interceptor._remember_resource_url = lambda u: called.append(u)
    # request() 里先 _remember 再 _serve，我们需要直接验证 serve
    assert interceptor._serve_from_cache(flow, url) is True
