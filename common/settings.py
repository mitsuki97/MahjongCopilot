""" Settings file and options """

import json
import os
from typing import Callable
from .log_helper import LOGGER
from .lan_str import LanStr, LAN_OPTIONS
from . import utils

DEFAULT_SETTING_FILE = 'settings.json'

# HUD appearance options (kept here so settings validation has no dependency on game modules)
HUD_STYLES = ('card', 'side', 'pill')       # A: floating card, B: side bar, C: bottom pill
HUD_THEMES = ('jade', 'azure', 'sakura', 'gold', 'mono')

class Settings:
    """ Settings class to load and save settings to json file"""
    def __init__(self, json_file:str=DEFAULT_SETTING_FILE) -> None:
        # Always use an absolute path for the settings file, consistent with
        # utils.sub_file / Folder semantics (sub_file returns an absolute str).
        self._json_file = str(utils.sub_file('.', json_file))
        self._settings_dict:dict = self.load_json()        
        # read settings or set default values
        # variable names must match keys in json, for saving later

        # UI settings
        self.update_url:str = self._get_value("update_url", "https://update.mjcopilot.com", self.valid_url) # not shown
        self.auto_launch_browser:bool = self._get_value("auto_launch_browser", False, self.valid_bool)
        self.gui_set_dpi:bool = self._get_value("gui_set_dpi", True, self.valid_bool)
        self.browser_width:int = self._get_value("browser_width", 1280, lambda x: 0 < x < 19999)
        self.browser_height:int = self._get_value("browser_height", 720, lambda x: 0 < x < 19999)
        self.ms_url:str = self._get_value("ms_url", "https://game.maj-soul.com/1/",self.valid_url)
        self.enable_chrome_ext:bool = self._get_value("enable_chrome_ext", False, self.valid_bool)
        # 浏览器内核：bundled=Playwright 自带 Chromium（默认）/ msedge / chrome / auto
        self.browser_channel:str = self._get_value("browser_channel", "bundled", self.valid_browser_channel)
        self.mitm_port:int = self._get_value("mitm_port", 10999, self.valid_mitm_port)
        # MITM 总开关：开=用 MahjongCopilot(MITM 抓包)；关=不启 MITM，自动拉起 MahjongVision(纯视觉)
        self.enable_mitm:bool = self._get_value("enable_mitm", True, self.valid_bool)
        self.vision_root:str = self._get_value("vision_root", "")  # MahjongVision 目录；空则用 ../MahjongVision
        self.upstream_proxy:str = self._get_value("upstream_proxy","")  # mitm upstream proxy server e.g. http://ip:port
        self.enable_proxinject:bool = self._get_value("enable_proxinject", False, self.valid_bool)
        self.inject_process_name:str = self._get_value("inject_process_name", "jantama_mahjongsoul")
        self.language:str = self._get_value("language", list(LAN_OPTIONS.keys())[-1], self.valid_language)  # language code
        self.enable_overlay:bool = self._get_value("enable_overlay", True, self.valid_bool) # not shown

        # HUD appearance settings
        self.hud_style:str = self._get_value("hud_style", "card", self.valid_hud_style)
        self.hud_theme:str = self._get_value("hud_theme", "jade", self.valid_hud_theme)
        self.hud_opacity:float = self._get_value("hud_opacity", 0.62, lambda x: isinstance(x,(int,float)) and 0.2 <= x <= 0.95)
        self.hud_scale:float = self._get_value("hud_scale", 1.0, lambda x: isinstance(x,(int,float)) and 0.7 <= x <= 1.6)
        # HUD 位置像素偏移（在默认布局基础上平移，正负均可）
        self.hud_offset_x:int = self._get_value("hud_offset_x", 0, lambda x: isinstance(x,int) and -400 <= x <= 400)
        self.hud_offset_y:int = self._get_value("hud_offset_y", 0, lambda x: isinstance(x,int) and -300 <= x <= 300)
        # 各 HUD 面板的可拖动偏移（相对默认位置），键: guide/radar/badges/alert
        self.hud_panel_positions:dict = self._get_value("hud_panel_positions", {}, lambda x: isinstance(x, dict))
        self.hud_panel_mode:str = self._get_value("hud_panel_mode", "drag", self.valid_hud_panel_mode)
        self.fullscreen_browser:bool = self._get_value("fullscreen_browser", False, self.valid_bool)

        # 辅助学习/防御分析 HUD 数据项开关
        self.hud_show_shanten_ukeire:bool = self._get_value("hud_show_shanten_ukeire", True, self.valid_bool)
        self.hud_show_danger:bool = self._get_value("hud_show_danger", True, self.valid_bool)
        self.hud_show_suit_warning:bool = self._get_value("hud_show_suit_warning", True, self.valid_bool)
        self.hud_show_score:bool = self._get_value("hud_show_score", False, self.valid_bool)
        # 实时胜率/顺位概率估计（本地启发式，非在线服务）
        self.hud_show_winrate:bool = self._get_value("hud_show_winrate", True, self.valid_bool)
        self.hud_data_mode:str = self._get_value("hud_data_mode", "realtime", self.valid_hud_data_mode)
        self.enable_replay:bool = self._get_value("enable_replay", True, self.valid_bool)
        self.enable_warning_engine:bool = self._get_value("enable_warning_engine", True, self.valid_bool)
        # 预警呈现方式: radar(顶部雷达条) / badges(座位徽章) / both / off
        self.warning_display:str = self._get_value("warning_display", "radar", self.valid_warning_display)
        # ⚠️ 全解锁改包：默认关闭；仅本地视觉、可能导致封号
        self.enable_skin_unlock:bool = self._get_value("enable_skin_unlock", False, self.valid_bool)
        self.skin_unlock_fast:bool = self._get_value("skin_unlock_fast", False, self.valid_bool)
        self.skin_unlock_prewarm:bool = self._get_value("skin_unlock_prewarm", True, self.valid_bool)
        self.static_cache_enabled:bool = self._get_value("static_cache_enabled", True, self.valid_bool)
        self.enable_emoji_unlock:bool = self._get_value("enable_emoji_unlock", False, self.valid_bool)
        
        # AI Model settings
        self.model_type:str = self._get_value("model_type", "Local")
        """ model type: local, mjapi"""
        # for local model
        self.model_file:str = self._get_value("model_file", "mortal.pth")
        self.model_file_3p:str = self._get_value("model_file_3p", "mortal_3p.pth")
        # 'auto' keeps the legacy behaviour: use CUDA when available, else CPU.
        self.model_device:str = self._get_value("model_device", "auto", self.valid_model_device)
        # 推理后端：torch(默认) / onnx / auto（auto=有 .onnx 就用 onnx，否则 torch）
        self.model_backend:str = self._get_value("model_backend", "torch", self.valid_model_backend)
        # akagi ot model
        self.akagi_ot_url:str = self._get_value("akagi_ot_url", "")
        self.akagi_ot_apikey:str = self._get_value("akagi_ot_apikey", "")
        # for mjapi
        self.mjapi_url:str = self._get_value("mjapi_url", "http://127.0.0.1:4001", self.valid_url)
        self.mjapi_user:str = self._get_value("mjapi_user", "")
        self.mjapi_secret:str = self._get_value("mjapi_secret", "")
        # 官方试用码（留空则走自动注册）；本地自托管服务无需试用码
        self.mjapi_trial_code:str = self._get_value("mjapi_trial_code", "")
        # 影子模式：仅提示不出牌，对比在线/自托管端点与本地模型分歧
        self.shadow_mjapi_enabled:bool = self._get_value("shadow_mjapi_enabled", False, self.valid_bool)
        self.shadow_mjapi_url:str = self._get_value("shadow_mjapi_url", "http://127.0.0.1:4001", self.valid_url)
        self.mjapi_models:list = self._get_value("mjapi_models",[])
        self.mjapi_model_select:str = self._get_value("mjapi_model_select","baseline")
        
        # Automation settings
        self.enable_automation:bool = self._get_value("enable_automation", False, self.valid_bool)
        self.auto_idle_move:bool = self._get_value("auto_idle_move", False, self.valid_bool)
        self.auto_random_move:bool = self._get_value("auto_random_move", False, self.valid_bool)
        self.auto_reply_emoji_rate:float = self._get_value("auto_reply_emoji_rate", 0.3, lambda x: 0 <= x <= 1)
        self.auto_emoji_intervel:float = self._get_value("auto_emoji_intervel", 5.0, lambda x: 1.0 < x < 30.0)
        self.auto_dahai_drag:bool = self._get_value("auto_dahai_drag", True, self.valid_bool)
        self.ai_randomize_choice:int = self._get_value("ai_randomize_choice", 1, lambda x: 0 <= x <= 5)
        self.delay_random_lower:float = self._get_value("delay_random_lower", 1, lambda x: 0 <= x )
        self.delay_random_upper:float = self._get_value(
            "delay_random_upper",max(2, self.delay_random_lower), lambda x: x >= self.delay_random_lower)
        self.auto_retry_interval:float = self._get_value("auto_retry_interval", 1.5, lambda x: 0.5 < x < 30.0)  # not shown
        
        self.auto_join_game:bool = self._get_value("auto_join_game", False, self.valid_bool)
        self.auto_join_level:int = self._get_value("auto_join_level", 1, self.valid_game_level)
        self.auto_join_mode:int = self._get_value("auto_join_mode", utils.GAME_MODES[0], self.valid_game_mode)

        # Alert mode: from this turn number onward, mark "relatively safe" tiles too.
        # 0 disables. A turn is ~4 discards; default 8 means alert from ~turn 8.
        self.alert_turn:int = self._get_value("alert_turn", 8, lambda x: isinstance(x, int) and 0 <= x <= 30)

        self.save_json()
        LOGGER.info("Settings initialized and saved to %s", self._json_file)
        
    def load_json(self) -> dict:
        """ Load settings from json file into dict"""
        try:
            with open(self._json_file, 'r',encoding='utf-8') as file:
                settings_dict:dict = json.load(file)
        except Exception as e:
            LOGGER.warning("Error loading settings. Will use defaults. Error: %s", e)
            settings_dict = {}
        
        return settings_dict
    
    def save_json(self):
        """ Save settings into json file atomically (temp file + os.replace)"""
        # save all non-private variables (not starting with "_") into dict
        settings_to_save = {key: value for key, value in self.__dict__.items()
                            if not key.startswith('_') and not callable(value)}
        tmp_file = self._json_file + '.tmp'
        try:
            with open(tmp_file, 'w', encoding='utf-8') as file:
                json.dump(settings_to_save, file, indent=4, separators=(', ', ': '))
            os.replace(tmp_file, self._json_file)
        finally:
            # clean up the temporary file if anything went wrong before replace
            if os.path.exists(tmp_file):
                try:
                    os.remove(tmp_file)
                except OSError:
                    pass
    
    def _get_value(self, key:str, default_value:any, validator:Callable[[any],bool]=None) -> any:
        """ Get value from settings dictionary, or return default_value if error"""
        try:
            value = self._settings_dict[key]
            if not validator:
                return value
            if validator(value):
                return value
            else:
                LOGGER.warning("setting %s uses default value '%s' because original value '%s' is invalid"
                    , key, default_value, value)
                return default_value
        except Exception as e:
            LOGGER.warning("setting '%s' use default value '%s' due to error: %s", key, default_value,e)
            return default_value
    
    def lan(self) -> LanStr:
        """ return the LanString instance"""
        return LAN_OPTIONS[self.language]
    
    ### Validate functions: return true if the value is valid
       
    def valid_language(self, lan_code:str):
        """ return True if given language code is valid"""
        return (lan_code in LAN_OPTIONS)
    
    def valid_mitm_port(self, port:int):
        """ return true if port number if valid"""
        if 1000 <= port <= 65535:
            return True
        else:
            return False
    
    def valid_bool(self, value):
        """ return true if value is bool"""
        if isinstance(value,bool):
            return True
        else:
            return False

    def valid_hud_style(self, value:str) -> bool:
        return value in HUD_STYLES

    def valid_hud_theme(self, value:str) -> bool:
        return value in HUD_THEMES

    def valid_hud_data_mode(self, value:str) -> bool:
        return value in ('realtime', 'replay', 'off')

    def valid_warning_display(self, value:str) -> bool:
        return value in ('radar', 'badges', 'both', 'off')

    def valid_hud_panel_mode(self, value:str) -> bool:
        return value in ('drag', 'static')

    def valid_browser_channel(self, value:str) -> bool:
        """ 浏览器内核：bundled(自带Chromium) / msedge(系统Edge) / chrome(系统Chrome) / auto """
        return value in ('bundled', 'msedge', 'chrome', 'auto')

    def valid_model_device(self, value:str) -> bool:
        """ return True if value is a supported model device"""
        return value in ('auto', 'cpu', 'cuda')

    def valid_model_backend(self, value:str) -> bool:
        """ 推理后端：torch / onnx / auto """
        return value in ('torch', 'onnx', 'auto')
        
    def valid_username(self, username:str) -> bool:
        """ return true if username valid"""
        if username:
            if len(username) > 1:
                return True
        else:
            return False
    
    def valid_game_level(self, level:int) -> bool:
        """ return true if game level is valid"""
        if 0 <= level <= 4:
            # 0 Bronze 1 Silver  2 Gold  3 Jade  4 Throne
            return True
        else:
            return False
        
    def valid_game_mode(self, mode:str) -> bool:
        """ return true if game mode is valid"""
        if mode in utils.GAME_MODES:
            return True
        else:
            return False
        
    def valid_url(self, url:str) -> bool:
        """ validate url"""
        valid_prefix = ["https://", "http://"]
        for p in valid_prefix:
            if url.startswith(p):
                return True
        return False