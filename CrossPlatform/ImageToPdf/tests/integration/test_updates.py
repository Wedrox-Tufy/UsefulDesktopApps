"""ImageToPdf otomatik güncelleme: menü, ayar, kapanışta kurulum, birden çok pencere."""

import subprocess
import sys
import threading

import pytest
from PySide6.QtCore import QSettings

from image_to_pdf import update_controller as uc
from image_to_pdf.ui.main_window import MainWindow
from image_to_pdf.updater import Manifest, UpdateEvent

MANIFEST = Manifest("image-to-pdf", "0.2.0", "https://example.invalid/releases/0.2.0", {})


class FakeUpdater:
    def __init__(self, on_event):
        self.on_event = on_event
        self.asset_kind = "windows-installer"
        self.checks = []
        self.installed = []

    def check(self, manual=False):
        self.checks.append(manual)

    def take_notice(self):
        return ""

    def mark_installed(self, version):
        self.installed.append(version)

    def emit(self, kind, **kw):
        self.on_event(UpdateEvent(kind, **kw))


@pytest.fixture
def make(qtbot, tmp_path):
    created = []

    def factory(auto=True, pid=None):
        settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        settings.setValue("updates/auto", auto)
        window = MainWindow(settings)
        window.interactive = False
        qtbot.addWidget(window)
        installs = []
        holder = {}

        def updater_factory(on_event):
            holder["u"] = FakeUpdater(on_event)
            return holder["u"]

        controller = uc.UpdateController(window, settings, tmp_path / "data", updater_factory=updater_factory,
                                         installer=lambda kind, file: installs.append((kind, file)),
                                         pid=pid or 999_999_001)
        controller.start()
        created.append(controller)
        return window, controller, holder["u"], installs

    yield factory
    for c in created:
        c.unregister()


def test_menu_actions_and_setting(make):
    window, controller, up, _ = make()
    texts = [a.text() for a in window.help_menu.actions()]
    assert "Güncellemeleri denetle…" in texts and "Güncellemeleri otomatik denetle" in texts
    assert up.checks == [False]  # açılışta otomatik kontrol
    controller.act_auto_update.setChecked(False)
    assert window.settings.value("updates/auto", type=bool) is False
    controller.act_check_updates.trigger()
    assert up.checks == [False, True]


def test_auto_disabled_skips_startup_check(make):
    _, _, up, _ = make(auto=False)
    assert up.checks == []


def test_ready_installs_on_close_without_relaunch(make, tmp_path):
    window, controller, up, installs = make()
    up.emit("ready", manifest=MANIFEST, file=tmp_path / "setup.exe")
    assert "Kapatınca v0.2.0 kurulacak" in controller.status_label.text()
    assert controller.act_update_now.isVisible()
    assert installs == []  # pencere açıkken kurulmaz
    controller.finish()
    assert installs == [("windows-installer", tmp_path / "setup.exe")]
    assert up.installed == ["0.2.0"]


def test_update_now_closes_window(make, qtbot, tmp_path):
    window, controller, up, _ = make()
    window.show()
    up.emit("ready", manifest=MANIFEST, file=tmp_path / "setup.exe")
    controller.act_update_now.trigger()
    qtbot.waitUntil(lambda: not window.isVisible(), timeout=2000)


def test_other_instance_postpones_install(make, tmp_path):
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        window, controller, up, installs = make()
        (tmp_path / "data" / "running").mkdir(parents=True, exist_ok=True)
        (tmp_path / "data" / "running" / str(other.pid)).write_text("")
        (tmp_path / "data" / "running" / "999999999").write_text("")  # ölü süreç: temizlenir
        up.emit("ready", manifest=MANIFEST, file=tmp_path / "setup.exe")
        controller.finish()
        assert installs == [] and up.installed == []
        assert not (tmp_path / "data" / "running" / "999999999").exists()
    finally:
        other.kill()
        threading.Thread(target=other.wait, daemon=True).start()


def test_manual_event_offers_release_page(make, monkeypatch):
    window, controller, up, installs = make()
    opened = []
    monkeypatch.setattr(uc.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    up.emit("manual", manifest=MANIFEST, message=MANIFEST.notes_url)
    assert controller.act_update_now.isVisible() and controller.act_update_now.text() == "Güncelle (v0.2.0)"
    controller.act_update_now.trigger()
    assert opened == [MANIFEST.notes_url]
    controller.finish()
    assert installs == []


def test_manual_check_reports_result_in_status_bar(make):
    window, controller, up, _ = make()
    controller.act_check_updates.trigger()
    up.emit("up_to_date", manifest=MANIFEST)
    assert "güncel" in window.statusBar().currentMessage()


def test_create_returns_none_when_not_frozen(qtbot, tmp_path):
    # Komut satırı (--output) ve duman testi modları denetleyiciyi hiç oluşturmaz; kaynaktan çalışırken de yok.
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    window = MainWindow(settings)
    qtbot.addWidget(window)
    assert uc.UpdateController.create(window, settings) is None


def test_up_to_date_after_ready_cancels_install(make, tmp_path):
    # Hazır sürüm geri çekildiyse (elle denetim artık güncel diyor) kapanışta kurulmaz, düğmeler gizlenir.
    window, controller, up, installs = make()
    up.emit("ready", manifest=MANIFEST, file=tmp_path / "setup.exe")
    controller.act_check_updates.trigger()
    up.emit("up_to_date", manifest=Manifest("image-to-pdf", "0.1.0", "https://example.invalid/0.1.0", {}))
    assert not controller.act_update_now.isVisible() and controller.status_label.isHidden()
    controller.finish()
    assert installs == []
