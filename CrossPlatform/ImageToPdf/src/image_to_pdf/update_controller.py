"""Otomatik güncellemenin ImageToPdf arayüzüne bağlanması.

Açılışta (son kontrolden 24 saat geçtiyse) arka planda denetler ve indirir; güncelleme **uygulama kapanınca**
kurulur ve uygulama yeniden açılmaz. Başka bir ImageToPdf penceresi açıksa kurulum bir sonraki kapanışa
ertelenir. Kendiliğinden kurulamayan kurulumlarda (taşınabilir zip, yazma izni yok) "Güncelle (vX)" Release
sayfasını açar.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QStandardPaths, Qt, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import QLabel

from . import APP_DISPLAY_NAME, BUNDLE_ID, __version__, updater

SLUG = "image-to-pdf"
SETTINGS_KEY = "updates/auto"


def install_update(kind: str, file: Path) -> None:
    if kind == "windows-installer":
        updater.apply_inno(file, relaunch=False)
    elif kind == "macos-app":
        bundle = updater.app_bundle_of(Path(sys.executable))
        if bundle is None:
            raise updater.UpdateError("Uygulama paketi bulunamadı")
        updater.apply_macos_app(file, bundle, BUNDLE_ID, False, os.getpid())
    else:
        raise updater.UpdateError("Bu kurulum kendini güncelleyemiyor")


def default_data_dir() -> Path:
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))


class UpdateController(QObject):
    updateEvent = Signal(object)

    def __init__(self, window, settings: QSettings, data_dir: Path, *, updater_factory=None,
                 installer=install_update, pid: int | None = None) -> None:
        super().__init__(window)
        self.window = window
        self.settings = settings
        self.data_dir = Path(data_dir)
        self.running_dir = self.data_dir / "running"
        self.pid = pid if pid is not None else os.getpid()
        self._installer = installer
        self._manual = False
        self._ready = None
        self._release_url = ""

        self.act_check_updates = QAction("Güncellemeleri denetle…", window)
        self.act_check_updates.triggered.connect(lambda: self.check(manual=True))
        self.act_auto_update = QAction("Güncellemeleri otomatik denetle", window, checkable=True)
        self.act_auto_update.setChecked(self.auto_enabled)
        self.act_auto_update.toggled.connect(lambda on: self.settings.setValue(SETTINGS_KEY, on))
        self.act_update_now = QAction("Şimdi güncelle", window)
        self.act_update_now.setVisible(False)
        self.act_update_now.triggered.connect(self._update_now)
        menu = window.help_menu
        menu.insertSeparator(menu.actions()[0] if menu.actions() else None)
        for action in (self.act_update_now, self.act_check_updates, self.act_auto_update):
            menu.insertAction(menu.actions()[0], action) if menu.actions() else menu.addAction(action)
        self.status_label = QLabel()
        self.status_label.hide()
        window.statusBar().addPermanentWidget(self.status_label)

        self.updateEvent.connect(self._on_event, Qt.ConnectionType.AutoConnection)
        factory = updater_factory or (lambda on_event: updater.Updater(
            SLUG, __version__, self.data_dir, updater.install_kind(Path(sys.executable)), on_event))
        self.updater = factory(self.updateEvent.emit)

    @classmethod
    def create(cls, window, settings: QSettings) -> UpdateController | None:
        """Paketlenmiş uygulamada denetleyiciyi kurar; kaynaktan çalışırken ya da kapatılmışsa ``None``."""
        if updater.updates_disabled():
            return None
        return cls(window, settings, default_data_dir())

    @property
    def auto_enabled(self) -> bool:
        return bool(self.settings.value(SETTINGS_KEY, True, type=bool))

    def start(self) -> None:
        self._register()
        version = self.updater.take_notice()
        if version:
            self.window.statusBar().showMessage(f"{APP_DISPLAY_NAME} v{version} sürümüne güncellendi.", 10000)
        if updater.smoke_mode():
            self.check(manual=True)
        elif self.auto_enabled:
            self.check(manual=False)

    def check(self, manual: bool) -> None:
        self._manual = self._manual or manual
        self.updater.check(manual)

    # ------------------------------------------------------------------ olaylar

    def _status(self, text: str, timeout: int = 8000) -> None:
        self.window.statusBar().showMessage(text, timeout)

    def _on_event(self, event) -> None:
        manual = self._manual
        if event.kind in ("up_to_date", "error", "ready", "manual"):
            self._manual = False
        version = event.manifest.version if event.manifest else ""
        if event.kind == "up_to_date":
            # Bekleyen sürüm geri çekilmiş olabilir: kapanışta kurulmaz, düğmeler kalkar.
            self._ready = None
            self._release_url = ""
            self.act_update_now.setVisible(False)
            self.status_label.hide()
            if manual:
                self._status(f"{APP_DISPLAY_NAME} güncel (v{__version__}).")
        elif event.kind == "downloading" and manual:
            self._status(f"v{version} indiriliyor…", 0)
        elif event.kind == "error" and manual:
            self._status(event.message)
        elif event.kind == "manual":
            self._ready = None
            self._release_url = event.manifest.notes_url
            self.act_update_now.setText(f"Güncelle (v{version})")
            self.act_update_now.setVisible(True)
            self.status_label.setText(f"v{version} yayınlandı")
            self.status_label.show()
        elif event.kind == "ready":
            self._ready = event
            self.act_update_now.setText("Şimdi güncelle (uygulama kapanır)")
            self.act_update_now.setVisible(True)
            self.status_label.setText(f"Kapatınca v{version} kurulacak")
            self.status_label.show()
            if updater.smoke_mode():
                self.window.close()

    def _update_now(self) -> None:
        if self._ready is not None:
            self.window.close()
        elif self._release_url:
            QDesktopServices.openUrl(QUrl(self._release_url))

    # ------------------------------------------------------------------ kapanış

    def finish(self) -> None:
        """Uygulama kapanırken çağrılır: hazır güncelleme varsa ve başka pencere yoksa kurar."""
        try:
            event = self._ready
            if event is None:
                return
            if self.others_running():
                return  # indirme saklı: sonraki açılışta beklemeden yeniden hazırlanır ve kapanışta kurulur
            try:
                self.updater.mark_installed(event.manifest.version)
                self._installer(self.updater.asset_kind, event.file)
            except (updater.UpdateError, OSError):
                pass  # bir sonraki açılışta yeniden denenir
        finally:
            self.unregister()

    def _register(self) -> None:
        try:
            self.running_dir.mkdir(parents=True, exist_ok=True)
            (self.running_dir / str(self.pid)).write_text("")
        except OSError:
            pass

    def unregister(self) -> None:
        try:
            (self.running_dir / str(self.pid)).unlink()
        except OSError:
            pass

    def others_running(self) -> bool:
        alive = False
        try:
            entries = list(self.running_dir.iterdir())
        except OSError:
            return False
        for entry in entries:
            if not entry.name.isdigit() or int(entry.name) == self.pid:
                continue
            if updater.wait_for_exit(int(entry.name), 0):
                try:
                    entry.unlink()
                except OSError:
                    pass
            else:
                alive = True
        return alive
