""" Game Broswer class for controlling maj-soul web client operations

模块职责
--------
用 Playwright 驱动 Chromium/系统浏览器打开雀魂网页版，并提供：
  1. 浏览器生命周期（启动/停止/重启）
  2. HUD 叠加层（canvas 注入 + 拖动把手 + 详情浮层）
  3. 鼠标/键盘/滚轮事件投递（供 automation 使用）
  4. 截图（供视觉方案或调试）

⚠️ 线程铁律（本项目最容易踩的坑）
--------------------------------
**只有 BrowserThread 可以碰 `self.page`。其他任何线程直接调用
`page.evaluate()` / `page.click()` 都会异常或静默失败。**

所有跨线程操作必须走 `_action_queue`：
::

    # 任意线程（GUI / BotThread）
    self.browser.overlay_update_guidance(...)        # 公开方法内部封装
        └─ self._action_queue.put(lambda: self._action_xxx(...))
              └─ BrowserThread 主循环 action() 执行

本文件中 `_action_queue` 出现 20+ 次，全部遵循此单向投递模式。

启动失败的处理
--------------
`start()` 只负责起线程，实际结果写到 `self.last_error`（供 GUI 展示），
因为 Playwright 的异常发生在 BrowserThread 内，无法同步冒泡。
因此调用方需轮询 `is_page_normal()` / `get_last_error()`。

常见故障
--------
- HUD 不显示：先查日志 `pageerror`（JS 报错）；再查 `is_overlay_working()`
- HUD 挡打牌：canvas 必须 `pointerEvents='none'`（拖动手柄是独立小 DOM）
- 全屏窗口很小：不能用 `--kiosk`，必须 `--window-size` + `viewport`
- 系统 Edge 起不来：CDP 版本跨度过大，`channel_fallback_order` 会自动回退 bundled
- 鼠标动作卡住：`ACTION_WAIT_TIMEOUT`（10s）超时保护，见 `_wait_action`
"""
import logging
import time
import threading
import queue
import os

from io import BytesIO
from playwright._impl._errors import TargetClosedError
from playwright.sync_api import sync_playwright, BrowserContext, Page
from common import utils
from common.utils import Folder, FPSCounter, list_children
from common.log_helper import LOGGER
from . import hud_style

# Max time (seconds) a caller will block waiting for a queued mouse action.
# Prevents the automation thread from hanging forever if the browser thread dies
# or an action raises before setting its finish event.
ACTION_WAIT_TIMEOUT = 10.0

# 浏览器内核 fallback 顺序：按顺序尝试，第一个成功的即使用。
# 'bundled' = Playwright 自带 Chromium（不含 channel 参数）
CHANNEL_FALLBACK = {
    'bundled': ['bundled'],
    'msedge': ['msedge', 'bundled'],
    'chrome': ['chrome', 'bundled'],
    'auto': ['msedge', 'chrome', 'bundled'],
}


def channel_fallback_order(channel: str) -> list:
    """返回给定设置下的浏览器尝试顺序。未知值回退到 bundled。

    >>> channel_fallback_order('msedge')
    ['msedge', 'bundled']
    >>> channel_fallback_order('auto')
    ['msedge', 'chrome', 'bundled']
    >>> channel_fallback_order('whatever')
    ['bundled']
    """
    return list(CHANNEL_FALLBACK.get(channel, ['bundled']))

class GameBrowser:
    """ Wrapper for Playwright browser controlling maj-soul operations
    Browser runs in a thread, and actions are queued to be processed by the thread"""

    def __init__(self, width:int, height:int, setting=None):
        """ Set browser with viewport size (width, height)
        setting: optional Settings instance, used for HUD appearance config"""
        self.width = width
        self.height = height
        self.st = setting
        # ⚠️ 跨线程操作 page 的**唯一合法通道**。
        # 任意线程（GUI/BotThread）都只能 put 一个无参 lambda，
        # 由 BrowserThread 在 `_run_browser_and_action_queue` 的主循环里执行。
        # 直接调用 `self.page.xxx()` 会因 Playwright sync API 的线程绑定而失败。
        self._action_queue = queue.Queue()       # thread safe queue for actions
        self._stop_event = threading.Event()    # set this event to stop processing actions
        self._browser_thread = None

        self.init_vars()

    def init_vars(self):
        """ initialize internal variables"""
        self.context:BrowserContext = None
        self.page:Page = None        # playwright page, only used by thread
        self.fps_counter = FPSCounter()

        # for tracking page info
        self._page_title:str = None
        self._last_update_time:float = 0
        self.zoomlevel_check:float = None
        self.last_error:str = None          # last browser start/runtime error, for GUI display

        # overlay info
        self._canvas_id = None              # for overlay
        self._detail_btn_id = None          # 角落"详情"小按钮 (DOM)
        self._detail_panel_id = None        # 详情浮层 (DOM)
        self._detail_expanded = False
        self._last_botleft_text = None
        self._last_guide = None
        self._last_analysis = None          # last analysis panel key (dedup)
        self._last_threats = None           # last threat overlay key (dedup)
        self._last_option_count = 4         # guide option count, for exact clear region
        self._last_alert_text = None        # top-center alert banner
        # Lock guarding overlay dedup state shared between GUI thread and BrowserThread
        self._overlay_lock = threading.Lock()

    def __del__(self):
        """兜底清理：正常路径由 bot_manager 显式 stop(join_thread=True)，
        这里只做非阻塞信号，避免在 GC 线程里 join 死锁。"""
        try:
            self.stop()
        except Exception:
            pass

    def start(self, url:str, proxy:str=None, width:int=None, height:int=None, enable_chrome_ext:bool=False, fullscreen:bool=False, channel:str='bundled'):
        """ Launch the browser in a thread, and start processing action queue
        params:
            url(str): url of the page to open upon browser launch
            proxy(str): proxy server to use. e.g. http://1.2.3.4:555"
            width, height: viewport width and height
            enable_ext: True to enable chrome extensions
            channel(str): browser engine: 'bundled' | 'msedge' | 'chrome' | 'auto'
        """
        # using thread here to avoid playwright sync api not usable in async context (textual) issue
        if self.is_running():
            logging.info('Browser already running.')
            return
        if width is not None:
            self.width = width
        if height is not None:
            self.height = height
        self._clear_action_queue()
        self._stop_event.clear()
        self.last_error = None      # clear previous error on (re)start
        self._browser_thread = threading.Thread(
            target=self._run_browser_and_action_queue,
            args=(url, proxy, enable_chrome_ext, fullscreen, channel),
            name="BrowserThread",
            daemon=True)
        self._browser_thread.start()


    def _run_browser_and_action_queue(self, url:str, proxy:str, enable_chrome_ext:bool=False, fullscreen:bool=False, channel:str='bundled'):
        """ run browser and keep processing action queue (blocking)"""
        
        if proxy:
            proxy_object = {"server": proxy}
        else:
            proxy_object = None

        # read all subfolder names from Folder.CRX and form extension list
        if enable_chrome_ext:
            extensions_list = list_children(Folder.CHROME_EXT, True, False, True)
            # extensions_list = []
            # for root, dirs, files in os.walk(utils.sub_folder(Folder.CHROME_EXT)):
            #     for extension_dir in dirs:
            #         extensions_list.append(os.path.join(root, extension_dir))
            LOGGER.info('Extensions loaded: %s', extensions_list)
            disable_extensions_except_args = "--disable-extensions-except=" + ",".join(extensions_list)
            load_extension_args = "--load-extension=" + ",".join(extensions_list)

        LOGGER.info('Starting Chromium, viewport=%dx%d, proxy=%s, fullscreen=%s',
                    self.width, self.height, proxy, fullscreen)
        # 全屏策略：不用 --kiosk + viewport=None（在本机多显示器环境下 kiosk 不生效、
        # 窗口只有 864x569），改为显式 viewport + --start-maximized/--window-size。
        # HUD 几何与 viewport 都用同一个配置尺寸，保证悬浮窗布局与预览一致。
        common_args = ["--noerrdialogs", "--no-sandbox", "--force-device-scale-factor=1"]
        if fullscreen:
            # --start-maximized 在多显示器/虚拟屏下会被窗口管理器限制成小尺寸，
            # 只用 --window-size 精确指定；viewport 也设为同尺寸，HUD 几何一致。
            common_args += [f"--window-size={self.width},{self.height}",
                            "--window-position=0,0"]
        viewport = {'width': self.width, 'height': self.height}

        # 按 channel 进行尝试，失败自动回退（bundled 兜底）
        order = channel_fallback_order(channel)
        LOGGER.info('Browser channel setting=%s, attempt order=%s', channel, order)

        def _launch(ch: str):
            """用指定 channel 启动 persistent context。'bundled' 不传 channel。"""
            kwargs = dict(
                # 不同内核用独立 profile 目录，避免回退时被前一次占用/污染
                user_data_dir=utils.sub_folder(Folder.BROWSER_DATA) if ch == 'bundled'
                              else utils.sub_folder(os.path.join(Folder.BROWSER_DATA, f'profile_{ch}')),
                headless=False,
                viewport=viewport,
                proxy=proxy_object,
                ignore_default_args=["--enable-automation"],
            )
            if ch != 'bundled':
                kwargs['channel'] = ch
            if enable_chrome_ext:
                kwargs['args'] = common_args + [disable_extensions_except_args, load_extension_args]
            else:
                kwargs['args'] = common_args
            return playwright.chromium.launch_persistent_context(**kwargs)

        self.context = None
        used_channel = None
        with sync_playwright() as playwright:
            for ch in order:
                try:
                    self.context = _launch(ch)
                    used_channel = ch
                    LOGGER.info('Browser launched with channel=%s', ch)
                    break
                except Exception as e:
                    self.last_error = f'{ch}: {e}'
                    LOGGER.warning('Browser launch failed for channel=%s: %s', ch, e)
            if self.context is None:
                LOGGER.error('All browser channels failed (%s). Last error: %s',
                             order, self.last_error)
                return

            try:
                self.page = self.context.new_page()
                self.setup_detail_toggle()
                self.page.goto(url)
                # 注意：fullscreen 时 Playwright 的 viewport=None 会用窗口默认尺寸，
                # 之前这里读 innerWidth 同步会把 HUD 几何改成 1280x720 导致悬浮窗布局错乱。
                # 现在保持 self.width/self.height 为配置值，HUD 按配置尺寸绘制。
                if fullscreen:
                    LOGGER.info('Fullscreen mode: HUD uses configured size %dx%d',
                                self.width, self.height)
            except Exception as e:
                self.last_error = str(e)
                LOGGER.error('Error opening page. Check if certificate is installed. \n%s',e)

            # # Do not allow new page tab
            # def on_page(page:Page):
            #     LOGGER.info("Closing additional page. Only one Majsoul page is allowed")
            #     page.close()

            # if not enable_extensions:
            #     self.context.on("page", on_page)

            self._clear_action_queue()
            # keep running actions until stop event is set
            while self._stop_event.is_set() is False:
                self.fps_counter.frame()
                try:        # test if page is stil alive
                    if time.time() - self._last_update_time > 1:
                        self._page_title = self.page.title()
                        # check zoom level
                        self.zoomlevel_check = self.page.evaluate("() => window.devicePixelRatio")
                        self._last_update_time = time.time()
                except Exception as e:
                    self.last_error = f"Page error: {e}"
                    LOGGER.warning("Page error %s. exiting.", e)
                    break

                try:
                    action = self._action_queue.get_nowait()
                    action()
                    # LOGGER.debug("Browser action %s",str(action))
                except queue.Empty:
                    time.sleep(0.002)
                except Exception as e:
                    LOGGER.error('Error processing action: %s', e, exc_info=True)

            # stop event is set: close browser
            LOGGER.debug("Closing browser")
            try:
                if self.page.is_closed() is False:
                    self.page.close()
                if self.context:
                    self.context.close()
            except TargetClosedError as e:
                # ok if closed already
                pass
            except Exception as e:
                LOGGER.error('Error closing browser: %s', e ,exc_info=True)
            self.init_vars()
        return

    def _clear_action_queue(self):
        """ Clear the action queue"""
        while True:
            try:
                self._action_queue.get_nowait()
            except queue.Empty:
                break

    def stop(self, join_thread:bool=False):
        """ Shutdown browser thread"""
        if self.is_running():
            self._stop_event.set()
            if join_thread:
                self._browser_thread.join()
            self._browser_thread = None

    def is_running(self):
        """ return True if browser thread is still running"""
        if self._browser_thread and self._browser_thread.is_alive():
            return True
        else:
            return False

    def get_last_error(self) -> str:
        """Return the last browser start/runtime error message, or None."""
        return self.last_error

    def is_page_normal(self):
        """ return True if page is loaded """
        if self.page:
            if self._page_title:
                return True
        else:
            return False

    def prewarm_resources(self, urls: list):
        """Queue action: 用隐藏 iframe 预取上次记录的雀魂静态资源，焐热浏览器缓存。
        失败静默，不影响主页面。"""
        if not urls:
            return
        urls = list(urls)[:80]   # 限量，避免启动拖慢
        self._action_queue.put(lambda: self._action_prewarm_resources(urls))

    def _action_prewarm_resources(self, urls: list):
        if not self.is_overlay_working() or not self.page:
            return
        try:
            js = """
            (() => {
              try {
                const urls = %s;
                urls.forEach(u => {
                  try { const i = new Image(); i.src = u; } catch (e) {}
                });
              } catch (e) {}
            })()""" % __import__('json').dumps(urls, ensure_ascii=False)
            self.page.evaluate(js)
            LOGGER.info('Prewarmed %d static resources', len(urls))
        except Exception as e:
            LOGGER.debug('prewarm failed: %s', e)

    def refresh_hud_style(self):
        """Queue a HUD style refresh. Thread-safe: called from the GUI thread on
        settings save, while all Playwright calls must stay on BrowserThread."""
        self._action_queue.put(self._action_refresh_hud)

    def _action_refresh_hud(self):
        """Re-apply current HUD style/theme on the browser thread."""
        if not self.is_overlay_working():
            return
        try:
            if self._last_guide:
                line1, title, options = self._last_guide
                self._action_overlay_update_guide(line1, title, options)
            if self._last_botleft_text:
                self._action_overlay_update_botleft(self._last_botleft_text)
        except Exception as e:
            LOGGER.warning('HUD style refresh failed: %s', e)

    def _hud_conf(self):
        """Return (style, theme, opacity, scale) from settings, with safe defaults."""
        if self.st is None:
            return ('card', 'jade', 0.62, 1.0)
        return (
            getattr(self.st, 'hud_style', 'card'),
            getattr(self.st, 'hud_theme', 'jade'),
            getattr(self.st, 'hud_opacity', 0.62),
            getattr(self.st, 'hud_scale', 1.0),
        )

    def _hud_offset(self):
        """Return (offset_x, offset_y) pixel offsets from settings."""
        if self.st is None:
            return (0, 0)
        return (getattr(self.st, 'hud_offset_x', 0), getattr(self.st, 'hud_offset_y', 0))

    def _panel_offset(self, name: str):
        """Return (dx, dy) saved drag offset for a HUD panel."""
        if getattr(self.st, 'hud_panel_mode', 'drag') == 'static' or self.st is None:
            return (0, 0)
        pos = getattr(self.st, 'hud_panel_positions', None) or {}
        val = pos.get(name)
        if isinstance(val, (list, tuple)) and len(val) == 2:
            return (int(val[0]), int(val[1]))
        return (0, 0)

    def is_overlay_working(self):
        """ return True if overlay is on and working"""
        if self.page is None:
            return False
        if self._canvas_id is None:
            return False
        return True

    def _wait_action(self, finish_event:threading.Event, desc:str):
        """Wait for a queued action with a bounded timeout.
        Returns True if the action completed, False on timeout (with a warning)."""
        if finish_event.wait(ACTION_WAIT_TIMEOUT):
            return True
        LOGGER.warning("Action '%s' timed out after %.1fs (browser thread may be stalled)",
                       desc, ACTION_WAIT_TIMEOUT)
        return False

    def mouse_move(self, x:int, y:int, steps:int=5, blocking:bool=False):
        """ Queue action: mouse move to (x,y) on viewport
        if block, wait until action is done"""
        finish_event = threading.Event()
        self._action_queue.put(lambda: self._action_mouse_move(x, y, steps, finish_event))
        if blocking:
            self._wait_action(finish_event, 'mouse_move')

    def mouse_click(self, delay:float=80, blocking:bool=False):
        """ Queue action: mouse click at (x,y) on viewport
        if block, wait until action is done"""
        finish_event = threading.Event()
        self._action_queue.put(lambda: self._action_mouse_click(delay, finish_event))
        if blocking:
            self._wait_action(finish_event, 'mouse_click')

    def mouse_down(self, blocking:bool=False):
        """ Queue action: mouse down on page"""
        finish_event = threading.Event()
        self._action_queue.put(lambda: self._action_mouse_down(finish_event))
        if blocking:
            self._wait_action(finish_event, 'mouse_down')

    def mouse_up(self,blocking:bool=False):
        """ Queue action: mouse up on page"""
        finish_event = threading.Event()
        self._action_queue.put(lambda: self._action_mouse_up(finish_event))
        if blocking:
            self._wait_action(finish_event, 'mouse_up')

    def mouse_wheel(self, dx:float, dy:float, blocking:bool=False):
        """ Queue action for mouse wheel"""
        finish_event = threading.Event()
        self._action_queue.put(lambda: self._action_mouse_wheel(dx, dy, finish_event))
        if blocking:
            self._wait_action(finish_event, 'mouse_wheel')

    def auto_hu(self):
        """ Queue action: Autohu action"""
        self._action_queue.put(self._action_autohu)

    def start_overlay(self):
        """ Queue action: Start showing the overlay"""
        with self._overlay_lock:
            self._last_botleft_text = None
            self._last_guide = None
            self._last_analysis = None
            self._last_alert_text = None
        self._action_queue.put(self._action_start_overlay)

    def stop_overlay(self):
        """ Queue action: Stop showing the overlay"""
        self._action_queue.put(self._action_stop_overlay)

    def overlay_update_guidance(self, guide_str:str, option_subtitle:str, options:list, footer=None):
        """ Queue action: update text area
        params:
            guide_str(str): AI guide str (recommendation action)
            option_subtitle(str): subtitle for options (display before option list)
            options(list): list of (str, float), indicating action/tile with its probability
            footer(list): 可选，分析小字合并进卡片底部 """
        key = (guide_str, option_subtitle, list(options), tuple(footer or []))
        with self._overlay_lock:
            if self._last_guide == key:  # skip if same guide
                return
            self._last_guide = key       # dedup in GUI thread; BrowserThread no longer writes
        self._action_queue.put(lambda: self._action_overlay_update_guide(
            guide_str, option_subtitle, options, footer or []))

    def overlay_clear_guidance(self):
        """ Queue action: clear overlay text area"""
        with self._overlay_lock:
            if self._last_guide is None:  # skip if already cleared
                return
            self._last_guide = None
        self._action_queue.put(self._action_overlay_clear_guide)

    def overlay_update_analysis(self, lines:list):
        """Queue action: draw auxiliary learning/defense analysis panel."""
        key = tuple(lines)
        with self._overlay_lock:
            if key == self._last_analysis:
                return
            self._last_analysis = key
        self._action_queue.put(lambda: self._action_overlay_update_analysis(lines))

    def _action_overlay_update_analysis(self, lines:list):
        if not self.is_overlay_working():
            return
        style, theme, opacity, scale = self._hud_conf()
        ox, oy = self._hud_offset()
        js = hud_style.js_draw_analysis(
            self._canvas_id, self.width, self.height, lines,
            style=style, theme=theme, opacity=max(0.3, min(0.8, opacity)), scale=scale,
            offset_x=ox, offset_y=oy)
        self.page.evaluate(js)

    def overlay_update_threats(self, threats:list, mode:str='radar'):
        """Queue action: draw threat radar (A) / seat badges (C) / both / off."""
        key = (mode, tuple((t.get('seat'), t.get('level'), t.get('yaku'), t.get('confidence'))
                           for t in threats))
        if key == getattr(self, '_last_threats', None):
            return
        self._last_threats = key
        self._action_queue.put(lambda: self._action_update_threats(threats, mode))

    def _action_update_threats(self, threats:list, mode:str):
        if not self.is_overlay_working():
            return
        style, theme, opacity, scale = self._hud_conf()
        # 先清空旧的雷达/徽章区域
        self.page.evaluate(hud_style.js_clear_threats(self._canvas_id, self.width, self.height))
        if mode in ('radar', 'both'):
            rx, ry = self._panel_offset('radar')
            self.page.evaluate(hud_style.js_draw_threat_radar(
                self._canvas_id, self.width, self.height, threats,
                theme=theme, opacity=max(0.6, min(0.92, opacity)), scale=scale,
                offset_x=rx, offset_y=ry))
        if mode in ('badges', 'both'):
            bx, by = self._panel_offset('badges')
            js = hud_style.js_draw_seat_badges(
                self._canvas_id, self.width, self.height, threats,
                theme=theme, opacity=opacity, scale=scale,
                offset_x=bx, offset_y=by)
            if js:
                self.page.evaluate(js)

    def setup_detail_toggle(self):
        """Expose a JS->Python binding for the corner detail button.
        Called once after page is created, before overlay starts."""
        try:
            self.page.expose_binding("__mj_detail_toggle", lambda source: self._on_detail_toggle())
        except Exception as e:
            LOGGER.debug('detail toggle binding setup failed: %s', e)
        try:
            self.page.expose_binding("__mj_save_hud_pos", lambda source, name, x, y: self._on_save_hud_pos(name, x, y))
        except Exception as e:
            LOGGER.debug('hud pos binding setup failed: %s', e)

    def _on_save_hud_pos(self, name: str, x: int, y: int):
        """JS 拖动把手回报新位置：换算成相对默认位置的偏移，写入设置。"""
        try:
            if getattr(self.st, 'hud_panel_mode', 'drag') == 'static':
                return
            defaults = {'guide': (self.width * 0.755, self.height * 0.06),
                        'radar': (self.width * 0.02, self.height * 0.02),
                        'badges': (self.width * 0.97, self.height * 0.35)}
            if name not in defaults:
                return
            dx = int(x - defaults[name][0]); dy = int(y - defaults[name][1])
            if not hasattr(self.st, 'hud_panel_positions') or self.st.hud_panel_positions is None:
                self.st.hud_panel_positions = {}
            self.st.hud_panel_positions[name] = [dx, dy]
            self.st.save_json()
            LOGGER.info('HUD panel %s moved to offset (%d,%d)', name, dx, dy)
        except Exception as e:
            LOGGER.debug('save hud pos failed: %s', e)

    def _on_detail_toggle(self):
        """Called from JS click on browser thread; toggles detail panel visibility."""
        try:
            self._detail_expanded = not self._detail_expanded
            vis = 'block' if self._detail_expanded else 'none'
            self.page.evaluate(
                f"(() => {{ const p = document.getElementById('{self._detail_panel_id}');"
                f" if (p) p.style.display = '{vis}'; }})()")
        except Exception as e:
            LOGGER.debug('detail toggle failed: %s', e)

    def overlay_update_warning_detail(self, lines:list):
        """Queue action: update the detail浮层 text content."""
        key = tuple(lines)
        if key == getattr(self, '_last_detail_lines', None):
            return
        self._last_detail_lines = key
        self._action_queue.put(lambda: self._action_update_warning_detail(lines))

    def _action_update_warning_detail(self, lines:list):
        if not self.is_overlay_working():
            return
        import json as _json
        text = '\n'.join(lines)
        self.page.evaluate(
            f"(() => {{ const p = document.getElementById('{self._detail_panel_id}');"
            f" if (p) p.textContent = {_json.dumps(text, ensure_ascii=False)}; }})()")

    def overlay_update_alert(self, text:str):
        """ Update the persistent top-center alert banner. Empty/None clears it.
        Drawn every frame regardless of turn; deduped by text. """
        with self._overlay_lock:
            if text == self._last_alert_text:
                return
            self._last_alert_text = text
        self._action_queue.put(lambda: self._action_overlay_update_alert(text))

    def overlay_update_botleft(self, text:str):
        """ update bot-left corner text area
        params:
            text(str): Text, can have linebreak '\n'. None to clear text
        """
        with self._overlay_lock:
            if text == self._last_botleft_text:     # skip if same text
                return
            self._last_botleft_text = text
        self._action_queue.put(lambda: self._action_overlay_update_botleft(text))


    def screen_shot(self) -> bytes | None:
        """ Take broswer page screenshot and return buff if success, or None if not"""
        if not self.is_page_normal():
            return None
        res_queue = queue.Queue()
        try:
            self._action_queue.put(lambda: self._action_screen_shot(res_queue))
            res:BytesIO = res_queue.get(True,5)
        except queue.Empty:
            return None
        except Exception as e:
            LOGGER.error("Error taking screenshot: %s", e, exc_info=True)
            return None

        if res is None:
            return None
        else:
            return res

    def _action_mouse_move(self, x:int, y:int, steps:int, finish_event:threading.Event):
        """ move mouse to (x,y) with steps, and set finish_event when done"""
        try:
            self.page.mouse.move(x=x, y=y, steps=steps)
        finally:
            finish_event.set()

    def _action_mouse_click(self, delay:float, finish_event:threading.Event):
        """ mouse click on page at (x,y)"""
        # self.page.mouse.click(x=x, y=y, delay=delay)
        try:
            self.page.mouse.down()
            time.sleep(delay/1000)
            self.page.mouse.up()
        finally:
            finish_event.set()

    def _action_mouse_down(self, finish_event:threading.Event):
        """ mouse down on page"""
        try:
            self.page.mouse.down()
        finally:
            finish_event.set()

    def _action_mouse_up(self, finish_event:threading.Event):
        """ mouse up on page"""
        try:
            self.page.mouse.up()
        finally:
            finish_event.set()

    def _action_mouse_wheel(self, dx:float, dy:float, finish_event:threading.Event):
        try:
            self.page.mouse.wheel(dx, dy)
        finally:
            finish_event.set()

    def _action_autohu(self):
        """ call autohu function in page"""
        self.page.evaluate("() => view.DesktopMgr.Inst.setAutoHule(true)")

    def _action_start_overlay(self):
        """ Display overlay on page. Will ignore if already exist, or page is None"""

        if self.is_overlay_working():   # skip if overlay already working
            return
        self._canvas_id = utils.random_str(8) # random 8-byte alpha-numeric string
        self._detail_btn_id = utils.random_str(8)
        self._detail_panel_id = utils.random_str(8)
        js_code = f"""(() => {{
            // Create a canvas element and add it to the document body
            const canvas = document.createElement('canvas');
            canvas.id = '{self._canvas_id}';
            canvas.width = {self.width}; // Width of the canvas
            canvas.height = {self.height}; // Height of the canvas

            // Set styles to ensure the canvas is on top
            canvas.style.position = 'fixed'; // Use 'fixed' or 'absolute' positioning
            canvas.style.left = '0'; // Position at the top-left corner of the viewport
            canvas.style.top = '0';
            canvas.style.zIndex = '9999999'; // High z-index to ensure it is on top
            canvas.style.pointerEvents = 'none'; // Make the canvas click-through
            document.body.appendChild(canvas);

            // 角落"详情"小按钮（极小 DOM，响应点击；其余画布保持穿透）
            const btn = document.createElement('button');
            btn.id = '{self._detail_btn_id}';
            btn.textContent = 'ⓘ';
            btn.title = '展开/收起预警详情';
            btn.style.cssText = 'position:fixed;left:8px;top:8px;z-index:10000000;'
              + 'width:22px;height:22px;padding:0;margin:0;border:1px solid rgba(255,255,255,.35);'
              + 'border-radius:50%;background:rgba(16,22,26,.7);color:#D7DEE2;'
              + 'font-size:13px;line-height:20px;cursor:pointer;';
            btn.onclick = () => {{ window.__mj_detail_toggle && window.__mj_detail_toggle(); }};
            document.body.appendChild(btn);

            // 详情浮层（默认隐藏）
            const panel = document.createElement('div');
            panel.id = '{self._detail_panel_id}';
            panel.style.cssText = 'position:fixed;left:8px;top:36px;z-index:10000000;'
              + 'max-width:360px;max-height:60vh;overflow:auto;padding:10px 12px;'
              + 'background:rgba(12,18,22,.92);color:#E6EDEF;border:1px solid rgba(255,255,255,.18);'
              + 'border-radius:10px;font:12px/1.5 "Microsoft YaHei",sans-serif;'
              + 'white-space:pre-wrap;display:none;pointer-events:auto;';
            document.body.appendChild(panel);

            // 拖动把手（小圆点）：拖各面板时回报偏移。canvas 本体仍穿透，不影响打牌。
            const savedPos = {__import__('json').dumps(getattr(self.st, 'hud_panel_positions', {}) or {}, ensure_ascii=False)};
            const panels = [['guide', 0.755, 0.06], ['radar', 0.02, 0.02], ['badges', 0.97, 0.35]];
            panels.forEach((p) => {{
              const g = document.createElement('div');
              g.id = '__hud_grip_' + p[0];
              g.textContent = '⠿';
              g.title = '拖动 ' + p[0] + ' 面板';
              const sv = savedPos[p[0]];
              const leftCss = sv ? Math.round({self.width}*p[1] + sv[0]) + 'px' : (p[1]*100) + '%';
              const topCss = sv ? Math.round({self.height}*p[2] + sv[1]) + 'px' : (p[2]*100) + '%';
              g.style.cssText = 'position:fixed;left:' + leftCss + ';top:' + topCss + ';'
                + 'z-index:10000001;width:16px;height:16px;line-height:16px;text-align:center;'
                + 'font-size:12px;color:rgba(200,220,230,.45);background:rgba(12,18,22,.45);'
                + 'border-radius:4px;cursor:grab;pointer-events:auto;';
              let sx=0, sy=0, ox=0, oy=0, dragging=false;
              g.onmousedown = (e) => {{ dragging=true; sx=e.clientX; sy=e.clientY;
                const r=g.getBoundingClientRect(); ox=r.left; oy=r.top;
                g.style.cursor='grabbing'; e.preventDefault(); e.stopPropagation(); }};
              window.addEventListener('mousemove', (e) => {{
                if(!dragging) return;
                const nx = ox + (e.clientX - sx), ny = oy + (e.clientY - sy);
                g.style.left = nx + 'px'; g.style.top = ny + 'px';
              }});
              window.addEventListener('mouseup', (e) => {{
                if(!dragging) return; dragging=false; g.style.cursor='grab';
                const r=g.getBoundingClientRect();
                window.__mj_save_hud_pos && window.__mj_save_hud_pos(p[0], Math.round(r.left), Math.round(r.top));
              }});
              document.body.appendChild(g);
            }});
            }})()"""
        self.page.evaluate(js_code)

    def _action_stop_overlay(self):
        """ Remove overlay from page"""

        if self.is_overlay_working() is False:
            return
        js_code = f"""(() => {{
            const canvas = document.getElementById('{self._canvas_id}');
            if (canvas) {{ canvas.remove(); }}
            const btn = document.getElementById('{self._detail_btn_id}');
            if (btn) {{ btn.remove(); }}
            const panel = document.getElementById('{self._detail_panel_id}');
            if (panel) {{ panel.remove(); }}
            }})()"""
        self.page.evaluate(js_code)
        self._canvas_id = None
        self._detail_btn_id = None
        self._detail_panel_id = None
        self._detail_expanded = False
        with self._overlay_lock:
            self._last_botleft_text = None
            self._last_guide = None
            self._last_analysis = None
            self._last_alert_text = None

    def _overlay_text_params(self):
        font_size = int(self.height/45)  # e.g., 22
        line_space = int(self.height/45/2)
        min_box_width = font_size * 15  # Minimum box width
        initial_box_height = line_space * 2 + (font_size + line_space) * 6  # based on number of lines
        box_top = int(self.height * 0.44)  # Distance from the top
        box_left = int(self.width * 0.14)  # Distance from the left
        return (font_size, line_space, min_box_width, initial_box_height, box_top, box_left)

    def _action_overlay_update_guide(self, line1: str, option_title: str,
                                     options: list[tuple[str, float]], footer=None):
        if not self.is_overlay_working():
            return
        style, theme, opacity, scale = self._hud_conf()
        ox, oy = self._hud_offset()
        px, py = self._panel_offset('guide')
        ox += px; oy += py
        # remember last options count so clear() erases the exact region
        self._last_option_count = len(options)
        js_code = hud_style.js_draw_guide(
            self._canvas_id, self.width, self.height, line1, option_title, options,
            style=style, theme=theme, opacity=opacity, scale=scale,
            offset_x=ox, offset_y=oy, footer_lines=footer)
        self.page.evaluate(js_code)
        # _last_guide is updated in the GUI thread (overlay_update_guidance)
        # under _overlay_lock; do not write it here to avoid a data race.

    def _action_overlay_clear_guide(self):
        """ delete text and the background box"""
        if self.is_overlay_working() is False:
            return
        style, theme, opacity, scale = self._hud_conf()
        js_code = hud_style.js_clear_guide(
            self._canvas_id, self.width, self.height, style=style, scale=scale,
            num_options=getattr(self, '_last_option_count', 4))
        self.page.evaluate(js_code)
        # _last_guide is cleared in the GUI thread (overlay_clear_guidance).

    def _action_overlay_update_alert(self, text:str=None):
        """ Draw/clear a persistent, prominent banner at the top-center of the canvas. """
        if self.is_overlay_working() is False:
            return

        font_size = int(self.height/30)          # large, easy to notice
        js_text = (text or '').replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')
        js_code = f"""(() => {{
            const canvas = document.getElementById('{self._canvas_id}');
            if (!canvas || !canvas.getContext) {{ return; }}
            const ctx = canvas.getContext('2d');
            // banner region: top-center, ~46% width, ~9% height
            const bw = canvas.width * 0.46;
            const bh = canvas.height * 0.09;
            const bx = (canvas.width - bw) / 2;
            const by = canvas.height * 0.02;
            ctx.clearRect(bx, by, bw, bh);
            const text = "{js_text}";
            if (!text) {{ return; }}
            ctx.fillStyle = "rgba(180, 0, 0, 0.75)";
            ctx.fillRect(bx, by, bw, bh);
            ctx.fillStyle = "#FFFF00";
            ctx.textBaseline = "middle";
            ctx.textAlign = "center";
            ctx.font = "bold {font_size}px Arial";
            ctx.fillText(text, bx + bw/2, by + bh/2);
            ctx.textAlign = "left";
        }})()"""
        self.page.evaluate(js_code)

    def _action_overlay_update_botleft(self, text:str=None):
        if self.is_overlay_working() is False:
            return
        style, theme, opacity, scale = self._hud_conf()
        js_code = hud_style.js_draw_botleft(
            self._canvas_id, self.width, self.height, text or '', theme=theme,
            opacity=max(0.15, min(0.5, opacity * 0.45)))
        self.page.evaluate(js_code)
        # _last_botleft_text is updated in the GUI thread (overlay_update_botleft).

    def _action_screen_shot(self, res_queue:queue.Queue, time_ms:int=5000):
        """ take screen shot from browser page
        Params:
            res_queue: queue for saving the image buff data"""
        if self.is_page_normal():
            try:
                ss_bytes:BytesIO = self.page.screenshot(timeout=time_ms)
                res_queue.put(ss_bytes)
            except Exception as e:
                LOGGER.error("Error taking screenshot: %s", e, exc_info=True)
                res_queue.put(None)
        else:
            res_queue.put(None)
            LOGGER.debug("Page not loaded, no screenshot")
