""" GUI Settings Window """
import tkinter as tk
from tkinter import ttk, messagebox

from common.utils import Folder
from common.utils import list_children
from common.log_helper import LOGGER
from common.settings import Settings, HUD_STYLES, HUD_THEMES
from common.lan_str import LAN_OPTIONS
from bot import MODEL_TYPE_STRINGS
from .utils import GUI_STYLE, add_hover_text

class SettingsWindow(tk.Toplevel):
    """ Settings dialog window"""
    def __init__(self, parent:tk.Frame, setting:Settings):
        super().__init__(parent)
        self.st = setting

        self.geometry('700x820')
        self.minsize(700,820)
        # self.resizable(False, False)
        # set position: within main window
        parent_x = parent.winfo_x()
        parent_y = parent.winfo_y()
        self.geometry(f'+{parent_x+10}+{parent_y+10}')

        # flags
        self.exit_save:bool = False             # save btn clicked
        self.gui_need_reload:bool = False       #  
        self.model_updated:bool = False         # model settings updated
        self.mitm_proxinject_updated:bool = False          # mitm settings updated
        
        style = ttk.Style(self)
        GUI_STYLE.set_style_normal(style)
        from .theme import style_toplevel
        style_toplevel(self)
        self.create_widgets()
        

    def create_widgets(self):
        """ Create widgets for settings dialog"""
        self.title(self.st.lan().SETTINGS)
        # Wrap all settings in a scrollable canvas so the ~40 flat controls
        # remain reachable on small displays / high GUI scaling. (A ttk.Notebook
        # regrouping was deliberately avoided to preserve every existing
        # setting and the A8 save-validation logic untouched.)
        container = ttk.Frame(self)
        container.pack(expand=True, fill=tk.BOTH)
        canvas = tk.Canvas(container, highlightthickness=0)
        vscroll = ttk.Scrollbar(container, orient=tk.VERTICAL, command=canvas.yview)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vscroll.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.configure(yscrollcommand=vscroll.set)
        self._settings_canvas = canvas
        main_frame = ttk.Frame(canvas, padding="20")
        self._settings_canvas_window = canvas.create_window((0, 0), window=main_frame, anchor=tk.NW)
        main_frame.bind('<Configure>',
                        lambda _e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',
                    lambda e: canvas.itemconfig(self._settings_canvas_window, width=e.width))

        def _on_mousewheel(event):
            # Windows/macOS use event.delta; Linux uses Button-4/Button-5 below.
            if getattr(event, 'delta', 0):
                canvas.yview_scroll(int(-1 * (event.delta / 120)), 'units')

        def _on_scroll_up(_event):
            canvas.yview_scroll(-3, 'units')

        def _on_scroll_down(_event):
            canvas.yview_scroll(3, 'units')

        canvas.bind('<MouseWheel>', _on_mousewheel)
        canvas.bind_all('<MouseWheel>', _on_mousewheel)
        canvas.bind('<Button-4>', _on_scroll_up)
        canvas.bind('<Button-5>', _on_scroll_down)
        main_frame.bind('<MouseWheel>', _on_mousewheel)
        main_frame.bind('<Button-4>', _on_scroll_up)
        main_frame.bind('<Button-5>', _on_scroll_down)
        # Remove the app-wide mousewheel binding when this dialog is destroyed.
        self.bind('<Destroy>',
                  lambda _e: canvas.unbind_all('<MouseWheel>'), add='+')
        
        pad_args = {"padx":(3, 3), "pady":(3, 2)}
        args_label = {"sticky":"e", **pad_args}
        args_entry = {"sticky":"w", **pad_args}
        std_wid = 15
        # auto launch browser
        cur_row = 0
        _label = ttk.Label(main_frame, text=self.st.lan().BROWSER)
        _label.grid(row=cur_row, column=0, **args_label)
        self.auto_launch_var = tk.BooleanVar(value=self.st.auto_launch_browser)
        auto_launch_entry = ttk.Checkbutton(
            main_frame, variable=self.auto_launch_var,
            text=self.st.lan().AUTO_LAUNCH_BROWSER, width=std_wid)
        auto_launch_entry.grid(row=cur_row, column=1, **args_entry)

        # Select client size
        _label = ttk.Label(main_frame, text=self.st.lan().CLIENT_SIZE)
        _label.grid(row=cur_row, column=2, **args_label)
        options = ["960 x 540", "1280 x 720", "1600 x 900", "1920 x 1080", "2560 x 1440", "3840 x 2160"]
        setting_size = f"{self.st.browser_width} x {self.st.browser_height}"
        self.client_size_var = tk.StringVar(value=setting_size)
        select_menu = ttk.Combobox(main_frame, textvariable=self.client_size_var, values=options, state="readonly", width=std_wid)
        select_menu.grid(row=cur_row, column=3, **args_entry)
        
        # majsoul url
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().MAJSOUL_URL)
        _label.grid(row=cur_row, column=0, **args_label)
        self.ms_url_var = tk.StringVar(value=self.st.ms_url)
        string_entry = ttk.Entry(main_frame, textvariable=self.ms_url_var, width=std_wid*3)
        string_entry.grid(row=cur_row, column=1,columnspan=2,  **args_entry)
        # extensions
        self.enable_extension_var = tk.BooleanVar(value=self.st.enable_chrome_ext)
        auto_launch_entry = ttk.Checkbutton(
            main_frame, variable=self.enable_extension_var,
            text=self.st.lan().ENABLE_CHROME_EXT, width=std_wid+1)
        auto_launch_entry.grid(row=cur_row, column=3, **args_entry)
        
        # 浏览器内核选择（自带 Chromium / 系统 Edge / 系统 Chrome / 自动）
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().BROWSER_CHANNEL)
        _label.grid(row=cur_row, column=0, **args_label)
        bc_opts = self.st.lan().BROWSER_CHANNEL_OPTIONS
        bc_keys = ('bundled', 'msedge', 'chrome', 'auto')
        bc_idx = bc_keys.index(self.st.browser_channel) if self.st.browser_channel in bc_keys else 0
        self.browser_channel_var = tk.StringVar(value=bc_opts[bc_idx])
        ttk.Combobox(main_frame, textvariable=self.browser_channel_var, values=bc_opts,
                     state="readonly", width=std_wid).grid(row=cur_row, column=1, **args_entry)
        ttk.Label(main_frame, text=self.st.lan().BROWSER_CHANNEL_TIP,
                  foreground="#888888", width=std_wid*2).grid(
            row=cur_row, column=2, columnspan=2, **args_entry)
        
        cur_row += 1
        # MITM 总开关（开=Copilot MITM；关=拉起 MahjongVision）
        self.enable_mitm_var = tk.BooleanVar(value=self.st.enable_mitm)
        ttk.Checkbutton(main_frame, variable=self.enable_mitm_var,
                        text=self.st.lan().ENABLE_MITM,
                        width=std_wid*4).grid(row=cur_row, column=0, columnspan=3, **args_entry)
        # mitm port
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().MITM_PORT)
        _label.grid(row=cur_row, column=0, **args_label)
        # add_hover_text(_label, "Need restart")
        self.mitm_port_var = tk.StringVar(value=self.st.mitm_port)
        number_entry = ttk.Entry(main_frame, textvariable=self.mitm_port_var, width=std_wid)
        number_entry.grid(row=cur_row, column=1, **args_entry)
        # upstream proxy
        from . import theme as THEME
        _frame = tk.Frame(main_frame, bg=THEME.BG_DEEP)
        _frame.grid(row=cur_row, column=2, columnspan=2)
        _label = ttk.Label(_frame, text=self.st.lan().UPSTREAM_PROXY)
        _label.pack(side=tk.LEFT, **pad_args)
        self.upstream_proxy_var = tk.StringVar(value=self.st.upstream_proxy)
        _entry = ttk.Entry(_frame, textvariable=self.upstream_proxy_var, width=std_wid*2)
        _entry.pack(side=tk.LEFT, **pad_args)

        # MahjongVision 目录（MITM 关闭时拉起用）
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().VISION_ROOT)
        _label.grid(row=cur_row, column=0, **args_label)
        self.vision_root_var = tk.StringVar(value=self.st.vision_root)
        ttk.Entry(main_frame, textvariable=self.vision_root_var,
                  width=std_wid*3).grid(row=cur_row, column=1, columnspan=3, **args_entry)

        # Select language
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().LANGUAGE)
        _label.grid(row=cur_row, column=0, **args_label)
        options = [v.LANGUAGE_NAME for v in LAN_OPTIONS.values()]
        self.language_var = tk.StringVar(value=LAN_OPTIONS[self.st.language].LANGUAGE_NAME)
        select_menu = ttk.Combobox(main_frame, textvariable=self.language_var, values=options, state="readonly", width=std_wid)
        select_menu.grid(row=cur_row, column=1, **args_entry)
        
        # proxy inject
        self.proxy_inject_var = tk.BooleanVar(value=self.st.enable_proxinject)
        check_proxy_inject = ttk.Checkbutton(
            main_frame, variable=self.proxy_inject_var, text=self.st.lan().CLIENT_INJECT_PROXY, width=std_wid*2)
        check_proxy_inject.grid(row=cur_row, column=2, columnspan=2, **args_entry)  

        # sep
        cur_row += 1
        sep = ttk.Separator(main_frame, orient=tk.HORIZONTAL)
        sep.grid(row=cur_row, column=0, columnspan=4, sticky="ew", pady=5)
        # Select Model Type        
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().MODEL_TYPE)
        _label.grid(row=cur_row, column=0, **args_label)
        self.model_type_var = tk.StringVar(value=self.st.model_type)
        select_menu = ttk.Combobox(main_frame, textvariable=self.model_type_var, values=MODEL_TYPE_STRINGS, state="readonly", width=std_wid)
        select_menu.grid(row=cur_row, column=1, **args_entry)

        # Inference device (auto / cpu / cuda)
        _label = ttk.Label(main_frame, text='Device')
        _label.grid(row=cur_row, column=2, **args_label)
        self.model_device_var = tk.StringVar(value=self.st.model_device)
        select_device = ttk.Combobox(
            main_frame, textvariable=self.model_device_var,
            values=['auto', 'cpu', 'cuda'], state='readonly', width=std_wid)
        select_device.grid(row=cur_row, column=3, **args_entry)

        # 推理后端（torch / onnx / auto）
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().MODEL_BACKEND)
        _label.grid(row=cur_row, column=0, **args_label)
        _mb_keys = ('torch', 'onnx', 'auto')
        _mb_opts = self.st.lan().MODEL_BACKEND_OPTIONS
        _mb_idx = _mb_keys.index(self.st.model_backend) if self.st.model_backend in _mb_keys else 0
        self.model_backend_var = tk.StringVar(value=_mb_opts[_mb_idx])
        ttk.Combobox(main_frame, textvariable=self.model_backend_var, values=_mb_opts,
                     state='readonly', width=std_wid).grid(row=cur_row, column=1, **args_entry)
        ttk.Label(main_frame, text=self.st.lan().MODEL_BACKEND_TIP,
                  foreground='#888888', width=std_wid*2).grid(
            row=cur_row, column=2, columnspan=2, **args_entry)

        # Select Model File
        model_files = [""] + list_children(Folder.MODEL)
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().AI_MODEL_FILE)
        _label.grid(row=cur_row, column=0, **args_label)        
        self.model_file_var = tk.StringVar(value=self.st.model_file)
        select_menu = ttk.Combobox(main_frame, textvariable=self.model_file_var, values=model_files, state="readonly", width=std_wid*3)
        select_menu.grid(row=cur_row, column=1, columnspan=3,  **args_entry)
        # model file 3p
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().AI_MODEL_FILE_3P)
        _label.grid(row=cur_row, column=0, **args_label)
        self.model_file_3p_var = tk.StringVar(value=self.st.model_file_3p)
        select_menu2 = ttk.Combobox(main_frame, textvariable=self.model_file_3p_var, values=model_files, state="readonly", width=std_wid*3)
        select_menu2.grid(row=cur_row, column=1, columnspan=3,  **args_entry)        
        # Akagi OT
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().AKAGI_OT_URL)
        _label.grid(row=cur_row, column=0, **args_label)
        self.akagiot_url_var = tk.StringVar(value=self.st.akagi_ot_url)
        string_entry = ttk.Entry(main_frame, textvariable=self.akagiot_url_var, width=std_wid*4)
        string_entry.grid(row=cur_row, column=1,columnspan=3,  **args_entry)
        # Akagi OT API Key
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().AKAGI_OT_APIKEY)
        _label.grid(row=cur_row, column=0, **args_label)
        self.akagiot_apikey_var = tk.StringVar(value=self.st.akagi_ot_apikey)
        string_entry = ttk.Entry(main_frame, textvariable=self.akagiot_apikey_var, width=std_wid*4, show='*')
        string_entry.grid(row=cur_row, column=1,columnspan=2,  **args_entry)
        self._add_password_toggle(main_frame, string_entry).grid(row=cur_row, column=3, **args_entry)
        
        
        # MJAPI url
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().MJAPI_URL)
        _label.grid(row=cur_row, column=0, **args_label)
        self.mjapi_url_var = tk.StringVar(value=self.st.mjapi_url)
        string_entry = ttk.Entry(main_frame, textvariable=self.mjapi_url_var, width=std_wid*4)
        string_entry.grid(row=cur_row, column=1,columnspan=3,  **args_entry)
        
        # MJAPI user
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().MJAPI_USER)
        _label.grid(row=cur_row, column=0, **args_label)
        self.mjapi_user_var = tk.StringVar(value=self.st.mjapi_user)
        string_entry = ttk.Entry(main_frame, textvariable=self.mjapi_user_var, width=std_wid)
        string_entry.grid(row=cur_row, column=1, **args_entry)   
        
        # MJAPI secret
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().MJAPI_SECRET)
        _label.grid(row=cur_row, column=0, **args_label)
        self.mjapi_secret_var = tk.StringVar(value=self.st.mjapi_secret)
        string_entry = ttk.Entry(main_frame, textvariable=self.mjapi_secret_var,width=std_wid*4, show='*')
        string_entry.grid(row=cur_row, column=1,columnspan=2,  **args_entry)
        self._add_password_toggle(main_frame, string_entry).grid(row=cur_row, column=3, **args_entry)
        
        # MJAPI model
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().MJAPI_MODEL_SELECT)
        _label.grid(row=cur_row, column=0, **args_label)
        self.mjapi_model_select_var = tk.StringVar(value=self.st.mjapi_model_select)
        options = self.st.mjapi_models
        sel_model = ttk.Combobox(main_frame, textvariable=self.mjapi_model_select_var, values=options, state="readonly", width=std_wid)
        sel_model.grid(row=cur_row, column=1, **args_entry)
        
        _label = ttk.Label(main_frame, text=self.st.lan().LOGIN_TO_REFRESH)
        _label.grid(row=cur_row, column=2, **args_entry)

        # MJAPI 试用码（官方公共端点用；本地自托管留空即可）
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().MJAPI_TRIAL_CODE)
        _label.grid(row=cur_row, column=0, **args_label)
        self.mjapi_trial_code_var = tk.StringVar(
            value=getattr(self.st, 'mjapi_trial_code', ''))
        ttk.Entry(main_frame, textvariable=self.mjapi_trial_code_var,
                  width=std_wid*3).grid(row=cur_row, column=1, columnspan=3, **args_entry)

        # 影子在线模型（仅提示不出牌）
        cur_row += 1
        self.shadow_mjapi_var = tk.BooleanVar(
            value=getattr(self.st, 'shadow_mjapi_enabled', False))
        ttk.Checkbutton(main_frame, variable=self.shadow_mjapi_var,
                        text=self.st.lan().SHADOW_MJAPI,
                        width=std_wid*2).grid(row=cur_row, column=0, columnspan=2, **args_entry)
        self.shadow_mjapi_url_var = tk.StringVar(
            value=getattr(self.st, 'shadow_mjapi_url', 'http://127.0.0.1:4001'))
        ttk.Entry(main_frame, textvariable=self.shadow_mjapi_url_var,
                  width=std_wid*2).grid(row=cur_row, column=2, columnspan=2, **args_entry)

        # sep
        cur_row += 1
        sep = ttk.Separator(main_frame, orient=tk.HORIZONTAL)
        sep.grid(row=cur_row, column=0, columnspan=4, sticky="ew", pady=5)
        ### Auto play settings
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().AUTO_PLAY_SETTINGS)
        _label.grid(row=cur_row, column=0, **args_label) 
        # random move        
        self.random_move_var = tk.BooleanVar(value=self.st.auto_random_move)
        ran_moves_entry = ttk.Checkbutton(
            main_frame, variable=self.random_move_var, text=self.st.lan().MOUSE_RANDOM_MOVE, width=std_wid)
        ran_moves_entry.grid(row=cur_row, column=1, **args_entry)        
        # idle move
        self.auto_idle_move_var = tk.BooleanVar(value=self.st.auto_idle_move)
        idle_move_entry = ttk.Checkbutton(main_frame, variable=self.auto_idle_move_var, text=self.st.lan().AUTO_IDLE_MOVE, width=std_wid)
        idle_move_entry.grid(row=cur_row, column=2, **args_entry)
        # drag dahai
        self.auto_drag_dahai_var = tk.BooleanVar(value=self.st.auto_dahai_drag)
        _entry = ttk.Checkbutton(main_frame, variable=self.auto_drag_dahai_var, text=self.st.lan().DRAG_DAHAI, width=std_wid)
        _entry.grid(row=cur_row, column=3, **args_entry)
        
        # randomize choice 
        cur_row += 1       
        _label = ttk.Label(main_frame, text=self.st.lan().RANDOM_CHOICE)
        _label.grid(row=cur_row, column=0, **args_label)
        self.randomized_choice_var = tk.StringVar(value=self.st.ai_randomize_choice)
        options = ['0 (Off)',1,2,3,4,5]
        random_choice_entry = ttk.Combobox(
            main_frame, textvariable=self.randomized_choice_var, values=options, state="readonly", width=std_wid)
        random_choice_entry.grid(row=cur_row, column=1, **args_entry)
        # reply emoji chance
        _label = ttk.Label(main_frame, text=self.st.lan().REPLY_EMOJI_CHANCE)
        _label.grid(row=cur_row, column=2, **args_label)
        options = [f"{i*10}%" for i in range(11)]
        options[0] = '0% (off)'
        self.reply_emoji_var = tk.StringVar(value=f"{int(self.st.auto_reply_emoji_rate*100)}%")
        _combo = ttk.Combobox(
            main_frame, textvariable=self.reply_emoji_var, values=options, state="readonly", width=std_wid)
        _combo.grid(row=cur_row, column=3, **args_entry)        
        
        # random delay lower/upper
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().RANDOM_DELAY_RANGE)
        _label.grid(row=cur_row, column=0, **args_label)
        self.delay_random_lower_var = tk.DoubleVar(value=self.st.delay_random_lower)
        from . import theme as THEME
        delay_lower_entry = tk.Entry(main_frame, textvariable= self.delay_random_lower_var,width=std_wid,
                                     bg=THEME.BG_ELEVATED, fg=THEME.TEXT_PRIMARY,
                                     insertbackground=THEME.TEXT_PRIMARY,
                                     highlightbackground=THEME.BORDER, relief='flat')
        delay_lower_entry.grid(row=cur_row, column=1, **args_entry)
        self.delay_random_upper_var = tk.DoubleVar(value=self.st.delay_random_upper)
        delay_upper_entry = tk.Entry(main_frame, textvariable= self.delay_random_upper_var,width=std_wid,
                                     bg=THEME.BG_ELEVATED, fg=THEME.TEXT_PRIMARY,
                                     insertbackground=THEME.TEXT_PRIMARY,
                                     highlightbackground=THEME.BORDER, relief='flat')
        delay_upper_entry.grid(row=cur_row, column=2, **args_entry)
        
        # tips :Settings
        cur_row += 1
        label_settings = ttk.Label(main_frame, text=self.st.lan().SETTINGS_TIPS, width=std_wid*4)
        label_settings.grid(row=cur_row, column=0, columnspan=4, **args_entry)
        
        # === HUD appearance settings ===
        cur_row += 1
        sep = ttk.Separator(main_frame, orient=tk.HORIZONTAL)
        sep.grid(row=cur_row, column=0, columnspan=4, sticky="ew", pady=5)
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().HUD_SETTINGS, font=("", 10, "bold"))
        _label.grid(row=cur_row, column=0, **args_label)

        # HUD style
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().HUD_STYLE)
        _label.grid(row=cur_row, column=0, **args_label)
        style_opts = self.st.lan().HUD_STYLE_OPTIONS
        style_idx = HUD_STYLES.index(self.st.hud_style) if self.st.hud_style in HUD_STYLES else 0
        self.hud_style_var = tk.StringVar(value=style_opts[style_idx])
        _combo = ttk.Combobox(main_frame, textvariable=self.hud_style_var, values=style_opts,
                              state="readonly", width=std_wid*2)
        _combo.grid(row=cur_row, column=1, columnspan=2, **args_entry)

        # HUD theme
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().HUD_THEME)
        _label.grid(row=cur_row, column=0, **args_label)
        theme_opts = self.st.lan().HUD_THEME_OPTIONS
        theme_idx = HUD_THEMES.index(self.st.hud_theme) if self.st.hud_theme in HUD_THEMES else 0
        self.hud_theme_var = tk.StringVar(value=theme_opts[theme_idx])
        _combo = ttk.Combobox(main_frame, textvariable=self.hud_theme_var, values=theme_opts,
                              state="readonly", width=std_wid*2)
        _combo.grid(row=cur_row, column=1, columnspan=2, **args_entry)

        # HUD opacity + size
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().HUD_OPACITY)
        _label.grid(row=cur_row, column=0, **args_label)
        self.hud_opacity_var = tk.StringVar(value=f"{int(self.st.hud_opacity*100)}%")
        _combo = ttk.Combobox(main_frame, textvariable=self.hud_opacity_var,
                              values=[f"{i}%" for i in range(30, 96, 5)],
                              state="readonly", width=std_wid)
        _combo.grid(row=cur_row, column=1, **args_entry)
        _label = ttk.Label(main_frame, text=self.st.lan().HUD_SCALE)
        _label.grid(row=cur_row, column=2, **args_label)
        self.hud_scale_var = tk.StringVar(value=f"{int(self.st.hud_scale*100)}%")
        _combo = ttk.Combobox(main_frame, textvariable=self.hud_scale_var,
                              values=[f"{i}%" for i in range(70, 161, 10)],
                              state="readonly", width=std_wid)
        _combo.grid(row=cur_row, column=3, **args_entry)

        # Fullscreen toggle
        cur_row += 1
        self.fullscreen_var = tk.BooleanVar(value=self.st.fullscreen_browser)
        _entry = ttk.Checkbutton(main_frame, variable=self.fullscreen_var,
                                 text=self.st.lan().FULLSCREEN_BROWSER, width=std_wid*3)
        _entry.grid(row=cur_row, column=1, columnspan=3, **args_entry)

        # === 学习与防御 HUD 数据项 ===
        cur_row += 1
        sep = ttk.Separator(main_frame, orient=tk.HORIZONTAL)
        sep.grid(row=cur_row, column=0, columnspan=4, sticky="ew", pady=5)
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().LEARN_SETTINGS, font=("", 10, "bold"))
        _label.grid(row=cur_row, column=0, **args_label)

        cur_row += 1
        self.hud_show_shanten_var = tk.BooleanVar(value=self.st.hud_show_shanten_ukeire)
        ttk.Checkbutton(main_frame, variable=self.hud_show_shanten_var,
                        text=self.st.lan().HUD_SHOW_SHANTEN_UKEIRE,
                        width=std_wid*2).grid(row=cur_row, column=0, columnspan=2, **args_entry)
        self.hud_show_danger_var = tk.BooleanVar(value=self.st.hud_show_danger)
        ttk.Checkbutton(main_frame, variable=self.hud_show_danger_var,
                        text=self.st.lan().HUD_SHOW_DANGER,
                        width=std_wid*2).grid(row=cur_row, column=2, columnspan=2, **args_entry)

        cur_row += 1
        self.hud_show_suit_var = tk.BooleanVar(value=self.st.hud_show_suit_warning)
        ttk.Checkbutton(main_frame, variable=self.hud_show_suit_var,
                        text=self.st.lan().HUD_SHOW_SUIT_WARNING,
                        width=std_wid*2).grid(row=cur_row, column=0, columnspan=2, **args_entry)
        self.hud_show_score_var = tk.BooleanVar(value=self.st.hud_show_score)
        ttk.Checkbutton(main_frame, variable=self.hud_show_score_var,
                        text=self.st.lan().HUD_SHOW_SCORE,
                        width=std_wid*2).grid(row=cur_row, column=2, columnspan=2, **args_entry)

        cur_row += 1
        self.hud_show_winrate_var = tk.BooleanVar(
            value=getattr(self.st, 'hud_show_winrate', True))
        ttk.Checkbutton(main_frame, variable=self.hud_show_winrate_var,
                        text=self.st.lan().HUD_SHOW_WINRATE,
                        width=std_wid*2).grid(row=cur_row, column=0, columnspan=2, **args_entry)

        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().HUD_DATA_MODE)
        _label.grid(row=cur_row, column=0, **args_label)
        modes = self.st.lan().HUD_DATA_MODES
        mode_idx = ('realtime','replay','off').index(self.st.hud_data_mode) if self.st.hud_data_mode in ('realtime','replay','off') else 0
        self.hud_data_mode_var = tk.StringVar(value=modes[mode_idx])
        ttk.Combobox(main_frame, textvariable=self.hud_data_mode_var, values=modes,
                     state="readonly", width=std_wid).grid(row=cur_row, column=1, **args_entry)
        self.enable_replay_var = tk.BooleanVar(value=self.st.enable_replay)
        ttk.Checkbutton(main_frame, variable=self.enable_replay_var,
                        text=self.st.lan().ENABLE_REPLAY,
                        width=std_wid*2).grid(row=cur_row, column=2, columnspan=2, **args_entry)

        cur_row += 1
        self.enable_warning_var = tk.BooleanVar(value=self.st.enable_warning_engine)
        ttk.Checkbutton(main_frame, variable=self.enable_warning_var,
                        text=self.st.lan().ENABLE_WARNING_ENGINE,
                        width=std_wid*2).grid(row=cur_row, column=0, columnspan=2, **args_entry)
        _label = ttk.Label(main_frame, text=self.st.lan().WARNING_DISPLAY)
        _label.grid(row=cur_row, column=2, **args_label)
        wd_opts = self.st.lan().WARNING_DISPLAY_OPTIONS
        wd_idx = ('radar','badges','both','off').index(self.st.warning_display) if self.st.warning_display in ('radar','badges','both','off') else 0
        self.warning_display_var = tk.StringVar(value=wd_opts[wd_idx])
        ttk.Combobox(main_frame, textvariable=self.warning_display_var, values=wd_opts,
                     state="readonly", width=std_wid).grid(row=cur_row, column=3, **args_entry)

        # ⚠️ 全解锁警告区
        cur_row += 1
        from . import theme as THEME
        self.enable_skin_unlock_var = tk.BooleanVar(value=self.st.enable_skin_unlock)
        ttk.Checkbutton(main_frame, variable=self.enable_skin_unlock_var,
                        text=self.st.lan().ENABLE_SKIN_UNLOCK,
                        width=std_wid*4).grid(row=cur_row, column=0, columnspan=4, **args_entry)
        cur_row += 1
        ttk.Label(main_frame, text=self.st.lan().SKIN_UNLOCK_WARNING,
                  foreground=THEME.DANGER, wraplength=560,
                  justify=tk.LEFT).grid(row=cur_row, column=0, columnspan=4, **args_entry)
        cur_row += 1
        self.skin_unlock_fast_var = tk.BooleanVar(value=self.st.skin_unlock_fast)
        ttk.Checkbutton(main_frame, variable=self.skin_unlock_fast_var,
                        text=self.st.lan().SKIN_UNLOCK_FAST,
                        width=std_wid*4).grid(row=cur_row, column=0, columnspan=2, **args_entry)
        self.skin_unlock_prewarm_var = tk.BooleanVar(value=self.st.skin_unlock_prewarm)
        ttk.Checkbutton(main_frame, variable=self.skin_unlock_prewarm_var,
                        text=self.st.lan().SKIN_UNLOCK_PREWARM,
                        width=std_wid*2).grid(row=cur_row, column=2, columnspan=2, **args_entry)
        cur_row += 1
        self.static_cache_var = tk.BooleanVar(value=self.st.static_cache_enabled)
        ttk.Checkbutton(main_frame, variable=self.static_cache_var,
                        text=self.st.lan().STATIC_CACHE,
                        width=std_wid*3).grid(row=cur_row, column=0, columnspan=2, **args_entry)
        ttk.Button(main_frame, text=self.st.lan().CLEAR_STATIC_CACHE,
                   command=self._on_clear_static_cache).grid(row=cur_row, column=2, columnspan=2, **args_entry)
        cur_row += 1
        self.enable_emoji_unlock_var = tk.BooleanVar(value=self.st.enable_emoji_unlock)
        ttk.Checkbutton(main_frame, variable=self.enable_emoji_unlock_var,
                        text=self.st.lan().ENABLE_EMOJI_UNLOCK,
                        width=std_wid*4).grid(row=cur_row, column=0, columnspan=4, **args_entry)
        cur_row += 1
        ttk.Label(main_frame, text=self.st.lan().EMOJI_UNLOCK_WARNING,
                  foreground=THEME.DANGER, wraplength=560,
                  justify=tk.LEFT).grid(row=cur_row, column=0, columnspan=4, **args_entry)
        cur_row += 1
        ttk.Button(main_frame, text=self.st.lan().RESET_HUD_POS,
                   command=self._on_reset_hud_pos).grid(row=cur_row, column=0, columnspan=4, **args_entry)

        # HUD restart tip
        cur_row += 1
        _label = ttk.Label(main_frame, text=self.st.lan().HUD_RESTART_TIP,
                           foreground="#888888", width=std_wid*4)
        _label.grid(row=cur_row, column=0, columnspan=4, **args_entry)

        # Buttons frame
        button_frame = ttk.Frame(self)
        button_frame.pack(side=tk.BOTTOM, fill=tk.X)
        cancel_button = ttk.Button(button_frame, text=self.st.lan().CANCEL, command=self._on_cancel)
        cancel_button.pack(side=tk.LEFT, padx=20, pady=20)
        save_button = ttk.Button(button_frame, text=self.st.lan().SAVE, command=self._on_save)
        save_button.pack(side=tk.RIGHT, padx=20, pady=20)
        
        
    def _add_password_toggle(self, parent, entry):
        """Return a small 👁 button that toggles an Entry's show option."""
        state = {'shown': False}

        def _toggle():
            state['shown'] = not state['shown']
            entry.configure(show='' if state['shown'] else '*')
            btn.configure(text='🙈' if state['shown'] else '👁')

        btn = ttk.Button(parent, text='👁', width=2, command=_toggle)
        add_hover_text(btn, 'Show / hide secret')
        return btn

    def _on_save(self):
        # Get values from entry fields, validate, and save them
        # === Process and validate new values ===
        # guard all numeric conversions: malformed input must not crash the save button
        try:
            size_list = self.client_size_var.get().split(' x ')
            width_new = int(size_list[0])
            height_new = int(size_list[1])
            mitm_port_new = int(self.mitm_port_var.get())
            randomized_choice_new:int = int(self.randomized_choice_var.get().split(' ')[0])
            reply_emoji_new:float = int(self.reply_emoji_var.get().split('%')[0])/100
        except (ValueError, IndexError, TypeError):
            messagebox.showerror("⚠", self.st.lan().INVALID_INPUT_PROMPT, parent=self)
            return
        if width_new <= 0 or height_new <= 0:
            messagebox.showerror("⚠", self.st.lan().INVALID_INPUT_PROMPT, parent=self)
            return
        # url
        ms_url_new = self.ms_url_var.get()
        
        # mitm & proxy inject
        if not self.st.valid_mitm_port(mitm_port_new):
            messagebox.showerror("⚠", self.st.lan().MITM_PORT_ERROR_PROMPT, parent=self)
            return
        upstream_proxy_new = self.upstream_proxy_var.get()
        proxy_inject_new = self.proxy_inject_var.get()
        if (upstream_proxy_new != self.st.upstream_proxy
                or mitm_port_new != self.st.mitm_port
                or proxy_inject_new != self.st.enable_proxinject
                or self.enable_mitm_var.get() != self.st.enable_mitm):
            self.mitm_proxinject_updated = True
        
        # language
        language_name = self.language_var.get()
        language_new = None
        for code, lan in LAN_OPTIONS.items():
            if language_name == lan.LANGUAGE_NAME:
                language_new = code
                break
        if self.st.language != language_new:
            self.gui_need_reload = True
        else:
            self.gui_need_reload = False
        
        # models
        model_type_new = self.model_type_var.get()
        model_device_new = self.model_device_var.get()
        if model_device_new not in ('auto', 'cpu', 'cuda'):
            model_device_new = 'auto'
        _mb_keys2 = ('torch', 'onnx', 'auto')
        _mb_opts2 = self.st.lan().MODEL_BACKEND_OPTIONS
        _mb_sel2 = self.model_backend_var.get()
        model_backend_new = (_mb_keys2[_mb_opts2.index(_mb_sel2)]
                             if _mb_sel2 in _mb_opts2 else 'torch')
        model_file_new = self.model_file_var.get()
        mode_file_3p_new = self.model_file_3p_var.get()
        akagi_url_new = self.akagiot_url_var.get()
        akagi_apikey_new = self.akagiot_apikey_var.get()
        mjapi_url_new = self.mjapi_url_var.get()
        mjapi_user_new = self.mjapi_user_var.get()
        mjapi_secret_new = self.mjapi_secret_var.get()
        mjapi_model_select_new = self.mjapi_model_select_var.get()        
        if (
            self.st.model_type != model_type_new or
            self.st.model_device != model_device_new or
            self.st.model_file != model_file_new or
            self.st.model_file_3p != mode_file_3p_new or
            self.st.akagi_ot_url != akagi_url_new or
            self.st.akagi_ot_apikey != akagi_apikey_new or
            self.st.mjapi_url != mjapi_url_new or
            self.st.mjapi_user != mjapi_user_new or
            self.st.mjapi_secret != mjapi_secret_new or 
            self.st.mjapi_model_select != mjapi_model_select_new
        ):
            self.model_updated = True
        
        # auto play settings
        try:
            delay_lower_new = self.delay_random_lower_var.get()
            delay_upper_new = self.delay_random_upper_var.get()
        except Exception as _e:
            messagebox.showerror("⚠", self.st.lan().RANDOM_DELAY_RANGE)
            return
        delay_lower_new = max(0,delay_lower_new)
        delay_upper_new = max(delay_lower_new, delay_upper_new)
        
        # === save new values to setting ===        
        self.st.auto_launch_browser = self.auto_launch_var.get()
        self.st.browser_width = width_new
        self.st.browser_height = height_new
        self.st.ms_url = ms_url_new
        self.st.enable_chrome_ext = self.enable_extension_var.get()
        _bc_keys = ('bundled', 'msedge', 'chrome', 'auto')
        _bc_opts = self.st.lan().BROWSER_CHANNEL_OPTIONS
        _bc_sel = self.browser_channel_var.get()
        self.st.browser_channel = (_bc_keys[_bc_opts.index(_bc_sel)]
                                   if _bc_sel in _bc_opts else 'bundled')
        self.st.mitm_port = mitm_port_new
        self.st.enable_mitm = self.enable_mitm_var.get()
        self.st.vision_root = self.vision_root_var.get().strip()
        self.st.upstream_proxy = upstream_proxy_new
        self.st.language = language_new
        self.st.enable_proxinject = proxy_inject_new
        
        self.st.model_type = model_type_new
        self.st.model_device = model_device_new
        self.st.model_backend = model_backend_new
        self.st.model_file = model_file_new
        self.st.model_file_3p = mode_file_3p_new
        self.st.akagi_ot_url = akagi_url_new
        self.st.akagi_ot_apikey = akagi_apikey_new
        self.st.mjapi_url = mjapi_url_new
        self.st.mjapi_user = mjapi_user_new
        self.st.mjapi_secret = mjapi_secret_new
        self.st.mjapi_model_select = mjapi_model_select_new
        self.st.mjapi_trial_code = self.mjapi_trial_code_var.get()
        self.st.shadow_mjapi_enabled = self.shadow_mjapi_var.get()
        shadow_url = self.shadow_mjapi_url_var.get().strip()
        if shadow_url and self.st.valid_url(shadow_url):
            self.st.shadow_mjapi_url = shadow_url

        self.st.auto_idle_move = self.auto_idle_move_var.get()
        self.st.auto_dahai_drag = self.auto_drag_dahai_var.get()
        self.st.auto_random_move = self.random_move_var.get()
        self.st.ai_randomize_choice = randomized_choice_new
        self.st.auto_reply_emoji_rate = reply_emoji_new        
        self.st.delay_random_lower = delay_lower_new
        self.st.delay_random_upper = delay_upper_new
        
        # HUD appearance
        style_opts = self.st.lan().HUD_STYLE_OPTIONS
        new_style = HUD_STYLES[style_opts.index(self.hud_style_var.get())] if self.hud_style_var.get() in style_opts else self.st.hud_style
        theme_opts = self.st.lan().HUD_THEME_OPTIONS
        new_theme = HUD_THEMES[theme_opts.index(self.hud_theme_var.get())] if self.hud_theme_var.get() in theme_opts else self.st.hud_theme
        self.st.hud_style = new_style
        self.st.hud_theme = new_theme
        self.st.hud_opacity = int(self.hud_opacity_var.get().rstrip('%')) / 100
        self.st.hud_scale = int(self.hud_scale_var.get().rstrip('%')) / 100
        self.st.fullscreen_browser = self.fullscreen_var.get()

        # 学习与防御 HUD 数据项
        self.st.hud_show_shanten_ukeire = self.hud_show_shanten_var.get()
        self.st.hud_show_danger = self.hud_show_danger_var.get()
        self.st.hud_show_suit_warning = self.hud_show_suit_var.get()
        self.st.hud_show_score = self.hud_show_score_var.get()
        self.st.hud_show_winrate = self.hud_show_winrate_var.get()
        data_modes = self.st.lan().HUD_DATA_MODES
        self.st.hud_data_mode = ('realtime','replay','off')[data_modes.index(self.hud_data_mode_var.get())] if self.hud_data_mode_var.get() in data_modes else 'realtime'
        self.st.enable_replay = self.enable_replay_var.get()
        self.st.enable_warning_engine = self.enable_warning_var.get()
        self.st.enable_skin_unlock = self.enable_skin_unlock_var.get()
        self.st.skin_unlock_fast = self.skin_unlock_fast_var.get()
        self.st.skin_unlock_prewarm = self.skin_unlock_prewarm_var.get()
        self.st.static_cache_enabled = self.static_cache_var.get()
        self.st.enable_emoji_unlock = self.enable_emoji_unlock_var.get()
        wd_opts = self.st.lan().WARNING_DISPLAY_OPTIONS
        self.st.warning_display = (('radar','badges','both','off')[wd_opts.index(self.warning_display_var.get())]
                                   if self.warning_display_var.get() in wd_opts else 'radar')

        # HUD style/theme/opacity apply live to the browser overlay (no restart needed)
        try:
            main_win = self.master  # SettingsWindow's parent is MainGUI
            bm = getattr(main_win, 'bot_manager', None)
            if bm is not None and bm.browser is not None:
                bm.browser.refresh_hud_style()
        except Exception as _e:
            LOGGER.warning('Could not refresh HUD style live: %s', _e)

        self.st.save_json()
        self.exit_save = True
        # The restart hint for MITM/proxy changes is shown by MainGUI after the
        # modal dialog closes, so the user sees exactly one prompt.
        self.destroy()
        

    def _on_clear_static_cache(self):
        """清空静态资源磁盘缓存。"""
        try:
            from common.utils import sub_folder
            cache_dir = sub_folder('static_cache')
            n = 0
            for f in cache_dir.iterdir():
                if f.is_file():
                    f.unlink(); n += 1
            messagebox.showinfo(self.st.lan().SETTINGS,
                                f"{self.st.lan().CLEAR_STATIC_CACHE}: {n}", parent=self)
        except Exception as e:
            messagebox.showerror('⚠', str(e), parent=self)

    def _on_reset_hud_pos(self):
        """清空所有 HUD 面板拖动偏移，恢复默认位置。"""
        self.st.hud_panel_positions = {}
        self.st.save_json()
        messagebox.showinfo(self.st.lan().SETTINGS,
                            self.st.lan().RESET_HUD_POS + " OK", parent=self)

    def _on_cancel(self):
        LOGGER.info("Closing settings window without saving")
        self.exit_save = False
        self.destroy()
