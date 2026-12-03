"""Dosya tabanlı otomatik başlatma (macOS LaunchAgent ve Linux XDG autostart).

Saf Python'dur; ev dizini parametre olarak verilebildiği için her platformda test edilebilir.
"""

from __future__ import annotations

import plistlib
import shlex
from pathlib import Path
from typing import Sequence

from .base import AutostartBackend


class LaunchAgentAutostart(AutostartBackend):
    """``~/Library/LaunchAgents/<label>.plist`` dosyası ile oturum açılışında başlatır."""

    def __init__(self, label: str, command: Sequence[str], home: Path | None = None):
        self.label = label
        self.command = list(command)
        self.path = (home or Path.home()) / "Library" / "LaunchAgents" / f"{label}.plist"

    def plist(self) -> dict:
        return {
            "Label": self.label,
            "ProgramArguments": self.command,
            "RunAtLoad": True,
            "KeepAlive": False,
            "ProcessType": "Interactive",
            "LimitLoadToSessionType": "Aqua",
        }

    def is_enabled(self) -> bool:
        try:
            with self.path.open("rb") as fh:
                data = plistlib.load(fh)
        except (OSError, plistlib.InvalidFileException):
            return False
        return data.get("ProgramArguments") == self.command

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("wb") as fh:
                plistlib.dump(self.plist(), fh)
        else:
            self.path.unlink(missing_ok=True)


class XdgAutostart(AutostartBackend):
    """``~/.config/autostart/<name>.desktop`` (Linux geliştirme ortamı için)."""

    def __init__(self, name: str, command: Sequence[str], config_home: Path | None = None):
        self.command = list(command)
        self.path = (config_home or Path.home() / ".config") / "autostart" / f"{name}.desktop"

    def is_enabled(self) -> bool:
        return self.path.exists()

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            exec_line = " ".join(shlex.quote(part) for part in self.command)
            self.path.write_text(
                "[Desktop Entry]\nType=Application\nName=Clipboard Manager\n"
                f"Exec={exec_line}\nX-GNOME-Autostart-enabled=true\n",
                encoding="utf-8",
            )
        else:
            self.path.unlink(missing_ok=True)
