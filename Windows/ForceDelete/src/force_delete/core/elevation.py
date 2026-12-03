"""Yönetici izni denetimi ve uygulamayı yönetici olarak yeniden başlatma."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from . import paths


def is_admin() -> bool:
    if not paths.IS_WINDOWS:
        import os

        return hasattr(os, "geteuid") and os.geteuid() == 0
    from . import win32

    try:
        return bool(win32.IsUserAnAdmin())
    except OSError:
        return False


def self_command() -> list[str]:
    """Bu uygulamayı yeniden çalıştıracak komut (paketlenmişse .exe, değilse pythonw + launcher.py)."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    interpreter = str(pythonw if paths.IS_WINDOWS and pythonw.exists() else exe)
    launcher = Path(__file__).resolve().parents[3] / "launcher.py"
    return [interpreter, str(launcher)]


def relaunch_as_admin(args: list[str]) -> bool:
    """UAC penceresiyle uygulamayı yönetici olarak başlatır. Kullanıcı reddederse ``False`` döner."""
    if not paths.IS_WINDOWS:
        return False
    from . import win32

    command = self_command()
    params = subprocess.list2cmdline(command[1:] + args)
    result = win32.ShellExecuteW(None, "runas", command[0], params, None, 1)  # SW_SHOWNORMAL
    return (result or 0) > 32
