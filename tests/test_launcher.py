"""vision_launcher.py 单元测试：路径解析与 PID 管理（不真启动进程）。"""
from pathlib import Path
import vision_launcher as VL


def test_resolve_default_path():
    vl = VL.VisionLauncher()
    assert vl.is_available()
    assert vl.main_py.name == 'main.py'
    assert vl.root.name == 'MahjongVision'


def test_resolve_relative_configured():
    vl = VL.VisionLauncher('../MahjongVision')
    assert vl.root == VL.VisionLauncher().root


def test_pid_lifecycle(tmp_path):
    vl = VL.VisionLauncher()
    vl.pid_path = Path(tmp_path) / 'v.pid'
    assert vl.is_running() is False
    vl._write_pid(99999999)
    assert vl.is_running() is False     # 死 PID
    vl._write_pid(__import__('os').getpid())
    assert vl.is_running() is True      # 活 PID（自己）
    vl._clear_pid()
    assert not vl.pid_path.exists()


def test_stop_no_pid_is_safe(tmp_path):
    vl = VL.VisionLauncher()
    vl.pid_path = Path(tmp_path) / 'v.pid'
    assert vl.stop() is False
