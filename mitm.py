""" Mitm proxy server for intercepting data to/from the game server

模块职责
--------
1. `WSDataInterceptor`：mitmproxy addon，拦截 WS 消息 → 改包（可选）→ 入队 / 录制
2. `MitmController`：管理 mitmproxy 的启动/停止与线程（asyncio 事件循环）

数据流向（单条对局消息）::

    Playwright 浏览器 ⇄ mitmproxy ⇄ 雀魂服务器
                          │
                          ├─ websocket_message()  ← 本模块入口
                          │    ├─ _apply_skin_unlock()   改包（转发前）
                          │    ├─ message_queue.put()    交给 BotThread
                          │    └─ _auto_record_msg()     旁路录制
                          └─ request()/response()
                               ├─ _serve_from_cache()   静态资源命中磁盘缓存
                               └─ _remember_resource_url() 记录 URL 供预热

关键约束
--------
- 本模块运行在 **MitmThread**，不是 BotThread、不是 GUI 线程。
  跨线程只通过 `message_queue`（线程安全 Queue）通信。
- 证书首次安装需管理员权限，装好后普通权限可用。
- 代理端口默认由 `settings.mitm_port` 指定（注意 `run.ps1` 里统一用 11018）。

常见故障
--------
- "证书未安装 / 主进程发生错误" → 用管理员启动一次
- 浏览器连不上游戏 → 查 `MitmController.proxy_str` 与端口占用
- 静态资源重复下载 → 查 `static_cache/` 是否可写
"""
import threading
import asyncio
import queue
import json
import os
import struct
from dataclasses import dataclass
from urllib.parse import urlparse, parse_qs
from mitmproxy.http import HTTPFlow
from mitmproxy import http, options
from mitmproxy.tools.dump import DumpMaster
import common.utils as utils
from common.utils import Folder
from common.log_helper import LOGGER
from game.replay import ReplayRecorder

class WsType:
    """ websocket msg type"""
    START = 1
    END = 2
    MESSAGE = 3

@dataclass
class WSMessage:        
    """ Websocket message"""
    flow_id:str
    timestamp:float = None
    content:bytes = None
    type:int = WsType.MESSAGE

class WSDataInterceptor:
    """ mitm websocket addon that intercepts data

    职责
    ----
    运行在 **MitmThread**（mitmproxy 的 asyncio 事件循环）里，负责：
      1. 校验域名白名单（非白名单 WS 直接 kill）
      2. 【可选】转发前改包（`_apply_skin_unlock`，全解锁功能）
      3. 把 WSMessage 塞进 `message_queue` 供 BotThread 消费
      4. 旁路录制牌谱（`_auto_record_msg`，失败绝不影响转发）
      5. 记录静态资源 URL（供下次启动预热缓存）

    不变量
    ------
    1. **改包必须在 `message_queue.put()` 之前**：队列里的内容就是客户端将收到的内容。
    2. 录制/预热/改包三者的异常全部吞掉并降级——**任何旁路失败都不能阻断主流程转发**。
    3. `_liqi_proto` 是独立实例，**不与 bot_manager 的解析器共享**，
       否则并发 parse 会破坏 `res_type` 映射。

    常见故障
    --------
    - 全解锁不生效：`skin_unlock_enabled` 未置 True，或 `skin_unlock` 未注入
      （见 `bot_manager.__init__`）。改设置后**必须重启程序**。
    - 改包后客户端行为异常：查 `LOGGER.debug('skin unlock apply failed: ...')`
      （默认 DEBUG 级别，日志里能搜到）。
    - 静态缓存命中率低：查 `browser_data/prewarm_urls.json` 是否有内容。
    """

    def __init__(self, allowed_domains:list=None):
        """ pass flow_message_dict for storing intercepted flow data
        params:
            allowed_domains: list of allowed domains to intercept. websocket connection for other websites will be killed"""
        if allowed_domains:
            self.allowed_domains = allowed_domains
        else:
            self.allowed_domains = None
        self.message_queue = queue.Queue()      
        """Queue for unretrieved messages
        each element is: WSMessage"""

        # F7 复盘：暴露给外部（bot_manager）显式驱动对局边界的录制器。
        # 默认关闭自动录制：优先由 bot_manager 在识别 authGame / flow end 时
        # 调用 recorder.start_game / append / end_game，避免重复与误判。
        self.recorder = ReplayRecorder()
        self.auto_record:bool = False

        # 全解锁改包（默认关闭，需显式开启；仅本地视觉、可能封号）
        self.skin_unlock = None          # SkinUnlock 实例，由 bot_manager 按需注入
        self.skin_unlock_enabled = False
        # liqi 解析器：维护 msg_id -> (method, res_cls) 映射，改 RES 需要它
        # 与 bot_manager 的解析器分开，避免共享状态被并发破坏。
        try:
            import liqi as _liqi
            self._liqi_proto = _liqi.LiqiProto()
        except Exception:
            self._liqi_proto = None
        self._skin_flow_ends = set()   # 已经因解锁重置过的 WS flow
        self.resource_urls: list[str] = []   # 见过的雀魂 CDN 静态资源 URL（供预热缓存）
        self._prewarm_file = utils.sub_file(Folder.BROWSER_DATA, 'prewarm_urls.json')
        # 磁盘静态资源缓存（角色/皮肤/牌面）：首次下载后落盘，命中直接返回
        self.static_cache_dir = utils.sub_folder('static_cache')
        self.static_cache_enabled = True
        self.static_cache_hits = 0
        self.static_cache_misses = 0
        try:
            if os.path.exists(self._prewarm_file):
                with open(self._prewarm_file, encoding='utf-8') as f:
                    self.resource_urls = json.load(f)[:200]
        except Exception:
            pass

    def _apply_skin_unlock(self, flow, msg):
        """全解锁改包：必须在转发前改 message.content。失败绝不影响正常转发。"""
        if not self.skin_unlock_enabled or self.skin_unlock is None or self._liqi_proto is None:
            return
        content = msg.content
        if not content:
            return
        # 非 liqi 流量（如浏览器遥测/同步 WS）首字节不是合法 MsgType，
        # 直接跳过，避免刷 "123 is not a valid MsgType" 日志噪声。
        try:
            import liqi as _liqi
            mtype = _liqi.MsgType(content[0])
        except (ValueError, TypeError):
            return
        try:
            # REQ：记录 msg_id -> (method, res_cls) 供后续 RES 使用；并交给解锁器改包
            if mtype == _liqi.MsgType.REQ and msg.from_client:
                blocks = _liqi.fromProtobuf(content[3:])
                if len(blocks) >= 2:
                    method = blocks[0]['data'].decode(errors='ignore')
                    try:
                        _, lq, service, rpc = method.split('.')
                        domain = self._liqi_proto.jsonProto['nested'][lq]['nested'][service]['methods'][rpc]
                        from liqi_proto import liqi_pb2 as _pb
                        res_cls = getattr(_pb, domain['responseType'])
                        msg_id = struct.unpack('<H', content[1:3])[0]
                        self._liqi_proto.res_type[msg_id] = (method, res_cls)
                    except Exception:
                        pass
            new_content, modified, drop = self.skin_unlock.modify(
                content, msg.from_client, self._liqi_proto.res_type)
            if drop:
                msg.drop()
            elif modified:
                msg.content = new_content
        except Exception as e:
            LOGGER.debug('skin unlock apply failed: %s', e)

    @staticmethod
    def _is_game_msg(content:bytes) -> bool:
        """宽松判断一条 WS 消息是否属于对局（mjai/liqi 游戏流）。
        不 import bot_manager，避免循环依赖；只做字符串特征匹配。"""
        if not isinstance(content, bytes):
            return False
        try:
            text = content.decode('utf-8', errors='ignore')
        except Exception:  # pylint: disable=broad-except
            return False
        if not text:
            return False
        # liqi 方法名 / ActionPrototype 的游戏动作
        game_marks = ('ActionPrototype', 'ActionNewRound', 'ActionDealTile',
                      'ActionDiscardTile', 'ActionChiPengGang', 'ActionHule',
                      'ActionNoTile', 'ActionLiuJu', 'authGame', 'GameEndResult',
                      'NotifyGame', 'GameStart', 'mjai')
        return any(mark.lower() in text.lower() for mark in game_marks)

    def _auto_record_msg(self, msg:WSMessage):
        """自动录制入口：仅在 auto_record 开启且消息属于对局时记录。
        所有异常都被吞掉，录制失败绝不影响主程序转发。"""
        if not self.auto_record:
            return
        try:
            if self._is_game_msg(msg.content):
                self.recorder.append({
                    'flow_id': msg.flow_id,
                    'timestamp': msg.timestamp,
                    'raw': (msg.content.decode('utf-8', errors='ignore')
                            if isinstance(msg.content, bytes) else str(msg.content)),
                })
        except Exception:  # pylint: disable=broad-except
            pass

    def allow_url(self, url:str) -> bool:
        """ return true if url is allowed"""
        if not self.allowed_domains:
            # no filtering if None/empty
            return True
        
        if any(d in url for d in self.allowed_domains):
            # allowed
            return True
        
        return False

    def websocket_start(self, flow:HTTPFlow):
        """ ws start handler"""
        if self.allow_url(flow.request.pretty_url):
            self.message_queue.put(WSMessage(flow.id, flow.timestamp_start, None, WsType.START))
        else:
            flow.kill()
            LOGGER.info("Killing flow since it is not in allowed domains: %s", flow.request.pretty_url)            
        
    def websocket_message(self, flow:HTTPFlow):
        """ ws message handler"""
        msg = flow.websocket.messages[-1]
        if self.allow_url(flow.request.pretty_url):
            # 全解锁改包：转发前改（录制仍保留原始内容供牌局分析）
            self._apply_skin_unlock(flow, msg)
            wsm = WSMessage(flow.id, msg.timestamp, msg.content)
            # 先转发（主逻辑），录制是旁路，绝不因录制失败影响转发
            self.message_queue.put(wsm)
            try:
                self._auto_record_msg(wsm)
            except Exception:  # pylint: disable=broad-except
                pass

    def websocket_end(self, flow:HTTPFlow):
        """ ws flow end handler"""
        if self.allow_url(flow.request.pretty_url):
            self.message_queue.put(WSMessage(flow.id, flow.timestamp_start, None, WsType.END))        

    def replace_next_msg(self):
        pass
    
    def _remember_resource_url(self, url: str):
        """记住雀魂静态资源 URL（图片/贴图/模型清单），供下次启动时预热缓存。"""
        low = url.lower()
        # 只收静态资源（贴图/字体/模型），跳过接口与证书
        if not any(ext in low for ext in ('.png', '.jpg', '.webp', '.atlas', '.bin', '.mp4', '.svg')):
            return
        if url in self.resource_urls:
            return
        self.resource_urls.append(url)
        if len(self.resource_urls) > 200:
            self.resource_urls = self.resource_urls[-200:]
        try:
            with open(self._prewarm_file, 'w', encoding='utf-8') as f:
                json.dump(self.resource_urls, f)
        except Exception:
            pass

    def _is_static_resource_url(self, url: str) -> bool:
        """判断是否为雀魂静态资源（图片/字体/贴图/模型/音频）。
        雀魂资源多数是 UUID 无扩展名，靠路径关键字 + host 判定。"""
        low = url.lower()
        if any(ext in low for ext in ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg',
                                      '.atlas', '.bin', '.mp4', '.mp3', '.ttf', '.woff')):
            return True
        if any(k in low for k in ('/extendres/', '/res/', '/texture', '/assetbundle',
                                  '/character/', '/charactor/', '/skin/', '/effect/')):
            return True
        return False

    @staticmethod
    def _cache_key(url: str) -> str:
        import hashlib
        return hashlib.sha1(url.encode('utf-8')).hexdigest()

    def _serve_from_cache(self, flow: HTTPFlow, url: str) -> bool:
        """命中磁盘缓存则直接构造响应，返回 True。"""
        key = self._cache_key(url)
        path = self.static_cache_dir / key
        if not path.exists():
            return False
        try:
            data = path.read_bytes()
            if not data:
                return False
            # 缓存文件首 64 字节存 content-type（UTF-8），其余是 body
            ctype = data[:64].decode('utf-8', 'ignore').strip() or 'application/octet-stream'
            body = data[64:]
            flow.response = http.Response.make(200, body, {'Content-Type': ctype})
            self.static_cache_hits += 1
            return True
        except Exception:
            return False

    def response(self, flow: HTTPFlow):
        """响应到达时把静态资源落盘缓存（首次下载）。"""
        if not self.static_cache_enabled or not self.skin_unlock_enabled:
            return
        try:
            url = flow.request.url
            if not self._is_static_resource_url(url):
                return
            if flow.response is None or flow.response.status_code != 200:
                return
            key = self._cache_key(url)
            path = self.static_cache_dir / key
            if path.exists():
                return
            # 头部固定 64 字节存 content-type（不足补空格），与读取端一致
            ctype = flow.response.headers.get('Content-Type', 'application/octet-stream')[:64]
            ctype_bytes = ctype.encode('utf-8')[:64].ljust(64, b' ')
            data = ctype_bytes + flow.response.content
            path.write_bytes(data)
            self.static_cache_misses += 1
        except Exception:
            pass

    def request(self, flow: HTTPFlow):
        """ handler for request"""
        if self.skin_unlock_enabled:
            try:
                self._remember_resource_url(flow.request.url)
                # 静态资源命中磁盘缓存 → 直接返回，秒开
                if self.static_cache_enabled and self._is_static_resource_url(flow.request.url):
                    if self._serve_from_cache(flow, flow.request.url):
                        return
            except Exception:
                pass
        parsed_url = urlparse(flow.request.url)
        if parsed_url.hostname == "majsoul-hk-client.cn-hongkong.log.aliyuncs.com":
            qs = parse_qs(parsed_url.query)
            try:
                content = json.loads(qs["content"][0])
                if content["type"] == "re_err":
                    LOGGER.warning("Majsoul Aliyun Error (killed): %s", str(qs))
                    flow.kill()
                else:
                    # LOGGER.debug("Majsoul Aliyun Log detected, len = %d", len(str(qs)))
                    LOGGER.debug("Majsoul Aliyun Log: %s", qs)
            except:
                return
    
SOCKS5 = "socks5"
HTTP = "http"
    
class MitmController:
    """ Controlling mitm proxy server interactions and managing threads
    mitm proxy server intercepts data to/from the game server"""
    
    def __init__(self, allowed_domains:list=None) -> None:
        """
        params:
            proxy_port(int): proxy server port to open
            allowed_domains(list): Intercept data only from allowed domains. Other websocket traffic will be blocked.
                filtering turned off if None/empty"""
        self.mitm_config_folder = utils.sub_folder(Folder.MITM_CONF)
        self.cert_file = utils.sub_file(Folder.MITM_CONF, 'mitmproxy-ca-cert.cer')
        
        self.mitm_thread = None
        self.dump_master = None
        self.proxy_port = None
        self.mode = None
        self.upstream_proxy = None
        self.proxy_str:str = None
        
        self.ws_data_addon = WSDataInterceptor(allowed_domains)

    @property
    def recorder(self) -> ReplayRecorder:
        """ F7 复盘录制器，供 bot_manager 显式驱动对局边界。"""
        return self.ws_data_addon.recorder
        

    def start(self, port:int, mode=HTTP, upstream_proxy:str=None):
        """ Start mitm server thread
        params:
            port(int): port to open
            upstream_proxy(str): upstream proxy server to forward data to. Format: http://ip:port"""
        self.proxy_port = port
        self.upstream_proxy = upstream_proxy
        self.mode = mode
        # Start thread
        self.mitm_thread = threading.Thread(
            name="MitmThread",
            target=self._run_mitm_task,
            daemon=True
        )
        self.mitm_thread.start()
    
    def _run_mitm_task(self):
        """Thread target: this runs the event loop for the async part."""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(self._run_mitm_async())

    
    async def _run_mitm_async(self):
        """ async run mitm proxy server"""
        ip_port = f"127.0.0.1:{self.proxy_port}"
        up_log_str = ""
        if self.mode==HTTP:
            if self.upstream_proxy:
                opts = options.Options(
                    listen_port=self.proxy_port,
                    confdir=str(self.mitm_config_folder),
                    mode=[f"upstream:{self.upstream_proxy}"],
                )
                up_log_str = f" (upstream_proxy={self.upstream_proxy})"
            else:
                opts = options.Options(
                    listen_port=self.proxy_port,
                    confdir=str(self.mitm_config_folder),
                )
            self.proxy_str = f"{HTTP}://{ip_port}"
        elif self.mode==SOCKS5:
            opts = options.Options(
                listen_port=self.proxy_port,
                confdir=str(self.mitm_config_folder),
                mode=[SOCKS5],
            )
            self.proxy_str = f"{SOCKS5}://{ip_port}"           
        else:
            raise ValueError(f"Unsupported mitm mode: {self.mode}")
            
        self.dump_master = DumpMaster(
            opts,
            with_termlog=False,
            with_dumper=False,
        )
        try:
            LOGGER.info("Starting mitm server%s, proxy=%s", up_log_str, self.proxy_str)
            self.dump_master.addons.add(self.ws_data_addon)
            await self.dump_master.run()
        except Exception as e:
            LOGGER.error("Exception in starting MITM server: %s", e, exc_info=True)
        except BaseException as e:
            LOGGER.error("Exception in starting MITM server: %s", e, exc_info=True)
        finally:
            self.proxy_str = None
        LOGGER.debug("mitm thread exiting")
    
    def stop(self):
        """ shutdown mitm proxy server and join thread（可重复调用，运行时切换用）"""
        thread = self.mitm_thread
        if thread and thread.is_alive():
            if self.dump_master:
                try:
                    self.dump_master.shutdown()
                except Exception as e:
                    LOGGER.debug('mitm shutdown error: %s', e)
            thread.join(timeout=5)
        self.mitm_thread = None
        self.dump_master = None
        self.proxy_str = None
    
    def is_running(self) -> bool:
        """ return True if mitm proxy server is running"""
        if self.mitm_thread and self.mitm_thread.is_alive():
            return True
        else:
            return False
    
    def get_message(self, block:bool=False, timeout:float=None) -> WSMessage:
        """ pop ws message from the queue. raise queue.Empty if timeout or non-blocked"""
        msg = self.ws_data_addon.message_queue.get(block, timeout)
        return msg

    def clear_messages(self):
        """清空积压的 WS 消息（MITM 运行时切换时调用，避免旧消息污染新会话）。"""
        q = self.ws_data_addon.message_queue
        while True:
            try:
                q.get_nowait()
            except queue.Empty:
                break    
   
    def install_mitm_cert(self, timeout:float=5):
        """Check MITM cert, and install if needed
        Return:
            bool: True if cert installed already or successfully. False if failed or timeout"""
        if not utils.wait_for_file(self.cert_file, timeout):
            LOGGER.error("MITM certificate not found: %s", self.cert_file)
            return False
        res, text = utils.is_certificate_installed(self.cert_file)
        if res:
            LOGGER.info("MITM certificate already installed: %s", self.cert_file)
            return True
        else:
            LOGGER.info("MITM cert not installed:\n%s", text)

        LOGGER.info("Installing MITM certificate: %s", self.cert_file)
        install_success, msg = utils.install_root_cert(self.cert_file)
        if install_success:
            LOGGER.info("Installed MITM certificate successfully. Output:\n%s",msg)
            return True
        else:
            LOGGER.error("Failed to install MITM certificate. Please install manually. Output:\n%s",msg)
            return False

            
if __name__ == '__main__':
    # Test code
    utils.initialize_logging('MITM_TEST')    
    mitm = MitmController(8999)
    LOGGER.info("Starting MITM")
    mitm.start()
    LOGGER.info("Installing certificate")
    res = mitm.install_mitm_cert()    
    LOGGER.info("MITM on:%s", mitm.is_running())
    LOGGER.info("Shutting down mitm")
    mitm.stop()
    LOGGER.info("MITM on:%s", mitm.is_running())
    import time
    time.sleep(1)
    LOGGER.info("MITM on:%s", mitm.is_running())