"""Language string constants"""

class LanStr:
    """ String constants for default language (English) """
    LANGUAGE_NAME = 'English'

    # GUI
    APP_TITLE = 'Mahjong Copilot'
    START_BROWSER = "Start Web Client"
    WEB_OVERLAY = "Overlay"
    AUTOPLAY = "Autoplay"
    AUTO_JOIN_GAME = "Auto Join"
    AUTO_JOIN_TIMER = "Auto Join Timer"
    OPEN_LOG_FILE = "Open Log File"
    SETTINGS = "Settings"
    HELP = "Help"
    LOADING = "Loading..."
    EXIT = "Exit"
    EIXT_CONFIRM = "Are you sure you want to exit?"
    AI_OUTPUT = 'AI Guidance'
    GAME_INFO = 'Game Info'    
    ON = "On"
    OFF = "Off"
    
    # help
    DOWNLOAD_UPDATE = "Download Update"
    START_UPDATE = "Update & Restart"
    CHECK_FOR_UPDATE = "Check Update"
    CHECKING_UPDATE = "Checking for new update..."
    UPDATE_AVAILABLE = "New update available"
    NO_UPDATE_FOUND = "No new update found"
    DOWNLOADING = "Downloading..."
    UNZIPPING = "Unzipping..."
    UPDATE_PREPARED = "Update prepared. Click the button to update and restart."

    ### Settings
    SAVE = "Save"
    CANCEL = "Cancel"
    SETTINGS_TIPS = "A restart is needed to apply MITM related settings"
    AUTO_LAUNCH_BROWSER = "Auto Launch Browser"
    MITM_PORT = "MITM Server Port"
    ENABLE_MITM = "Enable MITM (otherwise use MahjongVision)"
    VISION_ROOT = "MahjongVision Folder"
    UPSTREAM_PROXY = "Upstream Proxy"
    CLIENT_SIZE = "Client Size"
    MAJSOUL_URL = "Majsoul URL"
    ENABLE_CHROME_EXT = "Enable Chrome Extensioins"
    LANGUAGE = "Display Language"
    CLIENT_INJECT_PROXY = "Auto Proxy Majsoul Windows Client"
    MODEL_TYPE = "AI Model Type"
    AI_MODEL_FILE = "Local Model File (4P)"
    AI_MODEL_FILE_3P = "Local Model File (3P)"
    AKAGI_OT_URL = "AkagiOT Server URL"
    AKAGI_OT_APIKEY = "AkagiOT API Key"
    MJAPI_URL = "MJAPI Server URL"
    MJAPI_USER = "MJAPI User"
    MJAPI_USAGE = "API Usage"
    MJAPI_SECRET = "MJAPI Secret"
    MJAPI_MODEL_SELECT = "MJAPI Model Select"
    LOGIN_TO_REFRESH = "Log in to refresh"
    MITM_PORT_ERROR_PROMPT = "Invalid MITM Port (must between 1000~65535)"
    INVALID_INPUT_PROMPT = "Invalid number in settings. Please check client size, port and numeric fields."
    # autoplay
    AUTO_PLAY_SETTINGS = "Autoplay Settings"
    AUTO_IDLE_MOVE = "Idle Mouse Move"
    DRAG_DAHAI = "Mouse drag dahai"
    RANDOM_CHOICE = "Randomize AI Choice"
    REPLY_EMOJI_CHANCE = "Reply Emoji Rate"
    RANDOM_DELAY_RANGE = "Base Delay Range (sec)"    
    GAME_LEVELS = ["Bronze", "Silver", "Gold", "Jade", "Throne"]
    GAME_MODES = ["4-P East","4-P South","3-P East","3-P South"]
    MOUSE_RANDOM_MOVE = "Randomize Move"
    # HUD appearance
    HUD_SETTINGS = "HUD Appearance"
    HUD_STYLE = "HUD Style"
    HUD_THEME = "HUD Theme"
    HUD_OPACITY = "HUD Opacity"
    HUD_SCALE = "HUD Size"
    FULLSCREEN_BROWSER = "Fullscreen Browser"
    BROWSER_CHANNEL = "Browser engine"
    BROWSER_CHANNEL_OPTIONS = ["Bundled Chromium", "System Edge", "System Chrome", "Auto"]
    BROWSER_CHANNEL_TIP = "Restart required. Falls back to bundled Chromium if unavailable."
    MODEL_BACKEND = "Inference backend"
    MODEL_BACKEND_OPTIONS = ["torch (default)", "onnxruntime (light)", "auto"]
    MODEL_BACKEND_TIP = "onnx needs a .onnx next to the .pth; falls back to torch automatically"
    HUD_STYLE_OPTIONS = ["Card (top-right)", "Side bar (left)", "Pill (bottom)"]
    HUD_THEME_OPTIONS = ["Jade green", "Azure blue", "Sakura pink", "Gold", "Mono gray"]
    HUD_RESTART_TIP = "HUD style/theme apply after restarting the browser"
    # learning/defense analysis
    LEARN_SETTINGS = "Learning & Defense HUD"
    HUD_SHOW_SHANTEN_UKEIRE = "Show Shanten / Ukeire"
    HUD_SHOW_DANGER = "Show Discard Danger"
    HUD_SHOW_SUIT_WARNING = "Show Suit Warning (Honitsu/Chinitsu)"
    HUD_SHOW_SCORE = "Show Score Estimate (rough)"
    HUD_SHOW_WINRATE = "Show Win / Placement Rates (rough)"
    MJAPI_TRIAL_CODE = "MJAPI trial code (blank=auto register)"
    SHADOW_MJAPI = "Shadow online model (hint only, no play)"
    SHADOW_MJAPI_URL = "Shadow endpoint URL"
    HUD_DATA_MODE = "Analysis Mode"
    HUD_DATA_MODES = ["Realtime", "Replay only", "Off"]
    RESET_HUD_POS = "Reset HUD panel positions"
    ENABLE_REPLAY = "Save Game Logs for Replay"
    ENABLE_WARNING_ENGINE = "Rule-based Warning (Defense)"
    WARNING_DISPLAY = "Warning Display"
    WARNING_DISPLAY_OPTIONS = ["Top radar bar", "Seat badges", "Both", "Off"]
    ENABLE_SKIN_UNLOCK = "[!] Unlock all skins/characters (LOCAL visual only, BAN RISK)"
    SKIN_UNLOCK_WARNING = "WARNING: modifying game network data. LOCAL VISUAL ONLY - others still see your original character. MAY CAUSE ACCOUNT BAN. Use at your own risk."
    SKIN_UNLOCK_FAST = "Fast mode (skip 494 skins / full bag, faster first game)"
    SKIN_UNLOCK_PREWARM = "Prewarm assets before entering game"
    STATIC_CACHE = "Disk cache for game assets (first download, instant after)"
    CLEAR_STATIC_CACHE = "Clear asset cache"
    ENABLE_EMOJI_UNLOCK = "Unlock character emojis (others still see YOUR ORIGINAL emoji - MAY EXPOSE)"
    EMOJI_UNLOCK_WARNING = "WARNING: unlocked emojis are local only. Others see your original character's emoji; sending a new emoji in-game may expose that you use a mod."
    
    # Status
    MAIN_THREAD  = "Main Thread"
    MITM_SERVICE = "MITM Service"
    BROWSER = "Browser"
    PROXY_CLIENT = "Proxy Client"
    GAME_RUNNING = "Game Running"
    GAME_ERROR = "Game Error!"
    SYNCING = "Syncing..."
    CALCULATING = "Calculating..."
    READY_FOR_GAME = "Ready"
    GAME_STARTING = "Game Starting"
    KYOKU = "Kyoku"
    HONBA = "Honba"
    MODEL = "Model"
    MODEL_NOT_LOADED = "Model not loaded"
    MODEL_LOADING = "Loading Model..."
    MAIN_MENU = "Main Menu"
    GAME_ENDING = "Game Ending"
    GAME_NOT_RUNNING = "Not Launched"
    # errors
    LOCAL_MODEL_ERROR = "Local Model Loading Error!"
    MITM_SERVER_ERROR = "MITM Service Error!"
    MITM_CERT_NOT_INSTALLED = "Run as admin or manually install MITM cert."
    MAIN_THREAD_ERROR = "Main Thread Error!"
    MODEL_NOT_SUPPORT_MODE_ERROR = "Model not supporting game mode"
    CONNECTION_ERROR = "Network Connection Error"
    BROWSER_ZOOM_OFF = r"Set Browser Zoom level to 100% !"
    CHECK_ZOOM = "Browser Zoom!"
    # Reaction/Actions
    PASS = "Skip"
    DISCARD = "Discard"
    CHI = "Chi"
    PON = "Pon"
    KAN = "Kan"
    KAKAN = "Kakan"
    DAIMINKAN = "Daiminkan"
    ANKAN = "Ankan"
    RIICHI = "Riichi"
    AGARI = "Agari"
    TSUMO = "Tsumo"
    RON = "Ron"
    RYUKYOKU = "Ryukyoku"
    NUKIDORA = "Nukidora"
    OPTIONS_TITLE = "Options:"    
    
    MJAI_2_STR = {
        '1m': '1 Man', '2m': '2 Man', '3m': '3 Man', '4m': '4 Man', '5m': '5 Man',
        '6m': '6 Man', '7m': '7 Man', '8m': '8 Man', '9m': '9 Man',
        '1p': '1 Pin', '2p': '2 Pin', '3p': '3 Pin', '4p': '4 Pin', '5p': '5 Pin',
        '6p': '6 Pin', '7p': '7 Pin', '8p': '8 Pin', '9p': '9 Pin',
        '1s': '1 Sou', '2s': '2 Sou', '3s': '3 Sou', '4s': '4 Sou', '5s': '5 Sou',
        '6s': '6 Sou', '7s': '7 Sou', '8s': '8 Sou', '9s': '9 Sou',
        'E': 'East', 'S': 'South', 'W': 'West', 'N': 'North',
        'C': 'Chun', 'F': 'Hatsu', 'P': 'Haku',
        '5mr': 'Red 5 Man', '5pr': 'Red 5 Pin', '5sr': 'Red 5 Sou',
        'reach': 'Riichi', 'chi_low': 'Chi Low', 'chi_mid': 'Chi Mid', 'chi_high': 'Chi High', 'pon': 'Pon', 'kan_select':'Kan',
        'hora': 'Agari', 'ryukyoku': 'Ryukyoku', 'none':'Skip', 'nukidora':'Nukidora'
    }
      
    def mjai2str(self, mjai_option:str) -> str:
        """ convert mjai option/tile to string in this language"""    
        if mjai_option not in self.MJAI_2_STR:
            return mjai_option        
        return self.MJAI_2_STR[mjai_option]
    

class LanStrZHS(LanStr):
    """ String constants for Chinese Simplified"""
    LANGUAGE_NAME = '简体中文'
    
    # GUI
    APP_TITLE = '麻将 Copilot'
    START_BROWSER = "启动网页客户端"
    WEB_OVERLAY = "网页 HUD"
    AUTOPLAY = "自动打牌"
    AUTO_JOIN_GAME = "自动加入"
    AUTO_JOIN_TIMER = "自动加入定时停止"
    OPEN_LOG_FILE = "打开日志文件"
    SETTINGS = "设置"
    HELP = "帮助"
    LOADING = "加载中..."
    EXIT = "退出"
    EIXT_CONFIRM = "确定退出程序?"
    AI_OUTPUT = 'AI 提示'
    GAME_INFO = '游戏信息'    
    ON = "开"
    OFF = "关"
    
    # help
    DOWNLOAD_UPDATE = "下载更新"
    START_UPDATE = "开始更新"
    UPDATE_AVAILABLE = "有新的更新可用"    
    CHECK_FOR_UPDATE = "检查更新"
    CHECKING_UPDATE = "正在检查更新..."
    NO_UPDATE_FOUND = "未发现更新"
    UNZIPPING = "解压中..."
    DOWNLOADING = "下载中..."
    UPDATE_PREPARED = "更新已准备好。点击按钮更新并重启。"    
    
    # Settings
    SAVE = "保存"
    CANCEL = "取消"
    SETTINGS_TIPS = "MITM 代理相关设置项重启后生效"
    MITM_PORT = "MITM 服务端口"
    ENABLE_MITM = "启用 MITM（关闭则改用 MahjongVision 视觉识别）"
    VISION_ROOT = "MahjongVision 目录"
    UPSTREAM_PROXY = "上游代理"
    CLIENT_SIZE = "客户端大小"
    MAJSOUL_URL = "雀魂网址"
    ENABLE_CHROME_EXT = "启用浏览器插件"
    LANGUAGE = "显示语言"
    CLIENT_INJECT_PROXY = "自动代理雀魂 Windows 客户端" 
    MODEL_TYPE = "AI 模型类型"
    AI_MODEL_FILE = "本地模型文件(四麻)"
    AI_MODEL_FILE_3P = "本地模型文件(三麻)"
    AKAGI_OT_URL = "AkagiOT 服务器地址"
    AKAGI_OT_APIKEY = "AkagiOT API Key"
    MJAPI_URL = "MJAPI 服务器地址"
    MJAPI_USER = "MJAPI 用户名"
    MJAPI_USAGE = "API 用量"
    MJAPI_SECRET = "MJAPI 密钥"
    MJAPI_MODEL_SELECT = "MJAPI 模型选择"
    LOGIN_TO_REFRESH = "登录后刷新"
    AUTO_LAUNCH_BROWSER = "自动启动浏览器"
    MITM_PORT_ERROR_PROMPT = "错误的 MITM 服务端口(必须是1000~65535)"
    INVALID_INPUT_PROMPT = "设置中有非法数字，请检查客户端大小、端口及数值项。"
    # autoplay
    AUTO_PLAY_SETTINGS = "自动打牌设置"
    AUTO_IDLE_MOVE = "鼠标空闲移动"
    DRAG_DAHAI = "鼠标拖拽出牌"
    RANDOM_CHOICE = "AI 选项随机化(去重)"
    REPLY_EMOJI_CHANCE = "回复表情概率"
    
    RANDOM_DELAY_RANGE = "基础延迟随机范围(秒)"
    GAME_LEVELS = ["铜之间", "银之间", "金之间", "玉之间", "王座之间"]
    GAME_MODES = ["四人东","四人南","三人东","三人南"]
    MOUSE_RANDOM_MOVE = "鼠标移动随机化"
    # HUD 外观
    HUD_SETTINGS = "HUD 外观"
    HUD_STYLE = "HUD 样式"
    HUD_THEME = "HUD 主题"
    HUD_OPACITY = "HUD 不透明度"
    HUD_SCALE = "HUD 大小"
    FULLSCREEN_BROWSER = "浏览器全屏"
    BROWSER_CHANNEL = "浏览器内核"
    BROWSER_CHANNEL_OPTIONS = ["自带 Chromium", "系统 Edge", "系统 Chrome", "自动"]
    BROWSER_CHANNEL_TIP = "切换后需重启；系统浏览器不可用时自动回退自带 Chromium"
    MODEL_BACKEND = "推理后端"
    MODEL_BACKEND_OPTIONS = ["torch（默认）", "onnxruntime（轻量）", "自动"]
    MODEL_BACKEND_TIP = "onnx 需与 .pth 同名的 .onnx 文件；不可用时自动回退 torch"
    HUD_STYLE_OPTIONS = ["悬浮玻璃卡 (右上)", "侧翼玻璃栏 (左侧)", "底部胶囊 (极简)"]
    HUD_THEME_OPTIONS = ["翡翠绿", "天青蓝", "樱花粉", "暗金", "素灰"]
    HUD_RESTART_TIP = "HUD 样式/主题在重启浏览器后生效"
    # 学习/防御分析
    LEARN_SETTINGS = "学习与防御 HUD"
    HUD_SHOW_SHANTEN_UKEIRE = "显示向听/进张"
    HUD_SHOW_DANGER = "显示舍牌危险度"
    HUD_SHOW_SUIT_WARNING = "显示花色预警(清一色/混一色)"
    HUD_SHOW_SCORE = "显示得点估计(粗略)"
    HUD_SHOW_WINRATE = "显示胜率/顺位概率(粗略)"
    MJAPI_TRIAL_CODE = "MJAPI 试用码(留空=自动注册)"
    SHADOW_MJAPI = "影子在线模型(仅提示不出牌)"
    SHADOW_MJAPI_URL = "影子端点 URL"
    HUD_DATA_MODE = "分析模式"
    HUD_DATA_MODES = ["实时", "仅复盘", "关闭"]
    RESET_HUD_POS = "重置 HUD 面板位置"
    ENABLE_REPLAY = "保存牌谱供复盘"
    ENABLE_WARNING_ENGINE = "规则预警(防御)"
    WARNING_DISPLAY = "预警呈现"
    WARNING_DISPLAY_OPTIONS = ["顶部四家雷达", "座位徽章", "两者都要", "关闭"]
    ENABLE_SKIN_UNLOCK = "⚠️ 解锁全角色/皮肤/装扮/称号/好感度（仅本地显示，有封号风险）"
    SKIN_UNLOCK_WARNING = "警告：此功能修改游戏网络数据，仅本地视觉生效，别人看到的仍是原角色；可能导致封号，风险自负。"
    SKIN_UNLOCK_FAST = "快速模式（只给每角色1个皮肤，首次进游戏更快）"
    SKIN_UNLOCK_PREWARM = "进游戏前预热资源"
    STATIC_CACHE = "静态资源磁盘缓存（首次下载，之后秒开）"
    CLEAR_STATIC_CACHE = "清理资源缓存"
    ENABLE_EMOJI_UNLOCK = "解锁角色专属表情（别人看到的仍是原表情，可能暴露作弊）"
    EMOJI_UNLOCK_WARNING = "警告：表情仅本地生效，别人看到的是你原角色的表情；对局中发新表情可能暴露你用了修改工具。"
    
    # Status
    MAIN_THREAD  = "主程序"
    MITM_SERVICE = "MITM 服务"
    BROWSER = "浏览器"
    PROXY_CLIENT = "代理客户端"
    GAME_RUNNING = "对局进行中"
    GAME_ERROR = "对局发生错误!"    
    SYNCING = "同步中…"
    CALCULATING = "计算中…"
    READY_FOR_GAME = "等待游戏"
    GAME_STARTING = "准备开始"
    KYOKU = "局"
    HONBA = "本场"
    MODEL = "模型"
    MODEL_NOT_LOADED = "模型未加载"
    MODEL_LOADING = "正在加载模型..."
    MAIN_MENU = "游戏主菜单"
    GAME_ENDING = "游戏结束"
    GAME_NOT_RUNNING = "未启动"
    #error
    LOCAL_MODEL_ERROR = "本地模型加载错误!"
    MITM_CERT_NOT_INSTALLED = "以管理员运行或手动安装 MITM 证书"
    MITM_SERVER_ERROR = "MITM 服务错误!"
    MAIN_THREAD_ERROR = "主进程发生错误!"
    MODEL_NOT_SUPPORT_MODE_ERROR = "模型不支持游戏模式"
    CONNECTION_ERROR = "网络连接错误"
    BROWSER_ZOOM_OFF = r"请将浏览器缩放设置成 100% 以正常运行!"
    CHECK_ZOOM = "浏览器缩放错误!"
    
    # Reaction/Actions
    PASS = "跳过"
    DISCARD = "切"
    CHI = "吃"
    PON = "碰"
    KAN = "杠"
    KAKAN = "加杠"
    DAIMINKAN = "大明杠"
    ANKAN = "暗杠"
    RIICHI = "立直"
    AGARI = "和牌"
    TSUMO = "自摸"
    RON = "荣和"
    RYUKYOKU = "流局"
    NUKIDORA = "拔北"
    OPTIONS_TITLE = "候选项:"    
    
    MJAI_2_STR ={
        '1m': '一萬', '2m': '二萬', '3m': '三萬', '4m': '四萬', '5m': '伍萬',
        '6m': '六萬', '7m': '七萬', '8m': '八萬', '9m': '九萬',
        '1p': '一筒', '2p': '二筒', '3p': '三筒', '4p': '四筒', '5p': '伍筒',
        '6p': '六筒', '7p': '七筒', '8p': '八筒', '9p': '九筒',
        '1s': '一索', '2s': '二索', '3s': '三索', '4s': '四索', '5s': '伍索',
        '6s': '六索', '7s': '七索', '8s': '八索', '9s': '九索',
        'E': '東', 'S': '南', 'W': '西', 'N': '北',
        'C': '中', 'F': '發', 'P': '白',
        '5mr': '赤伍萬', '5pr': '赤伍筒', '5sr': '赤伍索', 
        'reach': '立直', 'chi_low': '吃-低', 'chi_mid': '吃-中', 'chi_high': '吃-高', 'pon': '碰', 'kan_select':'杠',
        'hora': '和牌', 'ryukyoku': '流局', 'none': '跳过', 'nukidora':'拔北'
    }



LAN_OPTIONS:dict[str, LanStr] = {
    'EN': LanStr(),
    'ZHS': LanStrZHS(), 
}
""" dict of {language code: LanString instance}"""
