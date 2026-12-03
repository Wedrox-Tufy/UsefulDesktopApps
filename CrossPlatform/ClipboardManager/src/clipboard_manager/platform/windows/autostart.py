"""Windows'ta oturum açılışında başlatma (HKCU\\...\\Run kayıt defteri değeri)."""

from __future__ import annotations

import subprocess
from typing import Sequence

from ..base import AutostartBackend

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _normalize(command: str) -> str:
    return command.replace('"', "").strip().casefold()


class WindowsAutostart(AutostartBackend):
    def __init__(self, name: str, command: Sequence[str]):
        self.name = name
        self.value = subprocess.list2cmdline(list(command))

    def is_enabled(self) -> bool:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                value, _ = winreg.QueryValueEx(key, self.name)
        except OSError:
            return False
        # Kurulum programı yolu her zaman tırnakla yazar; karşılaştırma tırnak ve harf duyarsızdır.
        return _normalize(value) == _normalize(self.value)

    def set_enabled(self, enabled: bool) -> None:
        import winreg

        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, self.name, 0, winreg.REG_SZ, self.value)
            else:
                try:
                    winreg.DeleteValue(key, self.name)
                except FileNotFoundError:
                    pass
