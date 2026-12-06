"""Kullanıcı ayarları: model, doğrulama ve JSON dosyasında kalıcı saklama."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .hotkey import Hotkey, HotkeyParseError, default_hotkey
from .osinfo import MACOS, WINDOWS

log = logging.getLogger(__name__)

SETTINGS_VERSION = 1

# Sabitlenmemiş kayıt sınırı. Sınır aşılınca en eski sabitlenmemiş kayıtlar silinir;
# sabitlenmiş kayıtlar bu sayıya dahil değildir.
DEFAULT_MAX_ENTRIES = 25
MAX_ENTRIES_RANGE = (5, DEFAULT_MAX_ENTRIES)
RETENTION_DAYS_RANGE = (0, 3650)  # 0 = süresiz
MAX_ITEM_KB_RANGE = (1, 10 * 1024)
THEMES = ("system", "light", "dark")

# Şifre yöneticileri; çoğu zaten içeriği "hassas" olarak işaretler, bu liste ikinci bir güvencedir.
DEFAULT_EXCLUDED_APPS = {
    WINDOWS: [
        "KeePass.exe", "KeePassXC.exe", "1Password.exe", "Bitwarden.exe", "Dashlane.exe",
        "NordPass.exe", "Enpass.exe", "ProtonPass.exe",
    ],
    MACOS: [
        "com.1password.1password", "com.agilebits.onepassword7", "org.keepassxc.keepassxc",
        "com.bitwarden.desktop", "com.apple.keychainaccess", "com.apple.Passwords",
        "com.dashlane.dashlanephonefinal", "com.nordpass.macos.NordPass", "in.sinew.Enpass-Desktop",
        "me.proton.pass.electron",
    ],
}


@dataclass
class Settings:
    hotkey: str = ""
    max_entries: int = DEFAULT_MAX_ENTRIES
    retention_days: int = 30
    launch_at_login: bool = False
    theme: str = "system"
    tracking_paused: bool = False
    paste_on_select: bool = True
    ignore_sensitive: bool = True
    excluded_apps: list[str] = field(default_factory=list)
    max_item_kb: int = 1024
    auto_update: bool = True

    @classmethod
    def defaults(cls, os_name: str) -> "Settings":
        return cls(
            hotkey=default_hotkey(os_name).to_string(),
            excluded_apps=list(DEFAULT_EXCLUDED_APPS.get(os_name, [])),
        )

    @property
    def max_item_bytes(self) -> int:
        return self.max_item_kb * 1024

    def to_dict(self) -> dict:
        data = asdict(self)
        data["version"] = SETTINGS_VERSION
        return data

    @classmethod
    def from_dict(cls, data: dict, os_name: str) -> "Settings":
        """Bilinmeyen alanları yok sayar, hatalı değerleri varsayılana çeker, sınırları uygular."""
        result = cls.defaults(os_name)
        if not isinstance(data, dict):
            return result
        defaults = cls.defaults(os_name)
        for f in fields(cls):
            if f.name not in data:
                continue
            value = data[f.name]
            expected = type(getattr(defaults, f.name))
            if expected is int and isinstance(value, bool):
                continue
            if isinstance(value, expected):
                setattr(result, f.name, value)
        return result.normalized(os_name)

    def normalized(self, os_name: str) -> "Settings":
        """Değerleri izin verilen aralıklara çeker; kendini döndürür."""
        self.max_entries = _clamp(self.max_entries, MAX_ENTRIES_RANGE)
        self.retention_days = _clamp(self.retention_days, RETENTION_DAYS_RANGE)
        self.max_item_kb = _clamp(self.max_item_kb, MAX_ITEM_KB_RANGE)
        if self.theme not in THEMES:
            self.theme = "system"
        try:
            self.hotkey = Hotkey.parse(self.hotkey).to_string()
        except HotkeyParseError:
            self.hotkey = default_hotkey(os_name).to_string()
        seen = set()
        apps = []
        for app in self.excluded_apps:
            if isinstance(app, str) and app.strip() and app.strip().casefold() not in seen:
                seen.add(app.strip().casefold())
                apps.append(app.strip())
        self.excluded_apps = apps
        return self


def _clamp(value: int, bounds: tuple[int, int]) -> int:
    low, high = bounds
    return max(low, min(high, int(value)))


class SettingsStore:
    """Ayarları JSON dosyasına atomik olarak yazar/okur."""

    def __init__(self, path: Path, os_name: str):
        self.path = Path(path)
        self.os_name = os_name

    def load(self) -> Settings:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return Settings.defaults(self.os_name)
        except (OSError, ValueError) as exc:
            log.warning("Ayar dosyası okunamadı, varsayılanlar kullanılıyor: %s", exc)
            return Settings.defaults(self.os_name)
        return Settings.from_dict(data, self.os_name)

    def save(self, settings: Settings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(settings.to_dict(), ensure_ascii=False, indent=2)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".settings-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
