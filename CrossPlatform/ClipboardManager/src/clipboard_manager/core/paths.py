"""Uygulama verilerinin konumu (işletim sistemi kurallarına uygun)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional

from .osinfo import MACOS, WINDOWS

DATA_DIR_ENV = "CLIPBOARD_MANAGER_DATA_DIR"


@dataclass(frozen=True)
class AppPaths:
    data_dir: Path

    @property
    def settings_file(self) -> Path:
        return self.data_dir / "settings.json"

    @property
    def database_file(self) -> Path:
        return self.data_dir / "history.db"

    @property
    def fallback_key_file(self) -> Path:
        return self.data_dir / "history.key"

    @property
    def log_file(self) -> Path:
        return self.data_dir / "logs" / "clipboard-manager.log"

    @classmethod
    def resolve(
        cls,
        app_name: str,
        os_name: str,
        override: Optional[str] = None,
        env: Mapping[str, str] = os.environ,
        home: Optional[Path] = None,
    ) -> "AppPaths":
        override = override or env.get(DATA_DIR_ENV)
        if override:
            return cls(Path(override).expanduser())
        home = home or Path.home()
        if os_name == WINDOWS:
            base = Path(env.get("APPDATA") or home / "AppData" / "Roaming")
        elif os_name == MACOS:
            base = home / "Library" / "Application Support"
        else:
            base = Path(env.get("XDG_DATA_HOME") or home / ".local" / "share")
        return cls(base / app_name)
