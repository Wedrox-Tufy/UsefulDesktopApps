"""Arayüz testleri: gerçek tkinter penceresi, sahte backend (Windows API'si gerekmez)."""

import json
import os
import sys
import time

import pytest

tk = pytest.importorskip("tkinter")

from force_delete.core.models import Inspection, Locker, LockerKind, Result, Status  # noqa: E402
from force_delete.core.processes import CloseOutcome  # noqa: E402
from force_delete.ui import main_window  # noqa: E402

if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
    pytest.skip("ekran yok (xvfb-run ile çalıştırın)", allow_module_level=True)

WORD = Locker(pid=1234, start_time=99, name="Microsoft Word", kind=LockerKind.APP, exe=r"C:\Office\WINWORD.EXE")
SVC = Locker(pid=800, start_time=5, name="Arama", kind=LockerKind.SERVICE, service="WSearch")


class FakeBackend:
    def __init__(self):
        self.lockers = {r"C:\Belgeler\rapor.docx": [WORD]}
        self.deleted = []
        self.closed = []
        self.admin = False
        self.menu = False
        self.relaunched = None

    def inspect(self, path):
        return Inspection(path=path, exists=True, is_dir=path.endswith("klasör"), lockers=list(self.lockers.get(path, [])),
                          recycle_problem="Geri Dönüşüm Kutusu bu öğeyi alamıyor: yol çok uzun"
                          if "uzun" in path else None)

    def delete(self, path, permanent):
        found = self.lockers.get(path)
        if found:
            return Result(path, Status.LOCKED, "Kullanan program: Word", list(found))
        if "uzun" in path and not permanent:
            return Result(path, Status.NEEDS_PERMANENT, "alamıyor")
        self.deleted.append((path, permanent))
        return Result(path, Status.DELETED if permanent else Status.RECYCLED, "tamam")

    def schedule_on_reboot(self, path):
        return Result(path, Status.SCHEDULED, "açılışta")

    def can_close(self, locker):
        return "hizmet" if locker.kind == LockerKind.SERVICE else None

    def has_windows(self, locker):
        return True

    def close_locker(self, locker, timeout=10.0):
        self.closed.append(locker.pid)
        for files in self.lockers.values():
            if locker in files:
                files.remove(locker)
        return CloseOutcome(True, "Program kapandı.")

    def terminate_locker(self, locker):
        return self.close_locker(locker)

    def is_admin(self):
        return self.admin

    def relaunch_as_admin(self, args):
        self.relaunched = args
        return True

    def menu_supported(self):
        return True

    def menu_registered(self):
        return self.menu

    def register_menu(self):
        self.menu = True

    def unregister_menu(self):
        self.menu = False


@pytest.fixture(scope="module")
def tk_root():
    # Tek bir Tk yorumlayıcısı: Windows'ta art arda çok sayıda tk.Tk() oluşturmak zaman zaman
    # "invalid command name tcl_findLibrary" hatası veriyor. Her pencere bir Toplevel olur.
    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def make_window(tk_root):
    created = []

    def factory(paths, backend=None, **kwargs):
        root = tk.Toplevel(tk_root)
        backend = backend or FakeBackend()
        window = main_window.MainWindow(root, backend, paths, **kwargs)
        window._ask = lambda *a, **k: True
        window._info = lambda *a, **k: None
        created.append(window)
        return window, backend

    yield factory
    for window in created:
        if not window._closed:
            window.close()


def pump(window, condition, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        window.root.update()
        if condition():
            return
        time.sleep(0.01)
    raise AssertionError("zaman aşımı")


def idle(window):
    return window._pending == 0 and not any(i.busy for i in window.items.values())


def status_of(window, path):
    item = next(i for i in window.items.values() if i.path == path)
    return window.item_tree.set(item.iid, "status")


def test_lists_items_and_lockers(make_window):
    window, _ = make_window([r"C:\Belgeler\rapor.docx", r"C:\Belgeler\eski klasör"])
    pump(window, lambda: idle(window))
    assert status_of(window, r"C:\Belgeler\rapor.docx") == "Kullanımda: Microsoft Word"
    assert status_of(window, r"C:\Belgeler\eski klasör") == "Hazır"
    assert [window.lock_tree.set(i, "program") for i in window.lock_tree.get_children()] == ["Microsoft Word"]
    assert window.close_button.instate(["!disabled"])
    assert window.delete_button.instate(["!disabled"])


def test_duplicate_paths_are_ignored(make_window):
    window, _ = make_window([r"C:\a.txt", r"C:\a.txt"])
    window.add_paths([r"C:\a.txt"])
    assert len(window.items) == 1


def test_delete_flow_close_locker_then_delete(make_window):
    window, backend = make_window([r"C:\Belgeler\rapor.docx", r"C:\Belgeler\not.txt"])
    pump(window, lambda: idle(window))
    window.delete_all()
    pump(window, lambda: idle(window))
    assert status_of(window, r"C:\Belgeler\not.txt") == "Geri Dönüşüm Kutusu'na taşındı"
    assert status_of(window, r"C:\Belgeler\rapor.docx") == "Kullanımda: Microsoft Word"
    assert "Kullanan programı" in window.status_text.get()

    window.close_selected()
    pump(window, lambda: idle(window) and not window.lockers)
    assert backend.closed == [1234]
    assert status_of(window, r"C:\Belgeler\rapor.docx") == "Hazır"

    window.delete_all()
    pump(window, lambda: idle(window))
    assert status_of(window, r"C:\Belgeler\rapor.docx") == "Geri Dönüşüm Kutusu'na taşındı"
    assert backend.deleted == [(r"C:\Belgeler\not.txt", False), (r"C:\Belgeler\rapor.docx", False)]
    assert window.delete_button.instate(["disabled"])  # silinecek bir şey kalmadı


def test_unsupported_recycle_items_become_permanent_after_confirmation(make_window):
    window, backend = make_window([r"C:\çok uzun yol\x"])
    pump(window, lambda: idle(window))
    assert status_of(window, r"C:\çok uzun yol\x") == "Hazır (yalnızca kalıcı silinebilir)"
    window.delete_all()
    pump(window, lambda: idle(window))
    assert backend.deleted == [(r"C:\çok uzun yol\x", True)]


def test_permanent_mode(make_window):
    window, backend = make_window([r"C:\x.txt"], permanent=True)
    pump(window, lambda: idle(window))
    window.delete_all()
    pump(window, lambda: idle(window))
    assert backend.deleted == [(r"C:\x.txt", True)]
    assert status_of(window, r"C:\x.txt") == "Silindi"


def test_service_locker_cannot_be_closed(make_window):
    backend = FakeBackend()
    backend.lockers = {r"C:\x.db": [SVC]}
    window, _ = make_window([r"C:\x.db"], backend=backend)
    pump(window, lambda: idle(window))
    assert window.close_button.instate(["disabled"])
    assert window.kill_button.instate(["disabled"])


def test_reboot_requires_admin_and_relaunches(make_window, monkeypatch):
    window, backend = make_window([r"C:\x.txt"])
    pump(window, lambda: idle(window))
    window.schedule_all()
    assert backend.relaunched[0] == r"C:\x.txt"
    assert "--no-single-instance" in backend.relaunched


def test_reboot_as_admin(make_window):
    backend = FakeBackend()
    backend.admin = True
    window, _ = make_window([r"C:\x.txt"], backend=backend)
    assert "(Yönetici)" in window.root.title()
    pump(window, lambda: idle(window))
    window.schedule_all()
    pump(window, lambda: idle(window))
    assert status_of(window, r"C:\x.txt") == "Yeniden başlatınca silinecek"


def test_context_menu_toggle(make_window):
    window, backend = make_window([])
    assert window.menu_button.cget("text") == "Menüye ekle"
    window.toggle_menu()
    assert backend.menu and window.menu_button.cget("text") == "Menüden kaldır"
    window.toggle_menu()
    assert not backend.menu


def test_paths_from_second_instance(make_window):
    window, _ = make_window([])
    window.post(lambda: window.add_paths([r"D:\yeni.txt"]))
    pump(window, lambda: len(window.items) == 1 and idle(window))
    assert status_of(window, r"D:\yeni.txt") == "Hazır"


def test_smoke_mode_writes_report_and_closes(tmp_path, tk_root):
    report = tmp_path / "r.json"
    root = tk.Toplevel(tk_root)
    window = main_window.MainWindow(root, FakeBackend(), [r"C:\a.txt"], smoke_report=str(report))
    deadline = time.monotonic() + 5
    while not window._closed and time.monotonic() < deadline:
        root.update()
        time.sleep(0.01)
    assert window._closed
    assert json.loads(report.read_text(encoding="utf-8"))[0]["status"] == "recycled"


@pytest.mark.parametrize("path, expected", [
    (r"C:\Belgeler\rapor.docx", ("rapor.docx", r"C:\Belgeler")),
    (r"C:\dosya.txt", ("dosya.txt", "C:\\")),
    ("/home/a/b", ("b", "/home/a")),
])
def test_split(path, expected):
    assert main_window._split(path) == expected
