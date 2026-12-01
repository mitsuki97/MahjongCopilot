"""自托管的 MJAPI 兼容端点（完全免费、无需外网）。

用 http.server + 项目已有的 BotMortalLocal 实现 MJAI Server 的核心协议端点：
    POST /user/register  {"name": ...}          -> {"id": token}
    POST /user/login     {"name","secret"}      -> {"id": token}
    GET  /user                                   -> 用户信息
    POST /user/logout                            -> logout
    GET  /mjai/list                              -> {"models": [...]}
    GET  /mjai/usage                             -> {"used": n}
    POST /mjai/start     {"id","bound","model"}  -> 初始化 bot
    POST /mjai/act       {"seq","data": msg}     -> {"act": reaction|None}
    POST /mjai/batch     [{"seq","data"}, ...]   -> {"act": reaction|None}
    POST /mjai/stop                              -> 停止 bot

设计要点（与 bot/mjapi/mjapi.py 完全对接）：
- seq/bound 语义一致：bound>0 时 seq 取模，bound=0 时 seq 单调递增且可重复。
- 每个 token 会话持有一个 BotMortalLocal 实例，各自独立。
- 默认只监听 127.0.0.1；如需局域网访问可传 --host 0.0.0.0（注意风险）。
- 密钥仅内存保存；上限会话数防止资源耗尽。

启动：
    python mjapi_server.py --model models/mortal_official.pth --port 4001
"""
from __future__ import annotations

import argparse
import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common.log_helper import LOGGER
from common.utils import GameMode, sub_file


class MjapiSession:
    """单个会话：持有一个 Mortal bot 实例。"""

    def __init__(self, name: str, secret: str, model_file: str, device: str = 'auto'):
        self.name = name
        self.secret = secret
        self.token = uuid.uuid4().hex
        self.model_file = model_file
        self.device = device
        self.bot = None           # BotMortalLocal
        self.seat = None
        self.bound = None
        self.last_seq = -1
        self.last_action = None
        self.used = 0
        self.lock = threading.RLock()
        self.created = time.time()

    def ensure_bot(self):
        if self.bot is not None:
            return
        from bot.local.bot_local import BotMortalLocal
        model_files = {
            GameMode.MJ4P: self.model_file,
            GameMode.MJ3P: '',  # 三麻文件需用户自行提供；此处仅支持 4P
        }
        self.bot = BotMortalLocal(model_files, device=self.device)
        self.bot.init_bot(self.seat or 0, GameMode.MJ4P)


class MjapiState:
    """全局服务状态：用户/会话/统计。"""

    def __init__(self, model_file: str, device: str = 'auto',
                 models: list[str] | None = None, max_sessions: int = 16):
        self.model_file = model_file
        self.device = device
        self.models = models or ['baseline']
        self.max_sessions = max_sessions
        self.users: dict[str, str] = {}        # name -> secret
        self.sessions: dict[str, MjapiSession] = {}  # token -> session
        self.lock = threading.RLock()

    def register(self, name: str) -> str:
        if not name:
            raise ValueError('name required')
        with self.lock:
            if name not in self.users:
                self.users[name] = uuid.uuid4().hex
            return self.users[name]

    def login(self, name: str, secret: str) -> str:
        with self.lock:
            if self.users.get(name) != secret:
                raise ValueError('invalid name or secret')
            token = uuid.uuid4().hex
            if len(self.sessions) >= self.max_sessions:
                # 清理最老的空闲会话
                oldest = min(self.sessions.values(), key=lambda s: s.created)
                self.sessions.pop(oldest.token, None)
            session = MjapiSession(name, secret, self.model_file, self.device)
            self.sessions[token] = session
            return token


def _json_bytes(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False).encode('utf-8')


class MjapiHandler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version = 'MahjongCopilot-MJAPI/1.0'

    @property
    def state(self) -> MjapiState:
        return self.server.mjapi_state  # type: ignore[attr-defined]

    def log_message(self, fmt, *args):
        LOGGER.debug('MJAPI HTTP %s - ' + fmt, self.address_string(), *args)

    def _send(self, code: int, obj=None):
        body = _json_bytes(obj) if obj is not None else b''
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get('Content-Length', 0) or 0)
        if not length:
            return None
        return json.loads(self.rfile.read(length).decode('utf-8'))

    def _token(self) -> str | None:
        auth = self.headers.get('Authorization', '')
        if auth.startswith('Bearer '):
            return auth[7:].strip()
        return None

    def _session(self) -> MjapiSession | None:
        token = self._token()
        if not token:
            return None
        return self.state.sessions.get(token)

    def do_GET(self):
        path = self.path.split('?', 1)[0]
        if path == '/mjai/list':
            self._send(200, {'models': self.state.models})
        elif path == '/mjai/usage':
            s = self._session()
            self._send(200, {'used': s.used if s else 0})
        elif path == '/mjai/limit':
            self._send(200, {'limit': -1})
        elif path == '/user':
            s = self._session()
            if s:
                self._send(200, {'name': s.name, 'secret': s.secret})
            else:
                self._send(401, {'error': 'unauthorized'})
        elif path == '/health':
            self._send(200, {'status': 'ok'})
        else:
            self._send(404, {'error': 'not found'})

    def do_POST(self):
        path = self.path.split('?', 1)[0]
        try:
            data = self._read_json()
        except Exception:
            self._send(400, {'error': 'invalid json'})
            return

        try:
            if path == '/user/register':
                name = (data or {}).get('name')
                secret = self.state.register(name)
                self._send(200, {'id': secret, 'name': name, 'secret': secret})
            elif path == '/user/login':
                d = data or {}
                token = self.state.login(d.get('name'), d.get('secret'))
                self._send(200, {'id': token})
            elif path == '/user/trial':
                # 试用账号：本地服务不需要试用码，直接创建一个临时账号
                name = 'trial_' + uuid.uuid4().hex[:8]
                secret = self.state.register(name)
                token = self.state.login(name, secret)
                self._send(200, {'id': token})
            elif path == '/user/logout':
                token = self._token()
                if token:
                    self.state.sessions.pop(token, None)
                self._send(200, {'result': 'success'})
            elif path == '/mjai/start':
                s = self._session()
                if not s:
                    self._send(401, {'error': 'unauthorized'})
                    return
                d = data or {}
                with s.lock:
                    s.seat = int(d.get('id', 0))
                    s.bound = int(d.get('bound', 256))
                    s.last_seq = -1
                    s.last_action = None
                    # 若模型名在列表里就接受，否则回退到默认
                    model = d.get('model') or self.state.models[0]
                    if model not in self.state.models:
                        model = self.state.models[0]
                    s.ensure_bot()
                self._send(200, {'result': 'success', 'model': model})
            elif path == '/mjai/act':
                s = self._session()
                if not s:
                    self._send(401, {'error': 'unauthorized'})
                    return
                d = data or {}
                seq = int(d.get('seq', 0))
                msg = d.get('data')
                action = self._act_one(s, seq, msg)
                self._send(200, {'act': action})
            elif path == '/mjai/batch':
                s = self._session()
                if not s:
                    self._send(401, {'error': 'unauthorized'})
                    return
                actions = data or []
                last = None
                for item in actions:
                    last = self._act_one(s, int(item.get('seq', 0)), item.get('data'))
                self._send(200, {'act': last})
            elif path == '/mjai/stop':
                s = self._session()
                if s:
                    with s.lock:
                        s.bot = None
                        s.last_seq = -1
                self._send(200, {'result': 'success'})
            else:
                self._send(404, {'error': 'not found'})
        except ValueError as e:
            self._send(400, {'error': str(e)})
        except Exception as e:
            LOGGER.warning('MJAPI server error on %s: %s', path, e, exc_info=True)
            self._send(500, {'error': str(e)})

    def _act_one(self, s: MjapiSession, seq: int, msg: dict):
        """处理单个 mjai 事件，返回 reaction 或 None。"""
        if msg is None:
            return None
        with s.lock:
            if s.bot is None:
                s.ensure_bot()
            # 重复 seq：返回缓存动作（bound=0 场景）
            if s.bound == 0 and seq == s.last_seq and s.last_action is not None:
                return s.last_action
            if s.bound and s.bound > 0:
                effective = seq % s.bound
            else:
                effective = seq
            if s.bound and s.bound > 0 and effective == s.last_seq and s.last_action is not None:
                return s.last_action
            s.last_seq = effective if s.bound and s.bound > 0 else seq
            try:
                reaction = s.bot.react(msg)
            except Exception as e:
                LOGGER.warning('Bot react failed: %s', e, exc_info=True)
                reaction = None
            s.last_action = reaction
            s.used += 1
            return reaction


def run_server(model_file: str, host: str = '127.0.0.1', port: int = 4001,
               device: str = 'auto', models: list[str] | None = None):
    """启动 MJAPI 兼容服务（阻塞）。"""
    model_path = sub_file('.', model_file)
    if not Path(model_path).is_file():
        raise FileNotFoundError(f'Model file not found: {model_path}')
    state = MjapiState(model_path, device, models)

    class Server(ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True

    httpd = Server((host, port), MjapiHandler)
    httpd.mjapi_state = state  # type: ignore[attr-defined]
    LOGGER.info('MJAPI-compatible server listening on http://%s:%d (model=%s)',
                host, port, model_path)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


def main():
    parser = argparse.ArgumentParser(description='Self-hosted MJAPI-compatible server')
    parser.add_argument('--model', default='models/mortal_official.pth',
                        help='Mortal V4 .pth model file')
    parser.add_argument('--host', default='127.0.0.1', help='bind host')
    parser.add_argument('--port', type=int, default=4001, help='bind port')
    parser.add_argument('--device', default='auto', choices=['auto', 'cpu', 'cuda'],
                        help='torch device')
    parser.add_argument('--model-name', default='baseline', help='advertised model name')
    args = parser.parse_args()
    run_server(args.model, args.host, args.port, args.device, [args.model_name])


if __name__ == '__main__':
    main()
