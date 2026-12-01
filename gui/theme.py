"""桌面 GUI 深色现代主题（与 HUD 毛玻璃风格呼应）。

集中定义色板/字体/间距，所有窗口共用，避免颜色字体散落各处。
tkinter 原生控件不支持圆角，用浅色 1px 边框 + 内边距模拟卡片质感。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

# ---- 色板（深色现代，jade 强调色，与 HUD 翡翠绿主题呼应）----
BG_DEEP      = '#111820'   # 窗口最底层
BG_PANEL     = '#18232c'   # 面板/卡片
BG_ELEVATED  = '#1f2d38'   # 浮起控件（输入框/按钮）
BORDER       = '#2c3e4a'   # 边框
TEXT_PRIMARY = '#e6edef'   # 主文字
TEXT_MUTED   = '#93a6b0'   # 次要文字
ACCENT       = '#7fd9b0'   # 强调（翡翠绿，HUD jade）
ACCENT_DARK  = '#3f9c7a'   # 强调按下
DANGER       = '#f07c7c'   # 危险/错误
WARN         = '#f5d98a'   # 警告
OK           = '#7fd9b0'   # 正常

FONT_FAMILY  = 'Microsoft YaHei'
FONT_MONO    = 'Consolas'
FONT_EMOJI   = 'Segoe UI Emoji'

PAD_X = 6
PAD_Y = 4
CARD_PAD = 8


def apply_theme(style: ttk.Style, font_size: int = 10):
    """把主题应用到 ttk 控件。ttk 用 configure，tk 原生控件需在创建处设置。"""
    style.theme_use('clam')   # clam 对深色背景支持最好
    style.configure('.', background=BG_DEEP, foreground=TEXT_PRIMARY,
                    fieldbackground=BG_ELEVATED, troughcolor=BG_PANEL,
                    font=(FONT_FAMILY, font_size))

    style.configure('TFrame', background=BG_DEEP)
    style.configure('TLabel', background=BG_DEEP, foreground=TEXT_PRIMARY,
                    font=(FONT_FAMILY, font_size))
    style.configure('TLabelframe', background=BG_DEEP, foreground=TEXT_MUTED,
                    bordercolor=BORDER, relief='groove')
    style.configure('TLabelframe.Label', background=BG_DEEP, foreground=TEXT_MUTED,
                    font=(FONT_FAMILY, font_size - 1))

    style.configure('TButton', background=BG_ELEVATED, foreground=TEXT_PRIMARY,
                    bordercolor=BORDER, relief='flat', padding=(8, 4),
                    font=(FONT_FAMILY, font_size))
    style.map('TButton',
              background=[('active', BORDER), ('pressed', ACCENT_DARK)],
              foreground=[('active', ACCENT)])

    style.configure('Accent.TButton', background=ACCENT_DARK, foreground='#0d1a16',
                    bordercolor=ACCENT, padding=(10, 5),
                    font=(FONT_FAMILY, font_size, 'bold'))
    style.map('Accent.TButton', background=[('active', ACCENT)])

    for widget in ('TEntry', 'TCombobox'):
        style.configure(widget, fieldbackground=BG_ELEVATED, foreground=TEXT_PRIMARY,
                        bordercolor=BORDER, insertcolor=TEXT_PRIMARY,
                        padding=(5, 3), font=(FONT_FAMILY, font_size))
        style.map(widget, fieldbackground=[('focus', BG_PANEL)])

    style.configure('TCheckbutton', background=BG_DEEP, foreground=TEXT_PRIMARY,
                    indicatorcolor=BG_ELEVATED, font=(FONT_FAMILY, font_size))
    style.map('TCheckbutton', indicatorcolor=[('selected', ACCENT)])

    style.configure('TNotebook', background=BG_DEEP, bordercolor=BORDER)
    style.configure('TNotebook.Tab', background=BG_PANEL, foreground=TEXT_MUTED,
                    padding=(10, 4), bordercolor=BORDER)
    style.map('TNotebook.Tab',
              background=[('selected', BG_ELEVATED)],
              foreground=[('selected', ACCENT)])

    style.configure('Treeview', background=BG_PANEL, fieldbackground=BG_PANEL,
                    foreground=TEXT_PRIMARY, bordercolor=BORDER)
    style.configure('Treeview.Heading', background=BG_ELEVATED,
                    foreground=TEXT_MUTED, font=(FONT_FAMILY, font_size))

    style.configure('TScrollbar', background=BG_PANEL, troughcolor=BG_DEEP,
                    bordercolor=BORDER, arrowcolor=TEXT_MUTED)

    style.configure('TProgressbar', background=ACCENT, troughcolor=BG_ELEVATED,
                    bordercolor=BORDER)


def style_text(widget: tk.Text, font_size: int = 10):
    """统一 tk.Text 外观（tk 原生不支持 ttk 样式）。"""
    widget.configure(bg=BG_PANEL, fg=TEXT_PRIMARY,
                     insertbackground=TEXT_PRIMARY,
                     selectbackground=ACCENT_DARK, selectforeground=TEXT_PRIMARY,
                     highlightbackground=BORDER, highlightcolor=BORDER,
                     font=(FONT_FAMILY, font_size), padx=6, pady=4,
                     relief='flat', borderwidth=1)


def style_toplevel(win: tk.Toplevel | tk.Tk):
    win.configure(bg=BG_DEEP)
