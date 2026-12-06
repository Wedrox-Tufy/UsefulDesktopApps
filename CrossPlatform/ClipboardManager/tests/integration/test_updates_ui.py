"""ClipboardManager otomatik güncelleme arayüzü (sahte güncelleyiciyle)."""

from pathlib import Path

import pytest

import clipboard_manager.app as app_module
from clipboard_manager.app import AppController
from clipboard_manager.core.paths import AppPaths
from clipboard_manager.core.settings import Settings
from clipboard_manager.storage.crypto import MemoryKeyStore
from clipboard_manager.ui.settings_dialog import SettingsDialog
from clipboard_manager.updater import Manifest, UpdateError, UpdateEvent

from ..fakes import fake_services

MANIFEST = Manifest("clipboard-manager", "0.2.0", "https://example.invalid/releases/0.2.0", {})


class FakeUpdater:
    def __init__(self, on_event, notice=""):
        self.on_event = on_event
        self.asset_kind = "windows-installer"
        self.checks = []
        self.installed = []
        self.notice = notice

    def check(self, manual=False):
        self.checks.append(manual)

    def take_notice(self):
        notice, self.notice = self.notice, ""
        return notice

    def mark_installed(self, version):
        self.installed.append(version)

    def emit(self, kind, **kw):
        self.on_event(UpdateEvent(kind, **kw))


@pytest.fixture
def make_app(qtbot, tmp_path, monkeypatch):
    created = []
    monkeypatch.setattr(app_module, "UPDATE_RETRY_MS", 20)

    def factory(notice="", installer_error=None, settings=None):
        holder = {}
        installs = []

        def updater_factory(on_event):
            holder["u"] = FakeUpdater(on_event, notice)
            return holder["u"]

        def installer(kind, file):
            if installer_error:
                raise installer_error
            installs.append((kind, file))

        if settings is not None:
            from clipboard_manager.core.settings import SettingsStore

            SettingsStore(tmp_path / "settings.json", "windows").save(settings)
        app = AppController(fake_services(), AppPaths(tmp_path), MemoryKeyStore(), MemoryKeyStore(),
                            show_tray=False, updater_factory=updater_factory, update_installer=installer)
        notes = []
        monkeypatch.setattr(app, "_quit_for_update", lambda: notes.append("quit"))
        app.start()
        monkeypatch.setattr(app.tray, "notify", lambda title, msg, warning=False: notes.append(msg))
        qtbot.addWidget(app.popup)
        created.append(app)
        return app, holder["u"], installs, notes

    yield factory
    for app in created:
        app.shutdown()


def test_auto_update_setting_roundtrip_and_dialog(qtbot):
    assert Settings.defaults("windows").auto_update is True
    assert Settings.from_dict({"auto_update": False}, "windows").auto_update is False
    assert Settings.from_dict({"auto_update": "hayır"}, "windows").auto_update is True
    d = SettingsDialog(Settings.defaults("windows"), "windows", lambda s: None, known_sources=[])
    qtbot.addWidget(d)
    assert d.update_check.isChecked()
    d.update_check.setChecked(False)
    assert d.collect().auto_update is False


def test_disabled_setting_never_checks(make_app):
    s = Settings.defaults("windows")
    s.auto_update = False
    app, up, _, notes = make_app(settings=s)
    app.check_for_updates(manual=False)
    assert up.checks == []
    app.check_for_updates(manual=True)  # elle denetleme her zaman çalışır
    assert up.checks == [True]


def test_automatic_check_runs_when_enabled(make_app):
    app, up, _, _ = make_app()
    app.check_for_updates(manual=False)
    assert up.checks == [False]
    assert app.update_timer.isActive()


def test_ready_applies_when_popup_closed(make_app, tmp_path):
    app, up, installs, notes = make_app()
    up.emit("ready", manifest=MANIFEST, file=tmp_path / "setup.exe")
    assert installs == [("windows-installer", tmp_path / "setup.exe")]
    assert up.installed == ["0.2.0"] and notes[-1] == "quit"


def test_ready_waits_for_popup_close(qtbot, make_app, tmp_path):
    app, up, installs, notes = make_app()
    app.toggle_popup()
    assert app.popup.isVisible()
    up.emit("ready", manifest=MANIFEST, file=tmp_path / "setup.exe")
    qtbot.wait(100)
    assert installs == []  # geçmiş penceresi açıkken kurulmaz
    app.popup.dismiss()
    qtbot.waitUntil(lambda: bool(installs), timeout=2000)
    assert notes[-1] == "quit"


def test_installer_failure_falls_back_to_manual(make_app, tmp_path):
    app, up, installs, notes = make_app(installer_error=UpdateError("Yeni sürüm yerine konamadı"))
    up.emit("ready", manifest=MANIFEST, file=tmp_path / "setup.exe")
    assert "quit" not in notes
    assert any("yerine konamadı" in n for n in notes)
    assert app.tray.install_action.isVisible() and "0.2.0" in app.tray.install_action.text()


def test_manual_event_shows_install_action_and_opens_release(make_app, monkeypatch):
    app, up, _, notes = make_app()
    opened = []
    monkeypatch.setattr(app_module.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    assert not app.tray.install_action.isVisible()
    up.emit("manual", manifest=MANIFEST, message=MANIFEST.notes_url)
    assert app.tray.install_action.isVisible() and app.tray.install_action.text() == "Güncelle (v0.2.0)"
    assert len(notes) == 1  # bir kez bildirilir
    up.emit("manual", manifest=MANIFEST, message=MANIFEST.notes_url)
    assert len(notes) == 1
    app.tray.install_action.trigger()
    assert opened == [MANIFEST.notes_url]


def test_notice_after_update_shown_once(qtbot, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(app_module.TrayController, "notify", lambda self, t, m, warning=False: shown.append(m))
    app = AppController(fake_services(), AppPaths(tmp_path), MemoryKeyStore(), MemoryKeyStore(), show_tray=False,
                        updater_factory=lambda on_event: FakeUpdater(on_event, notice="0.2.0"),
                        update_installer=lambda kind, file: None)
    app.start()
    try:
        assert any("0.2.0 sürümüne güncellendi" in m for m in shown)
    finally:
        app.shutdown()


def test_manual_check_reports_up_to_date(make_app):
    app, up, _, notes = make_app()
    app.check_for_updates(manual=True)
    up.emit("checking")
    up.emit("up_to_date", manifest=MANIFEST)
    assert notes and "güncel" in notes[-1]


def test_automatic_errors_are_silent(make_app):
    app, up, _, notes = make_app()
    app.check_for_updates(manual=False)
    up.emit("error", message="Güncelleme sunucusuna ulaşılamadı.")
    assert notes == []
    app.check_for_updates(manual=True)
    up.emit("error", message="Güncelleme sunucusuna ulaşılamadı.")
    assert notes == ["Güncelleme sunucusuna ulaşılamadı."]


def test_tray_check_action_triggers_manual_check(make_app):
    app, up, _, _ = make_app()
    app.tray.update_action.trigger()
    assert up.checks == [True]


def test_no_updater_when_not_frozen(qtbot, tmp_path):
    app = AppController(fake_services(), AppPaths(tmp_path), MemoryKeyStore(), MemoryKeyStore(), show_tray=False)
    app.start()
    try:
        assert app.updater is None  # testler paketlenmiş değil (sys.frozen yok)
        app.check_for_updates(manual=False)
    finally:
        app.shutdown()
    assert Path(tmp_path / "update-state.json").exists() is False


def test_ready_waits_for_settings_dialog_close(qtbot, make_app, tmp_path):
    # Ayarlar penceresi açıkken kurulup kapanmak kullanıcının kaydedilmemiş değişikliklerini kaybettirir.
    app, up, installs, notes = make_app()
    app.show_settings()
    assert app.settings_dialog.isVisible()
    up.emit("ready", manifest=MANIFEST, file=tmp_path / "setup.exe")
    qtbot.wait(100)
    assert installs == []
    app.settings_dialog.reject()
    qtbot.waitUntil(lambda: bool(installs), timeout=2000)
    assert notes[-1] == "quit"
