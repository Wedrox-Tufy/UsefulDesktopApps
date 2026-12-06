"""Uygulama denetleyicisinin uçtan uca davranışı (sahte platform arka uçlarıyla)."""

import pytest
from PySide6.QtCore import Qt

from clipboard_manager.app import AppController
from clipboard_manager.core.hotkey import Hotkey
from clipboard_manager.core.models import SourceApp
from clipboard_manager.core.paths import AppPaths
from clipboard_manager.storage.crypto import MemoryKeyStore

from ..fakes import fake_services


@pytest.fixture
def key_store():
    return MemoryKeyStore()


@pytest.fixture
def make_app(qtbot, tmp_path, key_store):
    created = []

    def factory(os_name="windows"):
        services = fake_services(os_name)
        app = AppController(services, AppPaths(tmp_path), key_store, MemoryKeyStore(), show_tray=False)
        app.start()
        qtbot.addWidget(app.popup)
        created.append(app)
        return app

    yield factory
    for app in created:
        app.shutdown()


def copy(app, text, source=None):
    app.services.clipboard.copy(text, source)
    app.monitor.tick()


def test_hotkey_registered_on_start(make_app):
    app = make_app()
    assert app.services.hotkeys.current == Hotkey.parse("ctrl+shift+v")
    assert app.hotkey_error is None
    assert app.paths.settings_file.exists()  # ilk çalıştırmada ayarlar kaydedilir


def test_macos_default_hotkey(make_app):
    app = make_app("macos")
    assert app.services.hotkeys.current == Hotkey.parse("ctrl+super+v")
    assert app.hotkey_label() == "⌃⌘V"


def test_full_copy_open_select_paste_cycle(qtbot, make_app):
    app = make_app()
    copy(app, "birinci", SourceApp("chrome.exe", "Chrome"))
    copy(app, "ikinci")
    assert [e.content.text for e in app.history.entries] == ["ikinci", "birinci"]

    app.services.hotkeys.press()  # kısayol başka iş parçacığından gelebilir; sinyal kuyruğa alınır
    qtbot.waitUntil(app.popup.isVisible)
    assert app.popup.model.rowCount() == 2

    qtbot.keyClick(app.popup.search, Qt.Key.Key_Down)
    qtbot.keyClick(app.popup.search, Qt.Key.Key_Return)
    assert not app.popup.isVisible()
    assert app.services.clipboard.writes[-1].text == "birinci"
    assert app.services.focus.restored == ["editor-window"]
    qtbot.waitUntil(lambda: app.services.paste.count == 1, timeout=2000)
    assert app.history.entries[0].content.text == "birinci"


def test_hotkey_toggles_popup(qtbot, make_app):
    app = make_app()
    app.toggle_popup()
    assert app.popup.isVisible()
    app.toggle_popup()
    assert not app.popup.isVisible()
    assert app.services.focus.restored == ["editor-window"]


def test_history_survives_restart(make_app):
    app = make_app()
    copy(app, "kalıcı")
    entry = app.history.entries[0]
    app.toggle_pin(entry.id)
    app.shutdown()

    again = make_app()
    assert [e.content.text for e in again.history.entries] == ["kalıcı"]
    assert again.history.entries[0].pinned


def test_open_popup_updates_live(qtbot, make_app):
    app = make_app()
    app.toggle_popup()
    copy(app, "canlı")
    assert app.popup.model.rowCount() == 1
    app.history.delete(app.history.entries[0].id)
    assert app.popup.model.rowCount() == 0


def test_conflicting_hotkey_is_rejected_and_old_one_kept(make_app):
    app = make_app()
    app.services.hotkeys.taken.add(Hotkey.parse("ctrl+alt+v"))
    new = app.settings.__class__(**{**app.settings.__dict__, "hotkey": "ctrl+alt+v"})
    error = app.apply_settings(new)
    assert error and "başka bir uygulama" in error
    assert app.settings.hotkey == "ctrl+shift+v"
    assert app.services.hotkeys.current == Hotkey.parse("ctrl+shift+v")


def test_reserved_hotkey_is_rejected(make_app):
    app = make_app()
    new = app.settings.__class__(**{**app.settings.__dict__, "hotkey": "super+v"})
    assert app.apply_settings(new)
    assert app.services.hotkeys.current == Hotkey.parse("ctrl+shift+v")


def test_conflict_on_startup_is_reported(qtbot, tmp_path, key_store):
    services = fake_services()
    services.hotkeys.taken.add(Hotkey.parse("ctrl+shift+v"))
    app = AppController(services, AppPaths(tmp_path), key_store, MemoryKeyStore(), show_tray=False)
    app.start()
    try:
        assert app.hotkey_error and "Ctrl+Shift+V" in app.hotkey_error
    finally:
        app.shutdown()


def test_apply_settings_updates_everything(make_app):
    app = make_app()
    for i in range(30):
        copy(app, f"kayıt {i}")
    s = app.settings.__class__(**{**app.settings.__dict__})
    s.hotkey = "ctrl+alt+h"
    s.max_entries = 10
    s.launch_at_login = True
    s.theme = "dark"
    assert app.apply_settings(s) is None
    assert app.services.hotkeys.current == Hotkey.parse("ctrl+alt+h")
    assert len(app.history) == 10
    assert app.services.autostart.enabled
    assert app.settings_store.load().theme == "dark"


def test_pause_and_resume(make_app):
    app = make_app()
    app.set_paused(True)
    copy(app, "görünmemeli")
    assert len(app.history) == 0
    assert app.settings_store.load().tracking_paused
    app.set_paused(False)
    copy(app, "görünmeli")
    assert [e.content.text for e in app.history.entries] == ["görünmeli"]

    app.pause_for(600)
    assert app.policy.paused and app.pause_timer.isActive()
    app.set_paused(False)
    assert not app.policy.paused


def test_clear_history(make_app):
    app = make_app()
    copy(app, "a")
    copy(app, "b")
    app.toggle_pin(app.history.entries[0].id)
    app.clear_history(include_pinned=False)
    assert [e.content.text for e in app.history.entries] == ["b"]
    app.clear_history(include_pinned=True)
    assert len(app.history) == 0
    assert app.repository.count() == 0


def test_settings_dialog_suspends_hotkey_while_recording(qtbot, make_app):
    app = make_app()
    app.show_settings()
    dialog = app.settings_dialog
    qtbot.addWidget(dialog)
    dialog.hotkeyRecording.emit(True)
    assert app.services.hotkeys.current is None
    dialog.hotkeyRecording.emit(False)
    assert app.services.hotkeys.current == Hotkey.parse("ctrl+shift+v")


def test_missing_paste_permission_prompts(qtbot, make_app, monkeypatch):
    app = make_app("macos")
    app.services.permissions.granted = False
    asked = []
    monkeypatch.setattr(app, "_ask_paste_permission", lambda: asked.append(True))
    copy(app, "x")
    app.toggle_popup()
    app.paste_entry(app.history.entries[0].id)
    assert asked == [True]
    assert app.services.clipboard.writes[-1].text == "x"
    assert app.services.paste.count == 0


def test_autostart_enabled_by_installer_is_adopted(tmp_path, key_store, qtbot):
    services = fake_services()
    services.autostart.enabled = True  # ör. kurulumda "Windows ile başlat" seçildi
    app = AppController(services, AppPaths(tmp_path), key_store, MemoryKeyStore(), show_tray=False)
    app.start()
    try:
        assert app.settings.launch_at_login
        assert app.settings_store.load().launch_at_login
    finally:
        app.shutdown()


def test_autostart_rewritten_when_missing(tmp_path, key_store, qtbot):
    from clipboard_manager.core.settings import Settings, SettingsStore

    s = Settings.defaults("windows")
    s.launch_at_login = True
    SettingsStore(tmp_path / "settings.json", "windows").save(s)
    services = fake_services()
    app = AppController(services, AppPaths(tmp_path), key_store, MemoryKeyStore(), show_tray=False)
    app.start()
    try:
        assert services.autostart.enabled
    finally:
        app.shutdown()


def test_popup_clear_keeps_pinned(qtbot, make_app):
    app = make_app()
    for t in ("a", "b", "c"):
        copy(app, t)
    app.toggle_pin(app.history.entries[1].id)  # "b"
    app.toggle_popup()
    app.popup.request_clear_unpinned()
    app.popup.request_clear_unpinned()
    assert [e.content.text for e in app.history.entries] == ["b"]
    assert app.popup.model.rowCount() == 1
    assert app.repository.count() == 1
    assert not app.tray.clear_unpinned_action.isEnabled()
    assert app.tray.clear_all_action.isEnabled()


def test_tray_clear_actions(make_app, monkeypatch):
    import clipboard_manager.app as app_module

    app = make_app()
    copy(app, "a")
    copy(app, "b")
    app.toggle_pin(app.history.entries[0].id)
    asked = []

    def confirm(parent, include_pinned, count=None):
        asked.append((include_pinned, count))
        return True

    monkeypatch.setattr(app_module, "confirm_clear_history", confirm)
    app.tray.clearHistory.emit(False)
    assert asked == [(False, 1)]
    assert [e.content.text for e in app.history.entries] == ["b"]
    app.tray.clearHistory.emit(False)  # silinecek kayıt yok: soru sorulmaz
    assert len(asked) == 1
    app.tray.clearHistory.emit(True)
    assert asked[-1] == (True, 1) and len(app.history) == 0


def test_capacity_limit_25_on_start_and_live(tmp_path, key_store, qtbot):
    from clipboard_manager.core.settings import Settings, SettingsStore

    # Eski sürümden kalan 500'lük ayar ve 30 kayıtlık geçmiş.
    services = fake_services()
    app = AppController(services, AppPaths(tmp_path), key_store, MemoryKeyStore(), show_tray=False)
    app.start()
    app.history.configure(max_entries=1000, retention_days=0)
    for i in range(30):
        copy(app, f"kayıt {i}")
    app.shutdown()
    s = Settings.defaults("windows")
    s.max_entries = 500
    SettingsStore(tmp_path / "settings.json", "windows").save(s)

    app = AppController(fake_services(), AppPaths(tmp_path), key_store, MemoryKeyStore(), show_tray=False)
    app.start()
    try:
        assert app.settings.max_entries == 25
        assert len(app.history) == 25
        assert app.history.entries[-1].content.text == "kayıt 5"  # en eski 5 kayıt silindi
        copy(app, "yeni")
        assert len(app.history) == 25 and app.repository.count() == 25
        assert app.history.entries[-1].content.text == "kayıt 6"
    finally:
        app.shutdown()


def _app_with_lost_key(tmp_path, key_store, monkeypatch, answers):
    """Geçmişi olan bir veri klasörünü, anahtarı kaybolmuş (yeni, boş anahtar depoları) olarak açar."""
    first = AppController(fake_services(), AppPaths(tmp_path), key_store, MemoryKeyStore(), show_tray=False)
    first.start()
    copy(first, "eski kayıt")
    first.shutdown()
    asked = []

    def ask(self):
        asked.append(True)
        return answers.pop(0)

    monkeypatch.setattr(AppController, "_ask_missing_key", ask)
    return AppController(fake_services(), AppPaths(tmp_path), MemoryKeyStore(), MemoryKeyStore(), show_tray=False), asked


def test_missing_key_with_existing_db_does_not_create_new_key(tmp_path, key_store, monkeypatch, qtbot):
    from clipboard_manager.app import StartupCancelled

    app, asked = _app_with_lost_key(tmp_path, key_store, monkeypatch, ["quit"])
    before = (tmp_path / "history.db").read_bytes()
    with pytest.raises(StartupCancelled):
        app.start()
    assert asked == [True]
    assert app._key_store.get() is None and app._fallback_key_store.get() is None
    assert (tmp_path / "history.db").read_bytes() == before  # dokunulmadı


def test_new_history_moves_old_db_aside(tmp_path, key_store, monkeypatch, qtbot):
    app, asked = _app_with_lost_key(tmp_path, key_store, monkeypatch, ["new"])
    app.start()
    try:
        aside = list(tmp_path.glob("history-unreadable-*.db"))
        assert len(aside) == 1 and aside[0].stat().st_size > 0
        assert len(app.history) == 0 and app._key_store.get() is not None
    finally:
        app.shutdown()
    # eski dosya hâlâ eski anahtarla okunabilir
    import sqlite3

    assert sqlite3.connect(aside[0]).execute("SELECT count(*) FROM entries").fetchone()[0] == 1


def test_retry_succeeds_when_key_reappears(tmp_path, key_store, monkeypatch, qtbot):
    app, asked = _app_with_lost_key(tmp_path, key_store, monkeypatch, ["retry"])
    original = AppController._ask_missing_key

    def ask_and_restore(self):
        self._key_store.set(key_store.get())  # ör. kullanıcı anahtar zinciri iznini verdi
        return original(self)

    monkeypatch.setattr(AppController, "_ask_missing_key", ask_and_restore)
    app.start()
    try:
        assert [e.content.text for e in app.history.entries] == ["eski kayıt"]
    finally:
        app.shutdown()


def test_fresh_install_still_creates_key(tmp_path, monkeypatch, qtbot):
    monkeypatch.setattr(AppController, "_ask_missing_key", lambda self: pytest.fail("sorulmamalı"))
    primary = MemoryKeyStore()
    app = AppController(fake_services(), AppPaths(tmp_path), primary, MemoryKeyStore(), show_tray=False)
    app.start()
    try:
        assert primary.get() is not None
    finally:
        app.shutdown()
