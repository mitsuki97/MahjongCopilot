"""MahjongVision 启动器：MITM 关闭时由 Copilot 拉起纯视觉助手。

设计：
- Vision 是独立项目（默认 ../MahjongVision），不改它任何文件
- 用其自带 .venv/Scripts/python.exe 运行 main.py --run
- 分离进程启动（CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS），不随本进程退出
- PID 写到本地文件，供下次停止/去重；只管理"自己拉起的"进程，绝不杀用户手动开的 Vision
"""
from __future__ import annotations

import os
import sys
import subprocess
from pathlib import Path

from common.log_helper import LOGGER

PID_FILE = 'vision_launcher.pid'


def _project_root() -> Path:
    """MahjongCopilot 项目根目录（本文件所在目录）。"""
    return Path(__file__).resolve().parent


def resolve_vision_root(configured: str = '') -> Path:
    """解析 Vision 目录：优先用配置值，否则用同级 ../MahjongVision。"""
    if configured:
        p = Path(configured).expanduser()
        if not p.is_absolute():
            p = (_project_root() / p).resolve()
        return p
    return (_project_root().parent / 'MahjongVision').resolve()


class VisionLauncher:
    """拉起/停止 MahjongVision 子进程。"""

    def __init__(self, vision_root: str = ''):
        self.root = resolve_vision_root(vision_root)
        self.pid_path = _project_root() / PID_FILE

    # ---- 路径 ----
    @property
    def main_py(self) -> Path:
        return self.root / 'main.py'

    @property
    def python_exe(self) -> Path:
        # 优先 Vision 自带 venv，其次本项目 venv，最后系统 python
        candidates = [
            self.root / '.venv' / 'Scripts' / 'python.exe',
            _project_root() / '.venv-test' / 'Scripts' / 'python.exe',
        ]
        for c in candidates:
            if c.is_file():
                return c
        return Path(sys.executable)

    def is_available(self) -> bool:
        return self.main_py.is_file()

    # ---- PID 管理（只管自己拉起的）----
    def _read_pid(self) -> int | None:
        try:
            return int(self.pid_path.read_text(encoding='utf-8').strip())
        except Exception:
            return None

    def _write_pid(self, pid: int):
        try:
            self.pid_path.write_text(str(pid), encoding='utf-8')
        except Exception as e:
            LOGGER.warning('Write vision pid failed: %s', e)

    def _clear_pid(self):
        try:
            if self.pid_path.exists():
                self.pid_path.unlink()
        except Exception:
            pass

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        if not pid:
            return False
        try:
            if sys.platform == 'win32':
                import ctypes
                PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
                h = ctypes.windll.kernel32.OpenProcess(
                    PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
                if not h:
                    return False
                ctypes.windll.kernel32.CloseHandle(h)
                return True
            os.kill(pid, 0)
            return True
        except Exception:
            return False

    def is_running(self) -> bool:
        """我们拉起的 Vision 进程是否还活着。"""
        return self._pid_alive(self._read_pid() or 0)

    # ---- 启动 / 停止 ----
    def start(self, args: list[str] | None = None) -> bool:
        """拉起 Vision（--run 实盘）。返回是否成功发起。"""
        if not self.is_available():
            LOGGER.error('MahjongVision not found at %s', self.root)
            return False
        if self.is_running():
            LOGGER.info('MahjongVision already running (pid=%s), skip', self._read_pid())
            return True
        py = self.python_exe
        cmd = [str(py), str(self.main_py)] + (args if args is not None else ['--run'])
        LOGGER.info('Launching MahjongVision: %s', ' '.join(cmd))
        try:
            kwargs = {}
            if sys.platform == 'win32':
                # 分离进程组 + 不绑定控制台，避免随本程序/agent 回合退出
                kwargs['creationflags'] = (
                    subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS)
                kwargs['startupinfo'] = _hidden_startupinfo()
            kwargs.update({
                'cwd': str(self.root),
                'stdin': subprocess.DEVNULL,
                'stdout': subprocess.DEVNULL,
                'stderr': subprocess.DEVNULL,
            })
            proc = subprocess.Popen(cmd, **kwargs)
            self._write_pid(proc.pid)
            LOGGER.info('MahjongVision launched, pid=%s', proc.pid)
            return True
        except Exception as e:
            LOGGER.error('Launch MahjongVision failed: %s', e, exc_info=True)
            return False

    def stop(self) -> bool:
        """停止我们拉起的 Vision 进程（只按 PID 文件，绝不误杀其他进程）。"""
        pid = self._read_pid()
        if not pid or not self._pid_alive(pid):
            self._clear_pid()
            return False
        try:
            if sys.platform == 'win32':
                subprocess.run(['taskkill', '/PID', str(pid), '/F', '/T'],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=10)
            else:
                os.kill(pid, 15)
            LOGGER.info('MahjongVision stopped, pid=%s', pid)
        except Exception as e:
            LOGGER.warning('Stop MahjongVision failed: %s', e)
        self._clear_pid()
        return True


def _hidden_startupinfo():
    """Windows 下隐藏子进程控制台窗口。"""
    if sys.platform != 'win32':
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0  # SW_HIDE
    return si
