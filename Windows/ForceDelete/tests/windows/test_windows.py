"""Gerçek Windows API'leriyle entegrasyon testleri (yalnızca Windows'ta, CI'da çalışır)."""

import os
import subprocess
import sys
import uuid

import pytest

if sys.platform != "win32":
    pytest.skip("yalnızca Windows", allow_module_level=True)

import winreg  # noqa: E402

from force_delete.core import context_menu, deleter, elevation, lockers, paths, processes  # noqa: E402
from force_delete.core.models import LockerKind, Status  # noqa: E402

HOLDER = (
    "import sys, time\n"
    "handles = [open(p, 'a') for p in sys.argv[1:]]\n"  # Python dosyayı FILE_SHARE_DELETE olmadan açar
    "print('hazir', flush=True)\n"
    "time.sleep(120)\n"
)

needs_admin = pytest.mark.skipif(not elevation.is_admin(), reason="yönetici gerekir")


@pytest.fixture
def holder():
    """Verilen dosyaları açık tutan ayrı bir süreç başlatır."""
    started = []

    def start(*files):
        proc = subprocess.Popen([sys.executable, "-c", HOLDER, *map(str, files)], stdout=subprocess.PIPE, text=True)
        assert proc.stdout.readline().strip() == "hazir"
        started.append(proc)
        return proc

    yield start
    for proc in started:
        proc.kill()
        proc.wait()


def _locker_for(pid, found):
    return next((lk for lk in found if lk.pid == pid), None)


def test_restart_manager_finds_locking_process(tmp_path, holder):
    target = tmp_path / "kilitli.txt"
    target.write_text("x", encoding="utf-8")
    proc = holder(target)
    found = lockers.find_lockers([paths.native(str(target))])
    locker = _locker_for(proc.pid, found)
    assert locker is not None, found
    assert locker.exe and os.path.basename(locker.exe).lower().startswith("python")
    assert locker.kind in (LockerKind.CONSOLE, LockerKind.OTHER, LockerKind.APP)


def test_locked_file_flow(tmp_path, holder):
    target = tmp_path / "rapor.docx"
    target.write_text("x", encoding="utf-8")
    proc = holder(target)

    info = deleter.inspect(str(target))
    assert _locker_for(proc.pid, info.lockers)

    result = deleter.delete(str(target), permanent=True)
    assert result.status == Status.LOCKED, result.message
    locker = _locker_for(proc.pid, result.lockers)
    assert locker and target.exists()

    assert processes.top_level_windows(proc.pid) == []
    outcome = processes.close_gracefully(locker, timeout=1)
    assert not outcome.closed  # penceresi yok
    assert processes.terminate(locker).closed
    proc.wait(10)
    assert not processes.is_running(locker)

    assert deleter.delete(str(target), permanent=True).status == Status.DELETED
    assert not target.exists()


def test_locked_file_inside_folder_and_recycle(tmp_path, holder):
    folder = tmp_path / "klasör"
    (folder / "alt").mkdir(parents=True)
    (folder / "serbest.txt").write_text("x", encoding="utf-8")
    locked = folder / "alt" / "kilitli.log"
    locked.write_text("x", encoding="utf-8")
    proc = holder(locked)

    result = deleter.delete(str(folder), permanent=False)
    assert result.status == Status.LOCKED, result.message
    assert _locker_for(proc.pid, result.lockers)
    assert folder.exists()

    proc.kill()
    proc.wait()
    result = deleter.delete(str(folder), permanent=False)
    assert result.status == Status.RECYCLED, result.message
    assert not folder.exists()


def test_pid_reuse_protection(tmp_path, holder):
    target = tmp_path / "x.txt"
    target.write_text("x", encoding="utf-8")
    proc = holder(target)
    locker = _locker_for(proc.pid, lockers.find_lockers([paths.native(str(target))]))
    from dataclasses import replace

    impostor = replace(locker, start_time=locker.start_time + 1)  # aynı PID, farklı süreç
    assert processes.terminate(impostor).closed  # "zaten kapanmış" sayılır…
    assert proc.poll() is None  # …ama gerçek süreç sonlandırılmaz


def test_critical_and_service_lockers_are_refused():
    from force_delete.core.models import Locker

    for kind in (LockerKind.CRITICAL, LockerKind.SERVICE):
        locker = Locker(pid=4, start_time=0, name="System", kind=kind)
        assert processes.can_close(locker)
        assert not processes.terminate(locker).closed


def test_readonly_file_is_deleted_and_recycled(tmp_path):
    for permanent, expected in ((True, Status.DELETED), (False, Status.RECYCLED)):
        target = tmp_path / f"salt-okunur-{permanent}.txt"
        target.write_text("x", encoding="utf-8")
        os.chmod(target, 0o444)
        result = deleter.delete(str(target), permanent)
        assert result.status == expected, result.message
        assert not target.exists()


def test_names_explorer_cannot_delete(tmp_path):
    base = paths.native(str(tmp_path))
    folder = base + "\\tuhaf klasör. "
    os.mkdir(folder)
    for name in ("con", "nul.txt", "aux.log", "sonu nokta.", "sonu bosluk "):
        with open(folder + "\\" + name, "w") as fh:
            fh.write("x")
    shown = paths.from_extended(folder)
    info = deleter.inspect(shown)
    assert info.exists and info.recycle_problem
    assert deleter.delete(shown, permanent=False).status == Status.NEEDS_PERMANENT
    result = deleter.delete(shown, permanent=True)
    assert result.status == Status.DELETED, result.message
    assert not os.path.lexists(folder)


def test_long_path(tmp_path):
    folder = paths.native(str(tmp_path / "uzun"))
    current = folder
    os.mkdir(current)
    while len(current) < 400:
        current += "\\" + "klasör_adı_uzun_" * 3
        os.mkdir(current)
    with open(current + "\\dosya.txt", "w") as fh:
        fh.write("x")
    shown = paths.from_extended(folder)
    assert deleter.inspect(shown).recycle_problem is None  # kök yol kısa; Geri Dönüşüm Kutusu taşıyabilir
    result = deleter.delete(shown, permanent=True)
    assert result.status == Status.DELETED, result.message
    assert not os.path.exists(folder)


def test_junction_target_survives(tmp_path):
    outside = tmp_path / "dokunma"
    outside.mkdir()
    (outside / "onemli.txt").write_text("kalmalı", encoding="utf-8")
    folder = tmp_path / "silinecek"
    folder.mkdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(folder / "baglanti"), str(outside)], check=True,
                   capture_output=True)
    assert (folder / "baglanti" / "onemli.txt").exists()
    result = deleter.delete(str(folder), permanent=True)
    assert result.status == Status.DELETED, result.message
    assert (outside / "onemli.txt").read_text(encoding="utf-8") == "kalmalı"


def _icacls(*args):
    subprocess.run(["icacls", *args], check=True, capture_output=True)


@needs_admin
def test_access_denied_is_fixed_by_taking_ownership(tmp_path):
    folder = tmp_path / "erisilemez"
    folder.mkdir()
    (folder / "gizli.txt").write_text("x", encoding="utf-8")
    # Yalnızca SYSTEM erişebilsin ve sahibi SYSTEM olsun.
    secret = folder / "gizli.txt"
    _icacls(str(secret), "/setowner", "*S-1-5-18")
    _icacls(str(folder), "/setowner", "*S-1-5-18")
    _icacls(str(secret), "/inheritance:r", "/grant:r", "*S-1-5-18:F")
    _icacls(str(folder), "/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F")
    try:
        with open(secret, encoding="utf-8") as fh:
            fh.read()
    except PermissionError:
        pass
    else:
        pytest.skip("bu ortamda yönetici ACL'leri atlayabiliyor; erişim reddi oluşturulamadı")
    result = deleter.delete(str(folder), permanent=True)
    assert result.status == Status.DELETED, result.message
    assert not folder.exists()


SESSION_MANAGER = r"SYSTEM\CurrentControlSet\Control\Session Manager"
PENDING = "PendingFileRenameOperations"


def _registry_api():
    import ctypes
    from ctypes import wintypes as w

    advapi32 = ctypes.WinDLL("advapi32")
    advapi32.RegQueryValueExW.argtypes = [w.HKEY, w.LPCWSTR, w.LPDWORD, w.LPDWORD, ctypes.c_void_p, w.LPDWORD]
    advapi32.RegSetValueExW.argtypes = [w.HKEY, w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD]
    return ctypes, w, advapi32


def _pending_renames():
    """(kaynak, hedef) çiftleri. winreg boş hedefli REG_MULTI_SZ değerini ilk boş dizede kestiği için ham okunur."""
    ctypes, w, advapi32 = _registry_api()
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SESSION_MANAGER) as key:
        size, kind = w.DWORD(0), w.DWORD(0)
        if advapi32.RegQueryValueExW(key.handle, PENDING, None, ctypes.byref(kind), None, ctypes.byref(size)):
            return []
        buf = ctypes.create_string_buffer(size.value)
        assert advapi32.RegQueryValueExW(key.handle, PENDING, None, ctypes.byref(kind), buf, ctypes.byref(size)) == 0
    text = buf.raw[:size.value].decode("utf-16-le")
    entries = text[:-1].split("\0")[:-1] if text.endswith("\0\0") else text.split("\0")
    return list(zip(entries[0::2], entries[1::2]))


def _remove_pending(marker):
    ctypes, w, advapi32 = _registry_api()
    kept = [(src, dst) for src, dst in _pending_renames() if marker.lower() not in src.lower()]
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SESSION_MANAGER, 0,
                        winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as key:
        if not kept:
            winreg.DeleteValue(key, PENDING)
            return
        data = ("".join(f"{src}\0{dst}\0" for src, dst in kept) + "\0").encode("utf-16-le")
        buf = ctypes.create_string_buffer(data, len(data))
        assert advapi32.RegSetValueExW(key.handle, PENDING, 0, winreg.REG_MULTI_SZ, buf, len(data)) == 0


@needs_admin
def test_schedule_on_reboot_orders_children_first(tmp_path):
    folder = tmp_path / f"acilista-{uuid.uuid4().hex[:6]}"
    (folder / "alt").mkdir(parents=True)
    (folder / "alt" / "a.txt").write_text("x", encoding="utf-8")
    try:
        result = deleter.schedule_on_reboot(str(folder))
        assert result.status == Status.SCHEDULED, result.message
        pairs = [(src, dst) for src, dst in _pending_renames() if folder.name in src]
        sources = [src for src, _ in pairs]
        assert len(sources) == 3, pairs
        assert all(dst == "" for _, dst in pairs)  # boş hedef = sil
        assert sources[0].endswith("a.txt") and sources[-1].endswith(folder.name)
    finally:
        _remove_pending(folder.name)


def test_context_menu_registration():
    key = rf"Software\ForceDeleteTest{uuid.uuid4().hex[:6]}\Classes"
    command = [r"C:\Program Files\ForceDelete\ForceDelete.exe"]
    try:
        assert not context_menu.is_registered(classes_key=key)
        context_menu.register(command, icon=command[0] + ",0", classes_key=key)
        assert context_menu.is_registered(command, key)
        assert not context_menu.is_registered([r"C:\başka\yer.exe"], key)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key + r"\*\shell\ForceDelete") as k:
            assert winreg.QueryValueEx(k, None)[0] == "Kilidi aç ve sil"
            assert winreg.QueryValueEx(k, "MultiSelectModel")[0] == "Player"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key + r"\Directory\shell\ForceDelete\command") as k:
            assert winreg.QueryValueEx(k, None)[0] == r'"C:\Program Files\ForceDelete\ForceDelete.exe" "%1"'
        context_menu.unregister(key)
        assert not context_menu.is_registered(classes_key=key)
    finally:
        context_menu._delete_tree(winreg.HKEY_CURRENT_USER, "Software\\" + key.split("\\")[1])


def test_is_running_for_own_process():
    from force_delete.core.models import Locker

    me = Locker(pid=os.getpid(), start_time=0, name="python", kind=LockerKind.CONSOLE)
    assert processes.is_running(me)
