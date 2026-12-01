""" Mahjong Copilot

Copyright (C) 2024 Latorc (Github page: https://github.com/latorc)

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

# Parse lightweight CLI flags BEFORE importing any GUI modules, so that
# `--version`/`--help` work on headless machines without tkinter.
import argparse
import sys
from pathlib import Path

_version = 'unknown'
for _candidate in (Path(__file__).resolve().parent / "version", Path("version")):
    try:
        _text = _candidate.read_text(encoding="utf-8").strip()
        if _text:
            _version = _text
            break
    except Exception:
        continue

_parser = argparse.ArgumentParser(description="Mahjong Copilot")
_parser.add_argument('--version', action='version', version=_version,
                     help="show program's version number and exit")
_args = _parser.parse_args()
# (argparse handles --help and --version by exiting; nothing else to dispatch.)

from gui.main_gui import MainGUI
from common import utils
from common.log_helper import LogHelper, LOGGER
from common.settings import Settings
from bot_manager import BotManager


def main():
    """ Main entry point """
    try:
        LogHelper.config_logging()
        setting = Settings()
        # utils.set_dpi_awareness()
        utils.prevent_sleep()
        bot_manager = BotManager(setting)
        gui = MainGUI(setting, bot_manager)
        gui.mainloop()
    except SystemExit:
        # Never swallow intentional exits (e.g. argparse, update restarts).
        raise
    except Exception as exc:  # pylint: disable=broad-except
        LOGGER.exception("Startup failed: %s", exc)
        try:
            import tkinter.messagebox as messagebox
            messagebox.showerror('启动失败', str(exc))
        except Exception:  # pylint: disable=broad-except
            # Headless environment or GUI not available: logging is enough.
            pass


if __name__ == "__main__":
    main()
