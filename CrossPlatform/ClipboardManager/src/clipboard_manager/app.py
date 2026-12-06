"""Uygulamanın bileşim kökü: tüm katmanları oluşturur ve birbirine bağlar."""

from __future__ import annotations

import argparse
import logging
import os
import sqlite3
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable, Optional, Sequence

from PySide6.QtCore import QLibraryInfo, QObject, Qt, QTimer, QTranslator, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from . import APP_DISPLAY_NAME, APP_NAME, BUNDLE_ID, __version__, updater
from .core.history import HistoryService
from .core.hotkey import Hotkey, check_hotkey, has_errors
from .core.osinfo import current_os
from .core.paths import AppPaths
from .core.privacy import CapturePolicy
from .core.settings import Settings, SettingsStore
from .platform import create_platform_services
from .platform.base import HotkeyConflictError, HotkeyError, PlatformServices
from .services.monitor import DEFAULT_INTERVAL_MS, ClipboardMonitor
from .services.paste import PasteController, PasteResult
from .storage.crypto import (
    Cipher,
    FileKeyStore,
    KeyringKeyStore,
    KeyStore,
    MissingKeyError,
    load_or_create_master_key,
)
from .storage.sqlite_repository import SqliteHistoryRepository
from .ui.icons import app_icon
from .ui.popup import HistoryPopup
from .ui.settings_dialog import SettingsDialog, confirm_clear_history
from .ui.single_instance import SingleInstance
from .ui.theme import apply_app_theme, palette_for
from .ui.tray import TrayController

log = logging.getLogger(__name__)

LIMITS_INTERVAL_MS = 60 * 60 * 1000


UPDATE_SLUG = "clipboard-manager"
UPDATE_FIRST_CHECK_MS = 60_000
UPDATE_TIMER_MS = 60 * 60 * 1000  # saatlik; 24 saat kuralını güncelleyicinin durum dosyası uygular
UPDATE_RETRY_MS = 2000  # geçmiş penceresi açıkken kurulumu erteleme aralığı


def install_update(kind: str, file: Path) -> None:
    """İndirilmiş güncellemeyi kurulum türüne göre başlatır; ardından uygulama kapanmalıdır."""
    if kind == "windows-installer":
        updater.apply_inno(file, relaunch=True)
    elif kind == "macos-app":
        bundle = updater.app_bundle_of(Path(sys.executable))
        if bundle is None:
            raise updater.UpdateError("Uygulama paketi bulunamadı")
        updater.apply_macos_app(file, bundle, BUNDLE_ID, True, os.getpid())
    else:
        raise updater.UpdateError("Bu kurulum kendini güncelleyemiyor")


class StartupCancelled(Exception):
    """Kullanıcı açılışta uygulamayı kapatmayı seçti (ör. geçmiş anahtarına erişilemedi)."""


def database_has_entries(path: Path) -> bool:
    """Veritabanında (çözmeden) en az bir kayıt var mı? Okunamazsa dolu sayılır."""
    if not path.exists() or path.stat().st_size == 0:
        return False
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            return conn.execute("SELECT EXISTS(SELECT 1 FROM entries)").fetchone()[0] == 1
        finally:
            conn.close()
    except sqlite3.Error:
        return True


class AppController(QObject):
    # Kısayol arka ucu geri çağırmayı başka bir iş parçacığından yapabilir; sinyal, çağrıyı
    # güvenle Qt ana iş parçacığına taşır.
    hotkeyPressed = Signal()
    updateEvent = Signal(object)  # updater.UpdateEvent; güncelleyici iş parçacığından kuyrukla gelir

    def __init__(
        self,
        services: PlatformServices,
        paths: AppPaths,
        key_store: Optional[KeyStore] = None,
        fallback_key_store: Optional[KeyStore] = None,
        show_tray: bool = True,
        updater_factory: Optional[Callable[[Callable], object]] = None,
        update_installer: Callable[[str, Path], None] = install_update,
    ):
        super().__init__()
        self.services = services
        self.os_name = services.os_name
        self.paths = paths
        self._key_store = key_store or KeyringKeyStore(BUNDLE_ID)
        self._fallback_key_store = fallback_key_store or FileKeyStore(paths.fallback_key_file)
        self._show_tray = show_tray
        self.settings_dialog: Optional[SettingsDialog] = None
        self.hotkey_error: Optional[str] = None
        self._updater_factory = updater_factory
        self._update_installer = update_installer
        self.updater = None
        self._manual_check = False
        self._manual_notified: Optional[str] = None
        self._pending_update = None

    # ------------------------------------------------------------------ #
    # Başlatma / kapatma
    # ------------------------------------------------------------------ #
    def start(self) -> None:
        self.paths.data_dir.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            os.chmod(self.paths.data_dir, 0o700)  # geçmiş yalnızca kullanıcıya açık
        self.settings_store = SettingsStore(self.paths.settings_file, self.os_name)
        first_run = not self.paths.settings_file.exists()
        self.settings = self.settings_store.load()

        key, store_name = self._load_key()
        log.info("Şifreleme anahtarı deposu: %s", store_name)
        self.cipher = Cipher(key)
        self.repository = SqliteHistoryRepository(self.paths.database_file, self.cipher)
        self.history = HistoryService(
            self.repository, self.cipher.digest,
            max_entries=self.settings.max_entries, retention_days=self.settings.retention_days,
        )
        self.history.load()

        self.policy = CapturePolicy(lambda: self.settings)
        self.monitor = ClipboardMonitor(self.services.clipboard, self.history, self.policy)
        self.monitor.prime()
        self.paste_controller = PasteController(
            self.services, self.history, lambda: self.settings,
            scheduler=lambda ms, fn: QTimer.singleShot(ms, fn),
            on_own_write=self.monitor.mark_own_write,
        )

        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(DEFAULT_INTERVAL_MS)
        self.poll_timer.timeout.connect(self.monitor.tick)
        self.poll_timer.start()

        self.limits_timer = QTimer(self)
        self.limits_timer.setInterval(LIMITS_INTERVAL_MS)
        self.limits_timer.timeout.connect(self.history.enforce_limits)
        self.limits_timer.start()

        self.pause_timer = QTimer(self)
        self.pause_timer.setSingleShot(True)
        self.pause_timer.timeout.connect(self._refresh_status)

        apply_app_theme(self.settings.theme)
        self.popup = HistoryPopup(self.os_name)
        self.popup.apply_palette(palette_for(self.settings.theme))
        self.popup.pasteRequested.connect(self.paste_entry)
        self.popup.pinToggled.connect(self.toggle_pin)
        self.popup.deleteRequested.connect(self.history.delete)
        self.popup.dismissed.connect(self.paste_controller.cancel)
        self.popup.settingsRequested.connect(self.show_settings)
        self.popup.clearUnpinnedRequested.connect(lambda: self.clear_history(include_pinned=False))
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._on_system_scheme_changed)

        self.tray = TrayController(self.os_name, self)
        self.tray.showHistory.connect(self.toggle_popup)
        self.tray.showSettings.connect(self.show_settings)
        self.tray.clearHistory.connect(self.clear_history_interactive)
        self.tray.pauseFor.connect(self.pause_for)
        self.tray.pauseIndefinitely.connect(lambda: self.set_paused(True))
        self.tray.resume.connect(lambda: self.set_paused(False))
        self.tray.quit.connect(QApplication.quit)
        self.tray.checkUpdates.connect(lambda: self.check_for_updates(manual=True))
        self.tray.installUpdate.connect(self.open_release_page)
        self.tray.tray.messageClicked.connect(self._on_message_clicked)
        if self._show_tray:
            self.tray.show()

        self.history.subscribe(self._on_history_changed)
        self.hotkeyPressed.connect(self.toggle_popup, Qt.ConnectionType.QueuedConnection)
        self.hotkey_error = self.register_hotkey(self.settings.hotkey)
        self._sync_autostart()
        self._refresh_status()
        self._init_updater()

        if self.hotkey_error:
            self.tray.notify("Kısayol kaydedilemedi", self.hotkey_error + "\nAyarlar için tıklayın.", warning=True)
        elif first_run:
            self.settings_store.save(self.settings)
            self.tray.notify(
                APP_DISPLAY_NAME,
                f"Arka planda çalışıyor. Geçmişi açmak için {self.hotkey_label()} tuşlarına basın.",
            )

    # ------------------------------------------------------------------ #
    # Otomatik güncelleme
    # ------------------------------------------------------------------ #
    def _init_updater(self) -> None:
        self.update_timer = QTimer(self)
        self.update_timer.setInterval(UPDATE_TIMER_MS)
        self.update_timer.timeout.connect(lambda: self.check_for_updates(manual=False))
        self.updateEvent.connect(self._on_update_event, Qt.ConnectionType.AutoConnection)
        factory = self._updater_factory
        if factory is None:
            if updater.updates_disabled():
                return
            kind = updater.install_kind(Path(sys.executable))
            factory = lambda on_event: updater.Updater(  # noqa: E731
                UPDATE_SLUG, __version__, self.paths.data_dir, kind, on_event)
        self.updater = factory(self.updateEvent.emit)
        version = self.updater.take_notice()
        if version:
            self.tray.notify(APP_DISPLAY_NAME, f"{APP_DISPLAY_NAME} v{version} sürümüne güncellendi.")
        self.update_timer.start()
        if updater.smoke_mode():
            QTimer.singleShot(0, lambda: self.check_for_updates(manual=True))
        else:
            QTimer.singleShot(UPDATE_FIRST_CHECK_MS, lambda: self.check_for_updates(manual=False))

    def check_for_updates(self, manual: bool) -> None:
        if self.updater is None:
            if manual:
                self.tray.notify(APP_DISPLAY_NAME, "Otomatik güncelleme yalnızca kurulu uygulamada çalışır.")
            return
        if not manual and not self.settings.auto_update:
            return
        self._manual_check = self._manual_check or manual
        self.updater.check(manual)

    def _on_update_event(self, event: "updater.UpdateEvent") -> None:
        manual = self._manual_check
        if event.kind in ("up_to_date", "error", "ready", "manual"):
            self._manual_check = False
        version = event.manifest.version if event.manifest else ""
        if event.kind == "up_to_date" and manual:
            self.tray.notify(APP_DISPLAY_NAME, f"{APP_DISPLAY_NAME} güncel (v{__version__}).")
        elif event.kind == "downloading" and manual:
            self.tray.notify(APP_DISPLAY_NAME, f"v{version} indiriliyor…")
        elif event.kind == "error":
            log.warning("Güncelleme denetlenemedi: %s", event.message)
            if manual:
                self.tray.notify(APP_DISPLAY_NAME, event.message, warning=True)
        elif event.kind == "manual":
            self._offer_manual_update(event.manifest)
        elif event.kind == "ready":
            self._pending_update = event
            self._apply_update_when_idle()

    def _offer_manual_update(self, manifest, reason: str = "") -> None:
        self._release_url = manifest.notes_url
        self.tray.set_update_available(manifest.version)
        if self._manual_notified != manifest.version or reason:
            self._manual_notified = manifest.version
            text = reason or (f"{APP_DISPLAY_NAME} v{manifest.version} yayınlandı. "
                              "İndirmek için menüden “Güncelle”yi seçin.")
            self.tray.notify(APP_DISPLAY_NAME, text, warning=bool(reason))

    def open_release_page(self) -> None:
        url = getattr(self, "_release_url", "")
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def _apply_update_when_idle(self) -> None:
        event = self._pending_update
        if event is None:
            return
        dialog_open = self.settings_dialog is not None and self.settings_dialog.isVisible()
        if self.popup.isVisible() or dialog_open or QApplication.activeModalWidget() is not None:
            # Kullanıcı geçmiş/ayarlar penceresini ya da bir uyarıyı kullanıyor: kapanınca kur.
            QTimer.singleShot(UPDATE_RETRY_MS, self._apply_update_when_idle)
            return
        self._pending_update = None
        try:
            self.updater.mark_installed(event.manifest.version)
            self._update_installer(self.updater.asset_kind, event.file)
        except (updater.UpdateError, OSError) as exc:
            log.warning("Güncelleme kurulamadı: %s", exc)
            self._offer_manual_update(event.manifest, f"Güncelleme kurulamadı: {exc}")
            return
        log.info("v%s kuruluyor; uygulama kapanıyor.", event.manifest.version)
        self._quit_for_update()

    def _quit_for_update(self) -> None:
        self.shutdown()
        QApplication.quit()

    def _load_key(self) -> tuple[bytes, str]:
        """Geçmiş varken anahtar okunamazsa yeni anahtar üretmez; kullanıcıya sorar (geçmiş silinmez)."""
        has_history = database_has_entries(self.paths.database_file)
        while True:
            try:
                return load_or_create_master_key(self._key_store, self._fallback_key_store,
                                                 allow_create=not has_history)
            except MissingKeyError:
                log.warning("Geçmiş şifreleme anahtarına erişilemedi.")
                choice = self._ask_missing_key()
                if choice == "retry":
                    continue
                if choice == "new":
                    self._move_unreadable_database()
                    has_history = False
                    continue
                raise StartupCancelled() from None

    def _move_unreadable_database(self) -> None:
        db = self.paths.database_file
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = db.with_name(f"{db.stem}-unreadable-{stamp}{db.suffix}")
        for suffix in ("", "-wal", "-shm"):
            src = Path(f"{db}{suffix}")
            if src.exists():
                os.replace(src, Path(f"{target}{suffix}"))
        log.warning("Okunamayan geçmiş kenara alındı: %s", target.name)

    def _ask_missing_key(self) -> str:
        """'retry' | 'new' | 'quit'."""
        box = QMessageBox()
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(APP_DISPLAY_NAME)
        box.setText("Geçmiş şifreleme anahtarına erişilemedi.")
        box.setInformativeText(
            "Kayıtlı pano geçmişin şifreli ve anahtarı okunamadı (ör. anahtar zinciri izni reddedildi). "
            "Tekrar deneyebilir ya da yeni bir geçmişle başlayabilirsin; eski geçmiş silinmez, "
            "veri klasöründe kenara alınır."
        )
        retry = box.addButton("Tekrar dene", QMessageBox.ButtonRole.AcceptRole)
        new = box.addButton("Yeni geçmiş başlat", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Çık", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(retry)
        box.exec()
        clicked = box.clickedButton()
        return "retry" if clicked is retry else "new" if clicked is new else "quit"

    def shutdown(self) -> None:
        if getattr(self, "_shut_down", False):
            return
        self._shut_down = True
        for timer in ("poll_timer", "limits_timer", "pause_timer", "update_timer"):
            if hasattr(self, timer):
                getattr(self, timer).stop()
        try:
            self.services.close()
        except Exception:
            log.exception("Platform servisleri kapatılamadı")
        if hasattr(self, "tray"):
            self.tray.hide()
        if hasattr(self, "repository"):
            self.repository.close()

    # ------------------------------------------------------------------ #
    # Kısayol
    # ------------------------------------------------------------------ #
    def hotkey_label(self) -> str:
        return Hotkey.parse(self.settings.hotkey).display(self.os_name)

    def register_hotkey(self, text: str) -> Optional[str]:
        """Kısayolu kaydeder; başarısızsa kullanıcıya gösterilecek hata metnini döndürür."""
        hotkey = Hotkey.parse(text)
        issues = check_hotkey(hotkey, self.os_name)
        if has_errors(issues):
            return " ".join(i.message for i in issues)
        label = hotkey.display(self.os_name)
        try:
            self.services.hotkeys.register(hotkey, self.hotkeyPressed.emit)
        except HotkeyConflictError:
            return f"{label} kısayolu başka bir uygulama tarafından kullanılıyor. Lütfen farklı bir kısayol seçin."
        except HotkeyError as exc:
            return f"{label} kısayolu kaydedilemedi: {exc}"
        log.info("Genel kısayol kaydedildi: %s", hotkey)
        return None

    def _suspend_hotkey(self, recording: bool) -> None:
        """Ayarlarda yeni kısayol kaydedilirken mevcut kısayol pencereyi açmasın."""
        if recording:
            self.services.hotkeys.unregister()
        else:
            self.hotkey_error = self.register_hotkey(self.settings.hotkey)

    # ------------------------------------------------------------------ #
    # Geçmiş penceresi
    # ------------------------------------------------------------------ #
    def toggle_popup(self) -> None:
        if self.popup.isVisible():
            self.popup.dismiss(restore_focus=True)
            return
        self.paste_controller.begin()
        self.popup.present(self.history.entries, QCursor.pos())
        if self.policy.paused:
            self.popup.show_status("Pano takibi duraklatıldı.")
        try:
            self.services.focus.activate_self(int(self.popup.winId()))
        except Exception:
            log.exception("Pencere öne getirilemedi")

    def paste_entry(self, entry_id: int) -> None:
        try:
            result = self.paste_controller.paste(entry_id, self.popup.hide_for_paste)
        except Exception:
            log.exception("Yapıştırma başarısız")
            self.popup.show_status("İçerik panoya yazılamadı. Lütfen tekrar deneyin.")
            return
        if result is PasteResult.NEEDS_PERMISSION:
            self._ask_paste_permission()

    def toggle_pin(self, entry_id: int) -> None:
        entry = self.history.get(entry_id)
        if entry is not None:
            self.history.set_pinned(entry_id, not entry.pinned)

    def _on_history_changed(self) -> None:
        if self.popup.isVisible():
            self.popup.set_entries(self.history.entries)
        self._refresh_status()

    def _ask_paste_permission(self) -> None:
        box = QMessageBox()
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Yapıştırma izni gerekli")
        box.setText("İçerik panoya kopyalandı.")
        box.setInformativeText(self.services.permissions.paste_permission_help)
        open_button = box.addButton("İzin ver…", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Daha sonra", QMessageBox.ButtonRole.RejectRole)
        self.services.focus.activate_self(int(box.winId()))
        box.exec()
        if box.clickedButton() is open_button:
            self.services.permissions.request_paste_permission()

    # ------------------------------------------------------------------ #
    # Duraklatma / temizleme
    # ------------------------------------------------------------------ #
    def pause_for(self, seconds: int) -> None:
        self.policy.pause_for(seconds)
        self.pause_timer.start(seconds * 1000 + 500)
        self._refresh_status()

    def set_paused(self, paused: bool) -> None:
        if not paused:
            self.policy.clear_timed_pause()
            self.pause_timer.stop()
        self.settings.tracking_paused = paused
        self.settings_store.save(self.settings)
        if self.settings_dialog is not None:
            self.settings_dialog.update_from(self.settings)
        self._refresh_status()

    def clear_history(self, include_pinned: bool) -> None:
        removed = self.history.clear(include_pinned=include_pinned)
        try:
            self.repository.compact()
        except Exception:
            log.exception("Veritabanı sıkıştırılamadı")
        log.info("Geçmiş temizlendi (%d kayıt)", removed)

    def clear_history_interactive(self, include_pinned: bool) -> None:
        count = len(self.history) if include_pinned else self.history.unpinned_count
        if count == 0:
            return
        if confirm_clear_history(None, include_pinned, count):
            self.clear_history(include_pinned)

    # ------------------------------------------------------------------ #
    # Ayarlar
    # ------------------------------------------------------------------ #
    def show_settings(self) -> None:
        if self.settings_dialog is None:
            sources = [e.source for e in self.history.entries if e.source is not None][:50]
            permission = self.services.permissions.can_paste()
            dialog = SettingsDialog(
                self.settings, self.os_name, self.apply_settings, sources, paste_permission=permission
            )
            dialog.setWindowIcon(app_icon())
            dialog.clearRequested.connect(self.clear_history)
            dialog.hotkeyRecording.connect(self._suspend_hotkey)
            dialog.permissionRequested.connect(self.services.permissions.request_paste_permission)
            dialog.finished.connect(self._on_settings_closed)
            if self.hotkey_error:
                dialog._show_error(self.hotkey_error)
            self.settings_dialog = dialog
        self.settings_dialog.show()
        self.settings_dialog.raise_()
        self.settings_dialog.activateWindow()
        try:
            self.services.focus.activate_self(int(self.settings_dialog.winId()))
        except Exception:
            log.exception("Ayarlar penceresi öne getirilemedi")

    def _on_settings_closed(self) -> None:
        if self.settings_dialog is not None:
            self.settings_dialog.deleteLater()
        self.settings_dialog = None

    def apply_settings(self, new: Settings) -> Optional[str]:
        old = self.settings
        if new.hotkey != old.hotkey or self.hotkey_error:
            error = self.register_hotkey(new.hotkey)
            if error:
                self.register_hotkey(old.hotkey)
                return error
            self.hotkey_error = None
        if new.launch_at_login != self.services.autostart.is_enabled():
            try:
                self.services.autostart.set_enabled(new.launch_at_login)
            except OSError as exc:
                return f"Otomatik başlatma ayarlanamadı: {exc}"

        self.settings = new
        self.settings_store.save(new)
        self.history.configure(new.max_entries, new.retention_days)
        if new.theme != old.theme:
            apply_app_theme(new.theme)
            self.popup.apply_palette(palette_for(new.theme))
        if not new.tracking_paused:
            self.policy.clear_timed_pause()
        self._refresh_status()
        return None

    def _sync_autostart(self) -> None:
        """Ayar ile sistemdeki otomatik başlatma kaydını eşitler.

        Kurulum programında "Windows ile başlat" seçildiyse kayıt vardır ve ayar ona uyarlanır.
        Uygulama taşındıysa kayıttaki yol güncellenir.
        """
        try:
            enabled = self.services.autostart.is_enabled()
            if enabled and not self.settings.launch_at_login:
                self.settings.launch_at_login = True
                self.settings_store.save(self.settings)
            elif self.settings.launch_at_login and not enabled:
                self.services.autostart.set_enabled(True)
        except OSError:
            log.exception("Otomatik başlatma güncellenemedi")

    # ------------------------------------------------------------------ #
    # Yardımcılar
    # ------------------------------------------------------------------ #
    def _refresh_status(self) -> None:
        self.tray.update_state(
            paused=self.policy.paused, paused_until=self.policy.paused_until,
            hotkey_label="" if self.hotkey_error else self.hotkey_label(), count=len(self.history),
            unpinned=self.history.unpinned_count,
        )

    def _on_system_scheme_changed(self, *_args) -> None:
        if self.settings.theme == "system":
            self.popup.apply_palette(palette_for("system"))

    def _on_message_clicked(self) -> None:
        if self.hotkey_error:
            self.show_settings()


# ---------------------------------------------------------------------- #
# Giriş noktası
# ---------------------------------------------------------------------- #
def launch_command() -> list[str]:
    """Oturum açılışında bu uygulamayı başlatacak komut."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    python = Path(sys.executable)
    if os.name == "nt" and python.name.lower() == "python.exe":
        pythonw = python.with_name("pythonw.exe")
        if pythonw.exists():
            python = pythonw
    src_dir = str(Path(__file__).resolve().parent.parent)
    code = f"import sys; sys.path.insert(0, {src_dir!r}); import clipboard_manager.app as a; sys.exit(a.main())"
    return [str(python), "-c", code]


def setup_logging(log_file: Path, debug: bool) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_file, maxBytes=512 * 1024, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    root.addHandler(handler)
    if debug:
        root.addHandler(logging.StreamHandler())


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog=APP_NAME, description=f"{APP_DISPLAY_NAME} {__version__}")
    parser.add_argument("--data-dir", help="Verilerin saklanacağı klasör (taşınabilir kullanım/test için)")
    parser.add_argument("--debug", action="store_true", help="Ayrıntılı günlük")
    parser.add_argument("--show", action="store_true", help="Açılışta geçmiş penceresini göster")
    parser.add_argument("--smoke-test", type=float, metavar="SN", help=argparse.SUPPRESS)
    args, qt_args = parser.parse_known_args(argv if argv is not None else sys.argv[1:])

    os_name = current_os()
    paths = AppPaths.resolve(APP_NAME, os_name, override=args.data_dir)
    setup_logging(paths.log_file, args.debug)
    log.info("%s %s başlatılıyor (%s)", APP_NAME, __version__, os_name)

    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)  # pencereler kapanınca uygulama arka planda sürer
    app.setWindowIcon(app_icon())
    # Arayüz Türkçe; Qt'nin standart metinleri (bağlam menüsü, iletişim kutusu düğmeleri) de öyle olsun.
    translator = QTranslator(app)
    if translator.load("qtbase_tr", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)

    instance = SingleInstance(APP_NAME)
    if not instance.acquire():
        log.info("Uygulama zaten çalışıyor; mevcut örnek uyarıldı.")
        return 0

    services = create_platform_services(launch_command(), os_name)
    services.prepare_app()
    controller = AppController(services, paths)
    try:
        controller.start()
    except StartupCancelled:
        log.info("Kullanıcı açılışta çıkmayı seçti.")
        return 0
    except Exception:
        log.exception("Uygulama başlatılamadı")
        QMessageBox.critical(None, APP_DISPLAY_NAME, "Uygulama başlatılamadı. Ayrıntılar günlük dosyasında:\n"
                             f"{paths.log_file}")
        return 1
    instance.activated.connect(controller.show_settings)
    if args.show:
        QTimer.singleShot(300, controller.toggle_popup)
    if args.smoke_test:
        # Paketlenmiş uygulamanın tüm bileşenleriyle açılabildiğini CI'da doğrulamak için.
        def finish() -> None:
            log.info("Duman testi başarılı: %d kayıt, kısayol hatası: %s", len(controller.history), controller.hotkey_error)
            print("SMOKE-TEST-OK", flush=True)
            app.quit()

        QTimer.singleShot(int(args.smoke_test * 1000), finish)
    try:
        return app.exec()
    finally:
        controller.shutdown()
        instance.release()
