"""复盘统计窗口：展示已落盘牌谱的统计面板。"""
import threading
import tkinter as tk
from tkinter import ttk, messagebox

from common.settings import Settings
from common.log_helper import LOGGER
from game.replay import ReplayRecorder, compute_stats


class ReplayWindow(tk.Toplevel):
    """复盘统计面板：局数/平均顺位/和了率/放铳率/立直率/AI采纳率。"""

    def __init__(self, parent, setting: Settings):
        super().__init__(parent)
        self.st = setting
        self.title('麻将 Copilot - 复盘统计')
        self.geometry('480x360')
        self.minsize(480, 360)
        parent_x, parent_y = parent.winfo_x(), parent.winfo_y()
        self.geometry(f'+{parent_x+20}+{parent_y+20}')
        from . import theme as THEME
        style = ttk.Style(self)
        THEME.apply_theme(style)
        THEME.style_toplevel(self)

        main = ttk.Frame(self, padding=16)
        main.pack(expand=True, fill='both')

        ttk.Label(main, text='📊 本地牌谱复盘统计',
                  font=('Microsoft YaHei', 13, 'bold')).pack(anchor=tk.W, pady=(0, 10))

        self.stats_var = tk.StringVar(value='加载中...')
        self.stats_label = ttk.Label(main, textvariable=self.stats_var,
                                     font=(THEME.FONT_MONO, 12), justify=tk.LEFT,
                                     anchor=tk.NW, wraplength=430,
                                     foreground=THEME.TEXT_PRIMARY)
        self.stats_label.pack(expand=True, fill='both', anchor=tk.NW)

        btn_frame = ttk.Frame(main)
        btn_frame.pack(fill=tk.X, pady=8)
        ttk.Button(btn_frame, text='刷新', command=self._refresh).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn_frame, text='打开牌谱目录', command=self._open_folder).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn_frame, text='关闭', command=self.destroy).pack(side=tk.RIGHT, padx=4)

        self._refresh()

    def _refresh(self):
        """在后台线程统计牌谱，避免磁盘 I/O / gzip 解压阻塞 GUI 主线程。"""
        self.stats_var.set('统计中...')
        thread = threading.Thread(target=self._compute_stats_bg, daemon=True)
        thread.start()

    def _compute_stats_bg(self):
        """后台线程：只计算最终字符串，回写一律通过 after 交给主线程。"""
        try:
            recorder = ReplayRecorder()
            paths = recorder.list_games()
            stats = compute_stats(paths, seat=0)
            adopt = stats['ai_adopt_rate']
            adopt_str = f"{adopt:.1%}" if adopt is not None else '（暂无数据）'
            avg_rank = stats['avg_rank']
            rank_str = f"{avg_rank}" if avg_rank is not None else '-'
            lines = [
                f"牌谱局数: {stats['valid_games']} / {stats['total_games']}",
                f"平均顺位: {rank_str}",
                f"和了率:   {stats['win_rate']:.1%}",
                f"放铳率:   {stats['deal_in_rate']:.1%}",
                f"立直率:   {stats['riichi_rate']:.1%}",
                f"AI采纳率: {adopt_str}",
                "",
                f"和了 {stats['win_games']} 局 / 放铳 {stats['deal_in_games']} 局 / 立直 {stats['riichi_games']} 局",
            ]
            if not paths:
                lines.append("")
                lines.append("提示: 开启『保存牌谱供复盘』后，对局结束会自动落盘。")
            result = '\n'.join(lines)
        except Exception as e:
            LOGGER.warning('Replay stats failed: %s', e)
            result = f'统计失败: {e}'
        # 只回写最终字符串，保证 tkinter 操作留在主线程
        self.after(0, lambda: self.stats_var.set(result))

    def _open_folder(self):
        """在文件管理器中打开牌谱目录。"""
        try:
            import os
            folder = ReplayRecorder().folder
            os.makedirs(folder, exist_ok=True)
            os.startfile(folder)
        except Exception as e:
            LOGGER.warning('Open replay folder failed: %s', e)
            messagebox.showerror('⚠', str(e), parent=self)
