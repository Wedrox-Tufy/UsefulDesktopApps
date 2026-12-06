"""Sistem tepsisi (Windows) / menü çubuğu (macOS) simgesi ve menüsü."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from .. import APP_DISPLAY_NAME
from ..core.osinfo import MACOS
from .icons import app_icon

PAUSE_CHOICES = [(15 * 60, "15 dakika"), (60 * 60, "1 saat"), (8 * 60 * 60, "8 saat")]


class TrayController(QObject):
    showHistory = Signal()
    showSettings = Signal()
    clearHistory = Signal(bool)  # True: sabitlenmişler dahil
    pauseFor = Signal(int)  # saniye
    pauseIndefinitely = Signal()
    resume = Signal()
    checkUpdates = Signal()
    installUpdate = Signal()
    quit = Signal()

    def __init__(self, os_name: str, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.os_name = os_name
        self.tray = QSystemTrayIcon(self)
        self.menu = QMenu()

        self.show_action = QAction("Geçmişi göster", self.menu)
        self.show_action.triggered.connect(self.showHistory.emit)
        self.menu.addAction(self.show_action)
        self.menu.addSeparator()

        self.status_action = QAction("", self.menu)
        self.status_action.setEnabled(False)
        self.menu.addAction(self.status_action)

        self.pause_menu = self.menu.addMenu("Takibi duraklat")
        for seconds, label in PAUSE_CHOICES:
            action = self.pause_menu.addAction(label)
            action.triggered.connect(lambda _=False, s=seconds: self.pauseFor.emit(s))
        self.pause_menu.addSeparator()
        self.pause_menu.addAction("Ben devam ettirene kadar", self.pauseIndefinitely.emit)

        self.resume_action = QAction("Takibi sürdür", self.menu)
        self.resume_action.triggered.connect(self.resume.emit)
        self.menu.addAction(self.resume_action)
        self.menu.addSeparator()

        self.clear_unpinned_action = self.menu.addAction(
            "Sabitlenenler hariç temizle…", lambda: self.clearHistory.emit(False)
        )
        self.clear_all_action = self.menu.addAction("Tümünü temizle…", lambda: self.clearHistory.emit(True))
        self.menu.addSeparator()
        self.install_action = self.menu.addAction("Güncelle", self.installUpdate.emit)
        self.install_action.setVisible(False)
        self.update_action = self.menu.addAction("Güncellemeleri denetle…", self.checkUpdates.emit)
        self.menu.addAction("Ayarlar…", self.showSettings.emit)
        self.menu.addSeparator()
        self.menu.addAction("Çıkış", self.quit.emit)

        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._on_activated)
        self.update_state(paused=False, paused_until=None, hotkey_label="", count=0, unpinned=0)

    def show(self) -> None:
        self.tray.show()

    def hide(self) -> None:
        self.tray.hide()

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        # macOS'ta menü çubuğu simgesine tıklamak menüyü açar (platform alışkanlığı).
        if self.os_name != MACOS and reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.showHistory.emit()

    def update_state(
        self, paused: bool, paused_until: Optional[float], hotkey_label: str, count: int, unpinned: int
    ) -> None:
        self.clear_unpinned_action.setEnabled(unpinned > 0)
        self.clear_all_action.setEnabled(count > 0)
        self.tray.setIcon(app_icon(paused=paused, template=self.os_name == MACOS))
        self.show_action.setText(f"Geçmişi göster\t{hotkey_label}" if hotkey_label else "Geçmişi göster")
        if paused and paused_until:
            status = f"Duraklatıldı ({datetime.fromtimestamp(paused_until):%H:%M}'e kadar)"
        elif paused:
            status = "Takip duraklatıldı"
        else:
            status = f"Takip ediliyor · {count} kayıt"
        self.status_action.setText(status)
        self.pause_menu.menuAction().setVisible(not paused)
        self.resume_action.setVisible(paused)
        self.tray.setToolTip(f"{APP_DISPLAY_NAME} — {status}")

    def set_update_available(self, version: Optional[str]) -> None:
        """Kendiliğinden kurulamayan bir güncelleme varsa menüde "Güncelle (vX)" gösterir."""
        self.install_action.setVisible(bool(version))
        if version:
            self.install_action.setText(f"Güncelle (v{version})")

    def notify(self, title: str, message: str, warning: bool = False) -> None:
        icon = QSystemTrayIcon.MessageIcon.Warning if warning else QSystemTrayIcon.MessageIcon.Information
        self.tray.showMessage(title, message, icon, 6000)
