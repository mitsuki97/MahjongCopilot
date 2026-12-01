"""影子在线模型：只对比建议、不出牌（hint only）。

设计原则：
- 完全独立于主 bot，不改变任何对局动作。
- 网络调用在后台线程执行，超时即放弃，绝不阻塞对局 thread。
- 端点不可用、超时、异常时静默降级；结果只写入 HUD 文本与日志。
- 用户可以指向自托管 MJAPI 端点（本地 Mortal），也可以指向第三方端点
  （注意：牌谱会发往第三方，有账号/隐私风险）。
"""
from __future__ import annotations

import threading
from collections import deque
from typing import Callable

from common.log_helper import LOGGER
from common.mj_helper import MjaiType
from bot.mjapi.mjapi import MjapiClient


class ShadowMjapi:
    """影子 MJAPI bot：接收与主 bot 相同的 mjai 事件，异步对比推荐。"""

    def __init__(self, base_url: str, seat: int, model: str | None = None,
                 timeout: float = 2.0, on_result: Callable[[str], None] | None = None):
        self.client = MjapiClient(base_url, timeout=timeout)
        self.seat = seat
        self.model = model
        self._id = 0
        self._bound = 256
        self._lock = threading.RLock()
        self._on_result = on_result
        self._enabled = False
        self._pending: deque[dict] = deque()
        self._busy = False
        self._last_line = ''
        self._start()

    def _start(self):
        import uuid
        name = 'shadow_' + str(self.seat) + '_' + uuid.uuid4().hex[:6]
        try:
            res = self.client.register(name)
            secret = res['secret'] if isinstance(res, dict) and 'secret' in res else res.get('id')
            self.client.login(name, secret)
        except Exception as e:
            LOGGER.debug('Shadow MJAPI login failed: %s', e)
            return
        try:
            models = self.client.list_models()
            model = self.model if self.model in models else (models[-1] if models else 'baseline')
            self.client.start_bot(self.seat, self._bound, model)
            self._enabled = True
        except Exception as e:
            LOGGER.debug('Shadow MJAPI start failed: %s', e)

    def feed(self, msgs: list[dict], local_action: dict | None):
        """喂入一批 mjai 事件（与主 bot 相同），异步请求影子端点。"""
        if not self._enabled or not msgs:
            return
        with self._lock:
            self._pending.extend(msgs)
            if self._busy:
                return
            self._busy = True
        threading.Thread(target=self._worker, args=(local_action,),
                         name='ShadowMJAPI', daemon=True).start()

    def _worker(self, local_action):
        batch = []
        try:
            with self._lock:
                batch = list(self._pending)
                self._pending.clear()
            data = []
            for msg in batch:
                with self._lock:
                    self._id = (self._id + 1) % self._bound
                data.append({'seq': self._id, 'data': msg})
            shadow_action = self.client.batch(data)
            self._compare(shadow_action, local_action)
        except Exception as e:
            LOGGER.debug('Shadow MJAPI request failed: %s', e)
        finally:
            with self._lock:
                self._busy = False

    def _compare(self, shadow: dict | None, local: dict | None):
        if not shadow or not local:
            return
        s_tile = shadow.get('pai')
        l_tile = local.get('pai')
        if not s_tile or not l_tile or s_tile == l_tile:
            return
        line = f"🆚 在线推荐 {s_tile} ≠ 本地 {l_tile}"
        self._last_line = line
        LOGGER.info('Shadow disagreement: %s', line)
        if self._on_result:
            try:
                self._on_result(line)
            except Exception:
                pass

    @property
    def last_line(self) -> str:
        return self._last_line

    def close(self):
        try:
            if self._enabled:
                self.client.stop_bot()
            self.client.close()
        except Exception:
            pass
        self._enabled = False
