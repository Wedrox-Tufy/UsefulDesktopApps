"""Otomatik güncellemenin ForceDelete'e bağlanması (arayüzden bağımsız kısım).

Yalnızca arayüz modunda kullanılır; ``--cli``, ``--register``, ``--unregister`` ve duman testi hiç ağ
bağlantısı açmaz. Açılışta (son kontrolden 24 saat geçtiyse) arka planda denetler ve indirir; güncelleme
pencere kapanırken, silme işlemi sürmüyorsa kurulur ve uygulama yeniden açılmaz.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Callable

from . import APP_NAME, __version__, updater

SLUG = "force-delete"
_TERMINAL = ("up_to_date", "error", "ready", "manual")


def install_update(kind: str, file: Path) -> None:
    if kind != "windows-installer":
        raise updater.UpdateError("Bu kurulum kendini güncelleyemiyor")
    updater.apply_inno(file, relaunch=False)


def settings_dir() -> Path:
    """Ayarlar: ``%APPDATA%\\ForceDelete``."""
    return Path(os.environ.get("APPDATA") or Path.home() / ".config") / APP_NAME


def data_dir() -> Path:
    """İndirmeler ve güncelleme durumu: ``%LOCALAPPDATA%\\ForceDelete`` (dolaşan profile girmez)."""
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / APP_NAME


class UpdateController:
    def __init__(self, settings_path: Path, data_path: Path, *, updater_factory=None,
                 installer: Callable[[str, Path], None] = install_update) -> None:
        self.settings_path = Path(settings_path)
        self._installer = installer
        self._post: Callable[[Callable[[], None]], None] = lambda fn: fn()
        self._listener: Callable[[object, bool], None] = lambda event, manual: None
        self._manual = False
        self.ready = None
        factory = updater_factory or (lambda on_event: updater.Updater(
            SLUG, __version__, Path(data_path), updater.install_kind(Path(sys.executable)), on_event))
        self.updater = factory(self._dispatch)

    @classmethod
    def create(cls) -> UpdateController | None:
        """Paketlenmiş uygulamada denetleyiciyi kurar; kaynaktan çalışırken ya da kapatılmışsa ``None``."""
        if updater.updates_disabled():
            return None
        return cls(settings_dir() / "settings.json", data_dir())

    # --- Ayar ---------------------------------------------------------------------------------------------

    def _load(self) -> dict:
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    @property
    def auto_enabled(self) -> bool:
        value = self._load().get("auto_update", True)
        return value if isinstance(value, bool) else True

    def set_auto(self, on: bool) -> None:
        data = self._load()
        data["auto_update"] = bool(on)
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            self.settings_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    # --- Denetim ------------------------------------------------------------------------------------------

    def attach(self, post: Callable[[Callable[[], None]], None], listener: Callable[[object, bool], None]) -> None:
        """``post`` olayları arayüz iş parçacığına taşır; ``listener(olay, elle_mi)`` orada çağrılır."""
        self._post = post
        self._listener = listener

    def start(self) -> str:
        """Açılışta çağrılır; az önce kurulan sürümü (varsa, bir kez) döndürür."""
        notice = self.updater.take_notice()
        if updater.smoke_mode():
            self.check(manual=True)
        elif self.auto_enabled:
            self.check(manual=False)
        return notice

    def check(self, manual: bool) -> None:
        self._manual = self._manual or manual
        self.updater.check(manual)

    def _dispatch(self, event) -> None:
        self._post(lambda: self._handle(event))

    def _handle(self, event) -> None:
        manual = self._manual
        if event.kind in _TERMINAL:
            self._manual = False
        if event.kind == "ready":
            self.ready = event
        elif event.kind in ("up_to_date", "manual"):
            self.ready = None  # bekleyen sürüm geri çekilmiş olabilir: kapanışta kurulmaz
        self._listener(event, manual)

    def install_if_ready(self) -> bool:
        """Hazır güncellemeyi kurar (kurulum programı ayrı süreçte başlar). Başarısızsa sonraki açılışta yeniden."""
        event = self.ready
        if event is None:
            return False
        try:
            self.updater.mark_installed(event.manifest.version)
            self._installer(self.updater.asset_kind, event.file)
        except (updater.UpdateError, OSError):
            return False
        return True
