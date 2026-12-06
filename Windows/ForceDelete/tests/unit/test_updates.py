"""ForceDelete otomatik güncelleme: yalnızca arayüz modunda, kapanırken (silme sürmüyorsa) kurulum."""

import gc
import json
import os
import sys
import threading

import pytest

tk = pytest.importorskip("tkinter")

from force_delete import app as app_module  # noqa: E402
from force_delete import update_controller as uc  # noqa: E402
from force_delete.core.models import Result, Status  # noqa: E402
from force_delete.ui import main_window  # noqa: E402
from force_delete.updater import Manifest, UpdateEvent  # noqa: E402

from .test_ui import FakeBackend, idle, pump  # noqa: E402

needs_display = pytest.mark.skipif(sys.platform.startswith("linux") and not os.environ.get("DISPLAY"),
                                   reason="ekran yok (xvfb-run ile çalıştırın)")

MANIFEST = Manifest("force-delete", "0.2.0", "https://example.invalid/releases/0.2.0", {})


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
        # Gerçek güncelleyici olayları arka plan iş parçacığından gönderir.
        t = threading.Thread(target=self.on_event, args=(UpdateEvent(kind, **kw),))
        t.start()
        t.join()


def make_controller(tmp_path, installs):
    holder = {}

    def factory(on_event):
        holder["u"] = FakeUpdater(on_event)
        return holder["u"]

    c = uc.UpdateController(tmp_path / "settings.json", tmp_path / "data", updater_factory=factory,
                            installer=lambda kind, file: installs.append((kind, file)))
    return c, holder["u"]


# --- Modlar --------------------------------------------------------------------------------------------- #

def test_no_updater_in_cli_register_smoke_modes(monkeypatch):
    created = []
    monkeypatch.setattr(uc.UpdateController, "create", classmethod(lambda cls: created.append(1) or "C"))
    runs = []
    monkeypatch.setattr(main_window, "run", lambda *a, **kw: runs.append(kw.get("updates")) or 0)
    monkeypatch.setattr(app_module, "_enable_dpi_awareness", lambda: None)
    from force_delete.core import backend

    class NoRegistry:
        def __init__(self, key):
            pass

        def register_menu(self):
            pass

        unregister_menu = register_menu

    monkeypatch.setattr(backend, "Backend", NoRegistry)

    assert app_module.main(["--cli"]) == 0
    assert app_module.main(["--register"]) == 0
    assert app_module.main(["--unregister"]) == 0
    app_module.main(["--smoke-test", "--no-single-instance"])
    assert created == [] and runs == [None]

    app_module.main(["--no-single-instance"])
    assert created == [1] and runs == [None, "C"]


def test_create_returns_none_when_not_frozen():
    assert uc.UpdateController.create() is None


def test_auto_update_setting_persisted(tmp_path):
    installs = []
    c, up = make_controller(tmp_path, installs)
    assert c.auto_enabled is True
    c.start()
    assert up.checks == [False]
    c.set_auto(False)
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8")) == {"auto_update": False}
    c2, up2 = make_controller(tmp_path, installs)
    assert c2.auto_enabled is False
    c2.start()
    assert up2.checks == []  # otomatik kapalı: açılışta denetim yok
    (tmp_path / "settings.json").write_text("bozuk{", encoding="utf-8")
    assert make_controller(tmp_path, installs)[0].auto_enabled is True


# --- Pencere -------------------------------------------------------------------------------------------- #

@pytest.fixture
def make_window(tmp_path, tk_root):
    created = []

    def factory(paths=(), backend=None):
        installs = []
        controller, up = make_controller(tmp_path, installs)
        top = tk.Toplevel(tk_root)
        window = main_window.MainWindow(top, backend or FakeBackend(), list(paths), updates=controller)
        window._ask = lambda *a, **k: True
        window._info = lambda *a, **k: None
        created.append(window)
        return window, controller, up, installs

    yield factory
    for w in created:
        if not w._closed:
            w.close(install=False)
    gc.collect()  # Tk değişkenleri ana iş parçacığında toplansın (yoksa sahte güncelleyicinin iş parçacığında)


@needs_display
def test_window_shows_update_controls_and_checks(make_window):
    window, controller, up, _ = make_window()
    assert up.checks == [False]
    window.check_updates()
    assert up.checks == [False, True]
    window.auto_update.set(False)
    window._toggle_auto_update()
    assert controller.auto_enabled is False


@needs_display
def test_close_installs_when_idle(make_window, tmp_path):
    window, controller, up, installs = make_window()
    up.emit("ready", manifest=MANIFEST, file=tmp_path / "setup.exe")
    pump(window, lambda: "Kapatınca v0.2.0 kurulacak" in window.update_text.get())
    assert installs == []
    window.close()
    assert installs == [("windows-installer", tmp_path / "setup.exe")]
    assert up.installed == ["0.2.0"]


@needs_display
def test_close_does_not_install_during_delete(make_window, tmp_path):
    release = threading.Event()

    class SlowBackend(FakeBackend):
        def delete(self, path, permanent):
            release.wait(5)
            return Result(path, Status.RECYCLED, "tamam")

    window, controller, up, installs = make_window([r"C:\Belgeler\not.txt"], SlowBackend())
    pump(window, lambda: idle(window))
    up.emit("ready", manifest=MANIFEST, file=tmp_path / "setup.exe")
    window.delete_all()
    assert window._pending == 1
    window.close()
    release.set()
    assert installs == [] and up.installed == []


@needs_display
def test_relaunch_as_admin_does_not_install(make_window, tmp_path):
    window, controller, up, installs = make_window()
    up.emit("ready", manifest=MANIFEST, file=tmp_path / "setup.exe")
    pump(window, lambda: controller.ready is not None)
    window.relaunch_as_admin()
    assert window._closed and installs == []


@needs_display
def test_manual_check_feedback_and_release_link(make_window, monkeypatch):
    window, controller, up, _ = make_window()
    window.check_updates()
    up.emit("up_to_date", manifest=MANIFEST)
    pump(window, lambda: "güncel" in window.status_text.get())
    opened = []
    monkeypatch.setattr(main_window.webbrowser, "open", lambda url: opened.append(url))
    up.emit("manual", manifest=MANIFEST, message=MANIFEST.notes_url)
    pump(window, lambda: "v0.2.0" in window.update_text.get())
    window.open_update()
    assert opened == [MANIFEST.notes_url]


@needs_display
def test_up_to_date_after_ready_cancels_install(make_window, tmp_path):
    # Hazır sürüm geri çekildiyse (elle denetim artık güncel diyor) kapanışta kurulmaz ve yazı kalkar.
    window, controller, up, installs = make_window()
    up.emit("ready", manifest=MANIFEST, file=tmp_path / "setup.exe")
    pump(window, lambda: controller.ready is not None)
    window.check_updates()
    up.emit("up_to_date", manifest=Manifest("force-delete", "0.1.0", "https://example.invalid/0.1.0", {}))
    pump(window, lambda: "güncel" in window.status_text.get())
    assert controller.ready is None and window.update_text.get() == ""
    window.close()
    assert installs == []
