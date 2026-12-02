"""
This file contains the BotManager class, which manages the bot logic, game state, and automation
It also manages the browser and overlay display
The BotManager class is run in a separate thread, and provide interface methods for UI

职责（编排层，本项目最大的单文件）
--------------------------------
1. **主循环**：`_run()` → 反复 `_loop_pre_msg()` / 取 MITM 消息 / `_process_msg()` / `_loop_post_msg()`
2. **消息分发**：`_process_msg()` 按 liqi method 分派到状态机、自动化、全解锁、牌谱
3. **线程协调**：起 BrowserThread / MitmThread；用 `pending_mode_switch` 支持运行时切模式
4. **HUD 驱动**：`_update_overlay*()` 组装文本 → 调 `browser.overlay_*()`（内部走 action queue）
5. **预警/分析**：`_build_board_view()` → `WarningEngine` → `seat_threats()` → HUD

⚠️ 线程边界（详见 docs/ARCHITECTURE.md §4）
------------------------------------------
- 本类的方法**大多运行在 BotThread**（`_run` 循环里）
- 但 `start_browser()` / `request_mode()` / `enable_overlay()` 等由 **GUI 线程**调用
- 因此任何"写状态供 GUI 读"的操作必须加锁：
  - `_state_snapshot` + `_snapshot_lock`：Rust `mjai_bot.state` 的**纯数据副本**
  - `current_warnings`：最近一次预警结果
- **绝不**在 GUI 线程访问 `self.bot.mjai_bot.state`（Rust mutable borrow，会 panic）

设计债（不要在此之上继续堆）
---------------------------
本类现有 44 个方法，混合了编排/HUD/预警/自动化/牌谱五类职责。
若要重构，建议拆为 `OverlayController` / `WarningService` / `AutomationService`。
"""
# pylint: disable=broad-exception-caught
import time
import queue
import threading
import struct

from game.browser import GameBrowser
from game.game_state import GameState
from game import analyzer as analyze
from game import winrate as winrate_mod
from game.warning_rules import BoardView, WarningEngine
from vision_launcher import VisionLauncher
from game.automation import Automation, UiState, JOIN_GAME, END_GAME
import mitm
import proxinject
import liqi
from common.mj_helper import MjaiType, GameInfo, MJAI_TILE_2_UNICODE, ActionUnicode, MJAI_TILES_34, MJAI_AKA_DORAS, normalize_mjai_tile
from common.log_helper import LOGGER
from common.settings import Settings
from common.lan_str import LanStr
from common import utils
from common.utils import FPSCounter
from bot import Bot, get_bot


SAFE_TILE_MARK = " ✅"  # genbutsu: safe vs ALL reached opponents (certain)
PARTIAL_SAFE_MARK = " 🟡{n}/{total}"  # alert mode: discarded by SOME reached opponents (relative only)

METHODS_TO_IGNORE = [
    liqi.LiqiMethod.checkNetworkDelay,
    liqi.LiqiMethod.heartbeat,
    liqi.LiqiMethod.loginBeat,
    liqi.LiqiMethod.fetchAccountActivityData,
    liqi.LiqiMethod.fetchServerTime,
]

class BotManager:
    """ Bot logic manager"""
    def __init__(self, setting:Settings) -> None:
        self.st = setting
        self.game_state:GameState = None

        self.liqi_parser = liqi.LiqiProto()
        self.mitm_server:mitm.MitmController = mitm.MitmController()      # no domain restrictions for now
        self.proxy_injector = proxinject.ProxyInjector()
        self.vision_launcher = VisionLauncher(setting.vision_root) if setting else VisionLauncher()
        self.browser = GameBrowser(self.st.browser_width, self.st.browser_height, setting=self.st)
        self.automation = Automation(self.browser, self.st)
        self.bot:Bot = None

        self._thread:threading.Thread = None
        self._stop_event = threading.Event()
        self.fps_counter = FPSCounter()

        # 规则预警引擎
        self.warning_engine = WarningEngine(enabled=True)
        self.current_warnings:list = []      # 最近一次评估结果（供桌面详情区读取）
        # Rust mjai Bot 状态快照：必须在 bot 线程读取并转存为纯数据，
        # GUI 线程只读此快照，绝不碰 mjai_bot.state（否则 "Already mutably borrowed"）
        self._state_snapshot:dict = {}
        self._snapshot_lock = threading.Lock()
        # 运行时 MITM/Vision 模式切换请求（GUI 线程设置，bot 线程执行）
        self.pending_mode_switch:bool | None = None
        # ⚠️ 全解锁改包（默认关闭）：注入到 MITM addon，由它转发前改包
        if getattr(self.st, 'enable_skin_unlock', False):
            try:
                from game.skin_unlock import SkinUnlock
                _su = SkinUnlock(
                    fast_mode=getattr(self.st, 'skin_unlock_fast', False),
                    emoji_unlock=getattr(self.st, 'enable_emoji_unlock', False))
                self.mitm_server.ws_data_addon.skin_unlock = _su
                self.mitm_server.ws_data_addon.skin_unlock_enabled = True
                self.mitm_server.ws_data_addon.static_cache_enabled = getattr(
                    self.st, 'static_cache_enabled', True)
                LOGGER.warning('SKIN UNLOCK ENABLED (fast=%s, emoji=%s): local visual only, ban risk!',
                               _su.fast_mode, _su.emoji_unlock)
            except Exception as e:
                LOGGER.warning('Skin unlock init failed: %s', e)

        # 胜率估计缓存（按局面签名，避免每帧蒙特卡洛）
        self._winrate_cache_sig = None
        self._winrate_cache_line = None
        # 影子在线模型（仅提示不出牌）
        self.shadow_bot = None
        self._shadow_line = ''

        # F7 复盘：最近一次 AI 推荐的打牌（用于统计建议采纳率）
        self._last_ai_recommend:str = None
        self._last_skin_save:float = 0.0   # 皮肤配置上次落盘时间
        self.lobby_flow_id:str = None                   # websocket flow Id for lobby
        self.game_flow_id = None                        # websocket flow that corresponds to the game/match
        self.skipped_req_ids:set = set()                # (flow_id, msg_id) whose requests were skipped (e.g. .lq.Route.*)
       
        self.bot_need_update:bool = True                # set this True to update bot in main thread
        self.mitm_proxinject_need_update:bool = False    # set this True to update mitm and prox inject in main thread
        self.is_loading_bot:bool = False                # is bot being loaded
        self.main_thread_exception:Exception = None     # Exception that had stopped the main thread
        self.game_exception:Exception = None            # game run time error (but does not break main thread)        
        
        
    def start(self):
        """ Start bot manager thread"""
        self._stop_event.clear()   # allow restart after a previous stop
        self._thread = threading.Thread(
            target=self._run,
            name="BotThread",
            daemon=True
        )
        self._thread.start()
        
    
    def stop(self, join_thread:bool):
        """ Stop bot manager thread"""
        self._stop_event.set()
        if join_thread and self._thread and self._thread.is_alive():
            self._thread.join()
            
        
    def is_running(self) -> bool:
        """ return True if bot manager thread is running"""
        if self._thread and self._thread.is_alive():
            return True
        else:
            return False
        
                
    def is_in_game(self) -> bool:
        """ return True if the bot is currently in a game """
        if self.game_state:
            return True
        else:
            return False
        
        
    def get_game_info(self) -> GameInfo:
        """ Get gameinfo derived from game_state. can be None"""
        if self.game_state is None:
            return None
        
        return self.game_state.get_game_info(getattr(self.st, 'alert_turn', 0))
    
    
    def is_game_syncing(self) -> bool:
        """ is mjai syncing game messages (from disconnection) """
        if self.game_state:
            return self.game_state.is_ms_syncing
        
    
    def get_game_error(self) -> Exception:
        """ return game error msg if any, or none if not  
        These are errors that do not break the main thread, but main impact individual games
        e.g. game state error / ai bot error   
        """  
        return self.game_exception
    
    
    def get_game_client_type(self) -> utils.GameClientType:
        """ return the running game client type. return None if none is running"""
        if self.browser.is_running():
            return utils.GameClientType.PLAYWRIGHT
        elif self.lobby_flow_id or self.game_flow_id:
            return utils.GameClientType.PROXY
        else:
            return None        
        
    def start_browser(self):
        """ Start the browser thread, open browser window """
        ms_url = self.st.ms_url
        proxy = self.mitm_server.proxy_str
        self.browser.start(ms_url, proxy, self.st.browser_width, self.st.browser_height,
                           self.st.enable_chrome_ext, fullscreen=self.st.fullscreen_browser,
                           channel=getattr(self.st, 'browser_channel', 'bundled'))
    
    def is_browser_zoom_off(self):
        """ check browser zoom level, return true if zoomlevel is not 1"""
        if self.browser and self.browser.is_page_normal():
            zoom = self.browser.zoomlevel_check
            if zoom is not None:
                if abs(zoom - 1) > 0.001:
                    return True
        return False
        
    # mitm restart not working for now. disable this.        
    # def set_mitm_proxinject_update(self):
    #     """ restart mitm proxy server"""
    #     self.mitm_proxinject_need_update = True
        
        
    def set_bot_update(self):
        """ mark bot needs update"""
        self.bot_need_update = True
        
    
    def is_bot_created(self):
        """ return true if self.bot is not None"""
        return self.bot is not None
        

    def is_bot_calculating(self):
        """ return true if bot is calculating"""
        if self.game_state and self.game_state.is_bot_calculating:
            return True
        else:
            return False
        
        
    def get_pending_reaction(self) -> dict:
        """ returns the pending mjai output reaction (which hasn't been acted on)"""
        if self.game_state:
            reaction = self.game_state.get_pending_reaction()                      
            return reaction
        else:   # None
            return None
        
    
    def enable_overlay(self):
        """ Start the overlay thread"""
        LOGGER.debug("Bot Manager enabling overlay")
        self.st.enable_overlay = True
        
            
    def disable_overlay(self):
        """ disable browser overlay"""
        LOGGER.debug("Bot Manager disabling overlay")
        self.st.enable_overlay = False
        
    
    def update_overlay(self):
        """ update the overlay if conditions are met"""
        if self._update_overlay_conditions_met():
            self._update_overlay_guide()
            self._update_overlay_botleft()
            # 规则预警评估（防御）
            try:
                self._evaluate_warnings()
            except Exception as e:
                LOGGER.debug('Warning evaluation failed: %s', e)
            # 顶部横幅：danger 预警优先，否则警戒模式
            self.browser.overlay_update_alert(self._warning_banner())
            # 预警呈现：四家雷达条 / 座位徽章 / 两者 / 关闭
            try:
                if getattr(self.st, 'enable_warning_engine', False):
                    threats = WarningEngine.seat_threats(self._build_board_view(), self.current_warnings) \
                        if getattr(self, 'game_state', None) else []
                    self.browser.overlay_update_threats(
                        threats, getattr(self.st, 'warning_display', 'radar'))
                else:
                    self.browser.overlay_update_threats([], 'off')
            except Exception as e:
                LOGGER.debug('threat overlay failed: %s', e)
            # 学习统计已并入 AI 卡片底部，独立分析面板不再绘制
            self.browser.overlay_update_analysis([])

    def _update_overlay_alert(self):
        """ Persistent top-center alert banner while in turn-based alert mode.
        Shown every frame (not only on my turn), cleared otherwise. """
        text = ''
        gi = self.get_game_info()
        if gi and gi.in_alert:
            n = gi.n_other_reach()
            text = f"⚠ 警戒 T{gi.turn} | 立直{n}家"
        self.browser.overlay_update_alert(text)
            
        
    def request_mode(self, mitm_enabled: bool):
        """GUI 调用：请求运行时切换 MITM/Vision 模式（实际切换在 bot 线程执行）。
        True=用 MahjongCopilot(MITM)，False=用 MahjongVision(纯视觉)。"""
        if getattr(self.st, 'enable_mitm', True) == mitm_enabled:
            LOGGER.debug('Mode already %s, skip', 'MITM' if mitm_enabled else 'Vision')
            return
        self.st.enable_mitm = mitm_enabled
        self.pending_mode_switch = mitm_enabled
        LOGGER.info('Mode switch requested: %s', 'MITM' if mitm_enabled else 'Vision')

    def _apply_mode_switch(self):
        """在 bot 线程内安全启停 MITM/浏览器/Vision。"""
        target = self.pending_mode_switch
        self.pending_mode_switch = None
        if target is None:
            return
        LOGGER.info('Applying mode switch to %s', 'MITM' if target else 'Vision')
        # 先停掉当前活动（浏览器 + MITM + proxyinject + 我拉起的 Vision）
        try:
            if self.browser.is_running():
                self.browser.stop(True)
        except Exception as e:
            LOGGER.debug('stop browser on switch failed: %s', e)
        try:
            self.proxy_injector.stop(True)
        except Exception as e:
            LOGGER.debug('stop proxyinject on switch failed: %s', e)
        try:
            self.mitm_server.stop()
            self.mitm_server.clear_messages()
        except Exception as e:
            LOGGER.debug('stop mitm on switch failed: %s', e)
        try:
            if self.vision_launcher.is_running():
                self.vision_launcher.stop()
        except Exception as e:
            LOGGER.debug('stop vision on switch failed: %s', e)
        # 清掉对局状态，避免跨模式残留
        self.game_state = None
        self.game_flow_id = None
        self.lobby_flow_id = None
        self.game_exception = None
        # 按目标模式启动
        if target:
            self._create_mitm_and_proxinject()
            if self.st.auto_launch_browser:
                self.start_browser()
        else:
            try:
                self.vision_launcher.start()
            except Exception as e:
                LOGGER.error('Launch Vision on switch failed: %s', e, exc_info=True)
        self.st.save_json()
        LOGGER.info('Mode switch applied to %s', 'MITM' if target else 'Vision')

    def enable_automation(self):
        """ enable automation"""
        LOGGER.debug("Bot Manager enabling automation")
        self.st.enable_automation = True
        self.automation.decide_lobby_action()
        
        
    def disable_automation(self):
        """ disable automation"""
        LOGGER.debug("Bot Manager disabling automation")
        self.st.enable_automation = False
        self.automation.stop_previous()
        
        
    def enable_autojoin(self):
        """ enable autojoin"""
        LOGGER.debug("Enabling Auto Join")
        self.st.auto_join_game = True
        
        
    def disable_autojoin(self):
        """ disable autojoin"""
        LOGGER.debug("Disabling Auto Join")
        self.st.auto_join_game = False
        # stop any lobby tasks
        if self.automation.is_running_execution():
            name, _d = self.automation.running_task_info()
            if name in (JOIN_GAME, END_GAME):
                self.automation.stop_previous()
        
    def _create_bot(self):
        """ create Bot object based on settings"""
        try:            
            self.is_loading_bot = True
            self.bot = None
            self.bot = get_bot(self.st)
            self.game_exception = None
            LOGGER.info("Created bot: %s. Supported Modes: %s", self.bot.name, self.bot.supported_modes)
        except Exception as e:
            LOGGER.warning("Failed to create bot: %s", e, exc_info=True)
            self.bot = None
            self.game_exception = e
        self.is_loading_bot = False
        
    def _create_mitm_and_proxinject(self):
        # MITM 总开关：关闭时不启代理，改拉起纯视觉的 MahjongVision
        if not getattr(self.st, 'enable_mitm', True):
            LOGGER.info("MITM disabled -> using MahjongVision (vision-only mode)")
            try:
                self.vision_launcher.start()
            except Exception as e:
                LOGGER.error('Launch MahjongVision failed: %s', e, exc_info=True)
                self.main_thread_exception = e
            return

        # 开 MITM：若之前是我们拉起的 Vision，先停掉（避免两套 HUD 同时工作）
        try:
            if self.vision_launcher.is_running():
                self.vision_launcher.stop()
        except Exception as e:
            LOGGER.debug('Stop leftover Vision failed: %s', e)

        # create mitm and proxinject threads
        # enable proxyinject requires socks5, which disables upstream proxy
        if self.st.enable_proxinject:
            mode = mitm.SOCKS5
            LOGGER.debug("Enabling proxyinject requires socks5, and it disables upstream proxy")
        else:
            mode = mitm.HTTP

        self.mitm_server.start(self.st.mitm_port, mode, self.st.upstream_proxy)
        res = self.mitm_server.install_mitm_cert()
        if not res:
            self.main_thread_exception = utils.MitmCertNotInstalled(self.mitm_server.cert_file)
        
        if self.st.enable_proxinject:
            self.proxy_injector.start(self.st.inject_process_name, "127.0.0.1", self.st.mitm_port)
        

    def _run(self):
        """ Keep running the main loop (blocking)"""
        try:
            self._create_mitm_and_proxinject()
            if self.st.auto_launch_browser:
                self.start_browser()

            while self._stop_event.is_set() is False:   # thread main loop
                # keep processing majsoul game messages forwarded from mitm server
                self.fps_counter.frame()
                self._loop_pre_msg()
                try:                    
                    msg = self.mitm_server.get_message()
                    self._process_msg(msg)                                  
                except queue.Empty:
                    time.sleep(0.002)
                except Exception as e:
                    LOGGER.error("Error processing msg: %s",e, exc_info=True)
                    self.game_exception = e                    
                self._loop_post_msg()
                                    
            # loop ended, clean up before exit
            LOGGER.info("Shutting down browser")
            self.browser.stop(True)
            LOGGER.info("Shutting down MITM")
            self.mitm_server.stop()
            if self.proxy_injector.is_running():
                LOGGER.info("Shutting down proxy injector")
                self.proxy_injector.stop(True)
            # 只停我们拉起的 Vision（用户手动开的不动）
            try:
                if self.vision_launcher.is_running():
                    LOGGER.info("Shutting down MahjongVision launched by us")
                    self.vision_launcher.stop()
            except Exception as e:
                LOGGER.debug('Stop Vision on shutdown failed: %s', e)
            LOGGER.info("Bot manager thread ending.")         
            
        except Exception as e:
            self.main_thread_exception = e
            LOGGER.error("Bot Manager Thread Exception: %s", e, exc_info=True)
            
    
    def _loop_pre_msg(self):
        """ things to do every loop before processing msg"""
        # 运行时模式切换（GUI 请求）
        if self.pending_mode_switch is not None:
            self._apply_mode_switch()

        # 皮肤/装扮选择每 10 分钟自动落盘一次（防止异常退出丢失）
        try:
            _su = getattr(self.mitm_server.ws_data_addon, 'skin_unlock', None)
            if _su is not None and time.time() - getattr(self, '_last_skin_save', 0) >= 600:
                _su.save_config()
                self._last_skin_save = time.time()
        except Exception:
            pass

        #  update bot if needed
        if self.bot_need_update and self.is_in_game() is False:
            self._create_bot()
            self.bot_need_update = False
            
        # update mitm if needed: when no one is using mitm
        if self.mitm_proxinject_need_update:
            if not (self.browser.is_running()):
                LOGGER.debug("Updating mitm and proxy injector")
                self.proxy_injector.stop(True)
                self.mitm_server.stop()
                self._create_mitm_and_proxinject()
                self.mitm_proxinject_need_update = False
        
                
    def _loop_post_msg(self):
        # things to do in every loop after processing msg
        # check mitm（Vision 模式下 MITM 故意不启，不算错误）
        if getattr(self.st, 'enable_mitm', True) and self.mitm_server.is_running() is False:
            self.game_exception = utils.MITMException("MITM server stopped")
        else:   # clear exception
            if isinstance(self.game_exception, utils.MITMException):
                self.game_exception = None
                
        # check overlay
        if self.browser and self.browser.is_page_normal():
            if self.st.enable_overlay:
                if self.browser.is_overlay_working() is False:
                    LOGGER.debug("Bot manager attempting turning on browser overlay")
                    self.browser.start_overlay()
                    # 预热上次记录的雀魂静态资源，减少首次进游戏等待
                    if getattr(self.st, 'enable_skin_unlock', False) and getattr(self.st, 'skin_unlock_prewarm', True):
                        try:
                            urls = list(self.mitm_server.ws_data_addon.resource_urls)
                            if urls:
                                self.browser.prewarm_resources(urls)
                        except Exception as e:
                            LOGGER.debug('prewarm trigger failed: %s', e)
            else:
                if self.browser.is_overlay_working():
                    LOGGER.debug("Bot manager turning off browser overlay")
                    self.browser.stop_overlay()
        
        self.automation.automate_retry_pending(self.game_state)            # retry failed automation
        
        if not self.game_exception:     # skip on game error
            self.automation.decide_lobby_action()
            
        
    def _process_msg(self, msg:mitm.WSMessage):
        """ process websocket message from mitm server"""
        
        if msg.type == mitm.WsType.START:
            LOGGER.debug("Websocket Flow started: %s", msg.flow_id)
            
        elif msg.type == mitm.WsType.END:
            LOGGER.debug("Websocket Flow ended: %s", msg.flow_id)
            # drop any Route request ids tracked for this flow
            self.skipped_req_ids = {k for k in self.skipped_req_ids if k[0] != msg.flow_id}
            if msg.flow_id == self.game_flow_id:
                LOGGER.info("Game flow ended. processing end game")
                self._process_end_game()
                self.game_flow_id = None
            if msg.flow_id == self.lobby_flow_id:
                # lobby flow ended
                LOGGER.info("Lobby flow ended.")
                self.lobby_flow_id = None
                self.automation.on_exit_lobby()
                
        elif msg.type == mitm.WsType.MESSAGE:
            # process ws message
            # Skip routing-layer frames from newer clients (.lq.Route.*): they are
            # transport keepalives, not game/lobby RPCs. Parsing them only emits
            # 'Error: Route' warnings and, worse, RES frames with empty method can
            # desync the parser's res_type map. Filter before parsing.
            content = msg.content
            # 非 liqi 流量（浏览器遥测/同步 WS，首字节不是合法 MsgType）直接跳过，
            # 避免刷 "Failed to parse liqi msg ... 123 is not a valid MsgType"。
            if isinstance(content, bytes) and content and content[0] not in (
                    liqi.MsgType.NOTIFY.value, liqi.MsgType.REQ.value,
                    liqi.MsgType.RES.value):
                return
            if isinstance(content, bytes) and len(content) >= 3:
                # REQ/RES carry a 2-byte little-endian msg id at buf[1:3].
                # msg ids are per-flow, so key by (flow_id, msg_id).
                msg_id = struct.unpack('<H', content[1:3])[0]
                key = (msg.flow_id, msg_id)
                if content[0] == liqi.MsgType.REQ.value and b'.lq.Route.' in content:
                    self.skipped_req_ids.add(key)
                    return
                if content[0] == liqi.MsgType.RES.value and key in self.skipped_req_ids:
                    self.skipped_req_ids.discard(key)
                    return
            try:
                liqimsg = self.liqi_parser.parse(content)
            except Exception as e:
                LOGGER.warning("Failed to parse liqi msg: %s\nError: %s",
                               str(content)[:200], e)
                return
            if liqimsg is None:
                # Unknown/newer-protocol frame skipped by parser
                return
            liqi_id = liqimsg.get("id")
            liqi_type = liqimsg.get('type')
            liqi_method = liqimsg.get('method')
            # liqi_data = liqimsg['data']
            # liqi_datalen = len(liqimsg['data'])
            
            if liqi_method in METHODS_TO_IGNORE:
                ...
            
            elif (liqi_type, liqi_method) == (liqi.MsgType.RES, liqi.LiqiMethod.oauth2Login) or \
                 (liqi_type, liqi_method) == (liqi.MsgType.RES, liqi.LiqiMethod.loginSuccess):
                # lobby login msg: oauth2Login (native client) or loginSuccess (web client)
                if self.lobby_flow_id is None:  # record first time in lobby
                    LOGGER.info("Lobby login msg (%s): %s", liqi_method, liqimsg)
                    LOGGER.info("Lobby login done. lobby flow ID = %s", msg.flow_id)                   
                    self.lobby_flow_id = msg.flow_id
                    self.automation.on_lobby_login(liqimsg)                    
                else:
                    LOGGER.warning("Lobby flow exists %s, ignoring new lobby flow %s", self.lobby_flow_id, msg.flow_id)
            
            elif (liqi_type, liqi_method) == (liqi.MsgType.REQ, liqi.LiqiMethod.authGame):
                # Game Start request msg: found game flow, initialize game state
                if self.game_flow_id is None:
                    LOGGER.info("authGame msg: %s", liqimsg)
                    LOGGER.info("Game Started. Game Flow ID=%s", msg.flow_id)
                    self.game_flow_id = msg.flow_id
                    self.game_state = GameState(self.bot)    # create game state with bot
                    # 影子在线模型：仅对比建议，不出牌（可在设置关闭）
                    if getattr(self.st, 'shadow_mjapi_enabled', False):
                        try:
                            from bot.mjapi.shadow import ShadowMjapi
                            self.shadow_bot = ShadowMjapi(
                                getattr(self.st, 'shadow_mjapi_url', 'http://127.0.0.1:4001'),
                                self.game_state.seat,
                                on_result=lambda line: setattr(self, '_shadow_line', line))
                            self.game_state.shadow_feed = self.shadow_bot.feed
                        except Exception as e:
                            LOGGER.debug('Shadow bot init failed: %s', e)
                            self.shadow_bot = None
                    try:
                        self.game_state.input(liqimsg)      # authGame -> mjai:start_game, no reaction
                    except Exception as e:
                        LOGGER.error("Failed to process authGame msg: %s", e, exc_info=True)
                        self.game_exception = e
                        self._process_end_game()   # clear state; idempotent (game_state may be None)
                        return
                    self.game_exception = None
                    self.automation.on_enter_game()
                    # F7 复盘：开始录制本局
                    if getattr(self.st, 'enable_replay', False):
                        try:
                            self.mitm_server.recorder.start_game(seed=msg.flow_id)
                        except Exception as e:
                            LOGGER.debug('Replay start failed: %s', e)
                else:
                    LOGGER.warning("Game flow %s already started. ignoring new game flow %s", self.game_flow_id, msg.flow_id)
                
            elif msg.flow_id == self.game_flow_id:
                # Game Flow Message (in-Game message)
                # Feed msg to game_state for processing with AI bot
                LOGGER.debug('Game msg: %s', str(liqimsg))
                # 对局已结束（game_state 被清空）后仍可能收到 terminateGame 的
                # 残余消息，直接忽略，避免 AttributeError('NoneType' has no 'input')。
                if self.game_state is None:
                    LOGGER.debug('Game state already cleared, ignoring late msg: %s',
                                 liqimsg.get('method'))
                    return
                try:
                    reaction = self.game_state.input(liqimsg)
                except Exception as e:
                    LOGGER.error("Game state input error: %s", e, exc_info=True)
                    self.game_exception = e
                    self._process_end_game()   # clear state; idempotent guard prevents double cleanup
                    return
                # 在 bot 线程即时转存 mjai 状态快照，供 GUI 线程安全读取（预警/分析）
                self._refresh_state_snapshot()
                # F7 复盘：录制该消息；若 AI 给出了打牌推荐则记下，供采纳率统计
                if getattr(self.st, 'enable_replay', False):
                    try:
                        self.mitm_server.recorder.append({
                            'flow_id': msg.flow_id,
                            'timestamp': getattr(msg, 'timestamp', None),
                            'msg': liqimsg,
                        })
                        if reaction and reaction.get('type') == MjaiType.DAHAI:
                            self._last_ai_recommend = reaction.get('pai')
                        # 自家实际打出牌时，与最近一次 AI 推荐对比，写一条采纳标记事件
                        if (liqimsg.get('method') == liqi.LiqiAction.DiscardTile
                                and liqimsg.get('data', {}).get('seat') == self.game_state.seat
                                and self._last_ai_recommend):
                            actual = liqimsg['data'].get('tile', '')
                            actual_mjai = str(actual)
                            for ms_tile, mjai_tile in (('5mr','5m'),('5pr','5p'),('5sr','5s')):
                                actual_mjai = actual_mjai.replace(ms_tile, mjai_tile)
                            self.mitm_server.recorder.append({
                                'type': 'ai_adoption',
                                'ai_recommend': self._last_ai_recommend,
                                'actual': actual_mjai,
                                'adopted': normalize_mjai_tile(self._last_ai_recommend) == normalize_mjai_tile(actual_mjai),
                            })
                            self._last_ai_recommend = None
                    except Exception as e:
                        LOGGER.debug('Replay append failed: %s', e)
                if reaction:
                    self._do_automation(reaction)
                else:
                    self._process_idle_automation(liqimsg)
                if self.game_state is not None and self.game_state.is_game_ended:
                    self._process_end_game()
            
            elif msg.flow_id == self.lobby_flow_id:
                LOGGER.debug(
                    'Lobby msg(suppressed): id=%s, type=%s, method=%s, len=%d',
                    liqi_id, liqi_type, liqi_method, len(str(liqimsg)))

            else:
                LOGGER.debug('Other msg (ignored): %s', liqimsg)
                
    def _process_idle_automation(self, liqimsg:dict):
        """ do some idle action based on liqi msg"""
        liqi_method = liqimsg['method']
        if liqi_method == liqi.LiqiMethod.NotifyGameBroadcast:  # reply to emoji
        # {'id': -1, 'type': <MsgType.Notify: 1>, 'method': '.lq.NotifyGameBroadcast',
        # 'data': {'seat': 2, 'content': '{"emo":7}'}}
            if liqimsg["data"]["seat"] != self.game_state.seat: # not self
                self.automation.automate_send_emoji()
        else:           # move mouse around randomly
            self.automation.automate_idle_mouse_move(0.05)
        
    def _refresh_state_snapshot(self):
        """在 bot 线程读取 mjai_bot.state 并转存为纯 Python 数据。
        GUI 线程只读快照，避免跨线程触碰 Rust 对象导致 Already mutably borrowed。"""
        snap = {}
        gs = self.game_state
        mjai_bot = getattr(self.bot, 'mjai_bot', None) if self.bot else None
        if gs is None or mjai_bot is None:
            with self._snapshot_lock:
                self._state_snapshot = snap
            return
        try:
            st = mjai_bot.state          # 只在 bot 线程访问
            snap['tehai'] = list(getattr(st, 'tehai', []))
            snap['at_furiten'] = bool(getattr(st, 'at_furiten', False))
            snap['self_riichi_accepted'] = bool(getattr(st, 'self_riichi_accepted', False))
        except Exception as e:
            LOGGER.debug('state snapshot read failed: %s', e)
        with self._snapshot_lock:
            self._state_snapshot = snap

    def _get_state_snapshot(self) -> dict:
        """GUI 线程安全读取状态快照（纯数据副本）。"""
        with self._snapshot_lock:
            return dict(self._state_snapshot)

    def _process_end_game(self):
        # End game processes (idempotent: may be called from both the END frame and
        # the is_game_ended check after processing a game message)
        if self.game_state is None:
            return
        # self.game_flow_id = None
        # F7 复盘：落盘并结束录制
        if getattr(self.st, 'enable_replay', False):
            try:
                path = self.mitm_server.recorder.end_game()
                if path:
                    LOGGER.info('Replay saved: %s', path)
            except Exception as e:
                LOGGER.debug('Replay end failed: %s', e)
        self.game_state = None
        # 影子模型随对局结束清理
        if self.shadow_bot:
            try:
                self.shadow_bot.close()
            except Exception:
                pass
            self.shadow_bot = None
        self._shadow_line = ''
        if self.browser:    # fix for corner case
            self.browser.overlay_clear_guidance()
        self.game_exception = None
        self.automation.on_end_game()
            
    
    def _update_overlay_conditions_met(self) -> bool:
        if not self.st.enable_overlay:
            return False
        if self.browser is None:
            return False
        if self.browser.is_page_normal() is False:
            return False
        return True
    
        
    def _build_board_view(self) -> BoardView | None:
        """从 KyokuState 组装规则引擎所需的局面快照（只含公开信息）。"""
        gs = self.game_state
        if gs is None or gs.kyoku_state is None:
            return None
        ks = gs.kyoku_state
        # 自家手牌 34 数组 + 向听/进张（只读 bot 线程转存的快照，不碰 Rust 对象）
        snap = self._get_state_snapshot()
        hand34 = list(snap.get('tehai', [])) if len(snap.get('tehai', [])) == 34 else []
        if not hand34:
            hand34 = analyze.tiles_to_34((ks.my_tehai or []) + ([ks.my_tsumohai] if ks.my_tsumohai else []))
        shanten = analyze.shanten(hand34) if hand34 else 8
        visible = list(hand34)
        for p in range(4):
            for t in ks.discards_by_player[p]:
                i = analyze.TILE_IDX.get(normalize_mjai_tile(t))
                if i is not None:
                    visible[i] += 1
        uke = analyze.ukeire(hand34, visible)['ukeire'] if hand34 else 0
        return BoardView(
            seat=gs.seat, turn=ks.turn, oya=ks.oya,
            discards=[list(x) for x in ks.discard_order_by_player],
            melds=[list(x) for x in ks.melds_by_player],
            reach=list(ks.player_reach),
            dora_indicators=list(ks.doras_ms),
            scores=list(gs.player_scores or [25000]*4),
            my_hand34=hand34, my_shanten=shanten, my_ukeire=uke,
            furiten=bool(snap.get('at_furiten', False)),
        )

    def _evaluate_warnings(self):
        """评估规则预警，只更新 current_warnings（不直接写 HUD，由 update_overlay 统一绘制）。"""
        if not getattr(self.st, 'enable_warning_engine', False):
            self.current_warnings = []
            return
        board = self._build_board_view()
        self.current_warnings = self.warning_engine.evaluate(board) if board else []
        # 详情浮层（HUD 角落按钮展开）
        detail_lines = []
        for w in self.current_warnings:
            detail_lines.extend(w.detail_lines())
            detail_lines.append('')
        if not detail_lines:
            detail_lines = ['（当前无预警）']
        try:
            self.browser.overlay_update_warning_detail(detail_lines)
        except Exception as e:
            LOGGER.debug('warning detail update failed: %s', e)

    def _warning_banner(self) -> str:
        """顶部横幅文本：danger 级预警优先，否则回退到警戒模式提示。"""
        danger = [w for w in self.current_warnings if w.level == 'danger']
        if danger:
            return f"🚨 {danger[0].title}"
        gi = self.get_game_info()
        if gi and gi.in_alert:
            # 立直家相对方位（下家/对家/上家）
            from game.warning_rules import relative_seat, RELATIVE_NAMES
            reach_names = []
            for p, reached in enumerate(gi.player_reached):
                if reached and p != gi.self_seat:
                    reach_names.append(RELATIVE_NAMES.get(relative_seat(p, gi.self_seat), ''))
            who = '、'.join(reach_names)
            return f"⚠ 警戒 T{gi.turn} | 立直{gi.n_other_reach()}家" + (f"({who})" if who else '')
        return ''

    def _get_analysis_lines(self) -> list[str]:
        """生成辅助学习/防御分析文本行（向听/进张/危险度/花色预警/得点估计）。
        只读 bot state 与 game_state，不修改任何状态；异常时返回空列表。"""
        if getattr(self.st, 'hud_data_mode', 'realtime') == 'off':
            return []
        lines = []
        try:
            gi = self.get_game_info()
            gs = self.game_state
            if gi is None or gs is None:
                return []
            ks = gs.kyoku_state
            # 自家 34 手牌：只读 bot 线程转存的快照（含 14 张摸牌），不碰 Rust 对象
            snap = self._get_state_snapshot()
            hand34 = list(snap.get('tehai', [])) if len(snap.get('tehai', [])) == 34 else None
            if not hand34:
                hand34 = analyze.tiles_to_34((ks.my_tehai or []) + ([ks.my_tsumohai] if ks.my_tsumohai else []))
            # 可见牌 = 自己手牌 + 各家牌河 + 自己副露
            visible = list(hand34)
            for p in range(4):
                for t in ks.discards_by_player[p]:
                    i = analyze.TILE_IDX.get(normalize_mjai_tile(t))
                    if i is not None:
                        visible[i] += 1
            # 向听 / 进张
            if getattr(self.st, 'hud_show_shanten_ukeire', False):
                cur = analyze.shanten(hand34)
                uke = analyze.ukeire(hand34, visible)
                tile_strs = ' '.join(f"{t}×{n}" for t, n in uke['tiles'][:3])
                lines.append(f"📈 向听{cur} 进张{uke['ukeire']} ({tile_strs})")
            # 花色预警
            if getattr(self.st, 'hud_show_suit_warning', False):
                melds = [[] for _ in range(4)]
                warnings = analyze.suit_warning(ks.discards_by_player, melds, seat=gs.seat)
                for w in warnings:
                    lines.append(f"⚠ {['东','南','西','北'][w['seat']]} {w['suit']}{w['count']}/{w['total']} {w['type']}")
            # 危险度（对当前 AI 推荐的打牌）
            if getattr(self.st, 'hud_show_danger', False):
                reaction = self.get_pending_reaction()
                if reaction and reaction.get('type') == MjaiType.DAHAI:
                    pai = reaction.get('pai')
                    if pai:
                        dz = analyze.danger_level(pai, ks.discards_by_player,
                                                  ks.player_reach, gs.seat, ks.doras_ms)
                        label = {'safe':'安全','caution':'注意','danger':'危险','extreme':'极危'}[dz['level']]
                        tags = '/'.join(dz['tags']) if dz['tags'] else ''
                        lines.append(f"🛡 舍{pai} 放铳:{label} {tags}")
            # 得点估计
            if getattr(self.st, 'hud_show_score', False):
                sc = analyze.score_estimate(hand34, [], ks.doras_ms,
                                            is_riichi=ks.self_in_reach)
                lines.append(f"💰 {sc['estimate']} ({'+'.join(sc['roles']) or '无役'})")
            # 实时胜率 / 顺位概率（本地启发式估计，非在线服务）
            if getattr(self.st, 'hud_show_winrate', True):
                reaction_now = self.get_pending_reaction()
                discard = (reaction_now.get('pai') if reaction_now
                           and reaction_now.get('type') == MjaiType.DAHAI else None)
                # 模型置信度：直接取 meta_options 的 softmax 权重（无需联网）
                if reaction_now and reaction_now.get('meta_options'):
                    top = reaction_now['meta_options'][0]
                    lines.append(f"🧠 模型置信 {top[1]*100:.0f}% ({top[0]})")
                board = self._build_board_view()
                # 蒙特卡洛较贵，按局面签名缓存，避免每帧重复计算
                sig = (
                    tuple(hand34), tuple(ks.player_scores or []),
                    ks.kyoku, ks.honba, ks.turn, tuple(ks.player_reach),
                    discard, getattr(self.st, 'hud_show_winrate', True),
                )
                if getattr(self, '_winrate_cache_sig', None) != sig:
                    self._winrate_cache_sig = sig
                    self._winrate_cache_line = winrate_mod.format_winrate_line(
                        winrate_mod.winrate_estimate(
                            board, discard_tile=discard,
                            kyoku=ks.kyoku, honba=ks.honba or 0))
                wr_line = getattr(self, '_winrate_cache_line', None)
                if wr_line:
                    lines.append(wr_line)
                # 影子模型分歧（仅提示，不影响出牌）
                shadow_line = getattr(self, '_shadow_line', '')
                if shadow_line:
                    lines.append(shadow_line)
        except Exception as e:
            LOGGER.debug('Analysis lines failed: %s', e)
        return lines

    def _update_overlay_guide(self):
        # Update overlay guide given pending reaction
        reaction = self.get_pending_reaction()
        if reaction:
            # Mark genbutsu (safe against all reached opponents) among the options.
            # In alert mode also show relative safety (🟡n/total reached opponents discarded it).
            gi = self.get_game_info()
            safe_tiles = set(gi.safe_tiles) if gi else None
            partial_safe = gi.partial_safe if gi and gi.in_alert else None
            n_reached = gi.n_other_reach() if gi else 0
            guide, options = mjai_reaction_2_guide(reaction, 3, self.st.lan(), safe_tiles, partial_safe, n_reached)
            # Alert banner in the guide title so the user knows alert mode is on
            title = self.st.lan().OPTIONS_TITLE
            if gi and gi.in_alert:
                title = f"⚠ T{gi.turn} " + title
            # 学习统计并入 AI 卡片底部（原独立分析面板取消）
            footer = self._get_analysis_lines() if getattr(self.st, 'hud_data_mode', 'realtime') == 'realtime' else []
            self.browser.overlay_update_guidance(guide, title, options, footer=footer)
        else:
            self.browser.overlay_clear_guidance()
            
        
    def _update_overlay_botleft(self):
        # update overlay bottom left text        
        # maj copilot
        text = '😸' + self.st.lan().APP_TITLE

        # Model
        model_text = '🤖'
        if self.is_bot_created():
            model_text += self.st.lan().MODEL + ": " + self.st.model_type
        else:
            model_text += self.st.lan().MODEL_NOT_LOADED
        
        # autoplay
        if self.st.enable_automation:
            autoplay_text = '✅' + self.st.lan().AUTOPLAY + ': ' + self.st.lan().ON
        else:
            autoplay_text = '⬛' + self.st.lan().AUTOPLAY + ': ' + self.st.lan().OFF
        if self.automation.is_running_execution():
            autoplay_text += "🖱️⏳"

        # line 4
        if self.main_thread_exception:
            line = '❌' + self.st.lan().MAIN_THREAD_ERROR
        elif self.game_exception:
            line = '❌' + self.st.lan().GAME_ERROR
        elif self.is_browser_zoom_off():
            line = '❌' + self.st.lan().CHECK_ZOOM
        elif self.is_game_syncing():
            line = '⏳'+ self.st.lan().SYNCING
        elif self.is_bot_calculating():
            line = '⏳'+ self.st.lan().CALCULATING
        elif self.is_in_game():
            line = '▶️' + self.st.lan().GAME_RUNNING
        else:
            line = '🟢' + self.st.lan().READY_FOR_GAME            
        
        text = '\n'.join((text, model_text, autoplay_text, line))       
        self.browser.overlay_update_botleft(text)

    
    def _do_automation(self, reaction:dict):
        # auto play given mjai reaction        
        if not reaction:    # no reaction given
            return False
        
        try:
            self.automation.automate_action(reaction, self.game_state)
        except Exception as e:
            LOGGER.error("Failed to automate action for %s: %s", reaction['type'], e, exc_info=True)


def mjai_reaction_2_guide(reaction:dict, max_options:int=3, lan_str:LanStr=LanStr(), safe_tiles:set=None, partial_safe:dict=None, n_reached:int=0) -> tuple[str, list]:
    """ Convert mjai reaction message to language specific AI guide 
    params:
        reaction(dict): reaction (output) message from mjai bot
        max_options(int): number of options to display. 0 to display no options
        lan_str(LanString): language specific string constants
        
    return:
        (action_str, options): action_str is the recommended action
        options is a list of options (str, float), each option being a tuple of tile str and a percentage number
        safe_tiles: set/list of normalized genbutsu tile codes; if a candidate tile is in it,
            a safety marker is appended to its display name.
        partial_safe: dict tile->count of reached opponents who discarded it (relative safety).
        n_reached: number of reached opponents.

        sample output for Chinese:
        ("立直,切[西]", [("[西]", 0.9111111), ("立直", 0.077777), ("[一索]", 0.0055555)])
        """

    if reaction is None:
        raise ValueError("Input reaction is None")
    re_type = reaction['type']
    
    def get_tile_str(mjai_tile:str):    # unicode + language specific name
        return MJAI_TILE_2_UNICODE[mjai_tile] + lan_str.mjai2str(mjai_tile)
    pai = reaction.get('pai', None)
    if pai:
        tile_str =  get_tile_str(pai)
    
    if re_type == MjaiType.DAHAI:
        action_str = f"{lan_str.DISCARD}{tile_str}"
    elif re_type == MjaiType.NONE:
        action_str = ActionUnicode.PASS + lan_str.PASS
    elif re_type == MjaiType.PON:
        action_str = f"{ActionUnicode.PON}{lan_str.PON}{tile_str}"
    elif re_type == MjaiType.CHI:
        comsumed = reaction['consumed']
        comsumed_strs = [f"{get_tile_str(x)}" for x in comsumed]
        action_str = f"{ActionUnicode.CHI}{lan_str.CHI}{tile_str}({''.join(comsumed_strs)})"         
    elif re_type == MjaiType.KAKAN:
        action_str = f"{ActionUnicode.KAN}{lan_str.KAN}{tile_str}({lan_str.KAKAN})"
    elif re_type == MjaiType.DAIMINKAN:
        action_str = f"{ActionUnicode.KAN}{lan_str.KAN}{tile_str}({lan_str.DAIMINKAN})"
    elif re_type == MjaiType.ANKAN:
        tile_str = get_tile_str(reaction['consumed'][1])
        action_str = f"{ActionUnicode.KAN}{lan_str.KAN}{tile_str}({lan_str.ANKAN})"
    elif re_type == MjaiType.REACH: # attach reach dahai options
        reach_dahai_reaction = reaction['reach_dahai']
        dahai_action_str, _dahai_options = mjai_reaction_2_guide(reach_dahai_reaction, 0, lan_str)
        action_str = f"{ActionUnicode.REACH}{lan_str.RIICHI}," + dahai_action_str
    elif re_type == MjaiType.HORA:
        if reaction['actor'] == reaction['target']:
            action_str = f"{ActionUnicode.AGARI}{lan_str.AGARI}({lan_str.TSUMO})"
        else:
            action_str = f"{ActionUnicode.AGARI}{lan_str.AGARI}({lan_str.RON})"
    elif re_type == MjaiType.RYUKYOKU:
        action_str = f"{ActionUnicode.RYUKYOKU}{lan_str.RYUKYOKU}"
    elif re_type == MjaiType.NUKIDORA:
        action_str = f"{lan_str.NUKIDORA}{MJAI_TILE_2_UNICODE['N']}"
    else:
        action_str = lan_str.mjai2str(re_type)
    
    options = []
    if max_options > 0 and 'meta_options' in reaction:
        # process options. display top options with their weights
        meta_options = reaction['meta_options'][:max_options]
        if meta_options:
            for (code, q) in meta_options:      # code is in MJAI_MASK_LIST
                if code in MJAI_TILES_34 or code in MJAI_AKA_DORAS:
                    # if it is a tile
                    name_str = get_tile_str(code)
                    # Append a safety marker if this tile is genbutsu (safe vs all reached opponents)
                    norm = normalize_mjai_tile(code)
                    if safe_tiles and norm in safe_tiles:
                        name_str += SAFE_TILE_MARK
                    elif partial_safe and n_reached > 1 and partial_safe.get(norm, 0) > 0:
                        # Alert mode: relative safety - discarded by SOME (not all) reached opponents
                        name_str += PARTIAL_SAFE_MARK.format(n=partial_safe[norm], total=n_reached)
                elif code == MjaiType.NUKIDORA:
                    name_str = lan_str.mjai2str(code) + MJAI_TILE_2_UNICODE['N']
                else:
                    name_str = lan_str.mjai2str(code)
                options.append((name_str, q))
        
    return (action_str, options)
