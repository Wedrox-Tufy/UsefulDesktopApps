"""Bir dosyayı hangi programların açık tuttuğunu Windows Restart Manager API'siyle bulur.

Restart Manager, Windows Update ve kurulum programlarının da kullandığı resmi API'dir; çekirdek sürücüsü ya
da handle tablosu taraması gerektirmez ve yönetici izni istemez.
"""

from __future__ import annotations

import ctypes
import os
import stat
from collections.abc import Iterable, Iterator

from . import paths
from .models import Locker, LockerKind

MAX_SCAN = 5000  # bir klasörde Restart Manager'a sorulacak en fazla dosya

CRITICAL_NAMES = frozenset(
    ["system", "registry", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "lsass.exe", "lsaiso.exe",
     "services.exe", "svchost.exe", "dwm.exe", "fontdrvhost.exe", "memory compression", "msmpeng.exe"]
)


def iter_files(native_path: str, limit: int = MAX_SCAN) -> Iterator[str]:
    """Klasördeki dosyaları (bağlantıları izlemeden) en fazla ``limit`` tane olacak şekilde dolaşır."""
    stack = [native_path]
    count = 0
    while stack:
        folder = stack.pop()
        try:
            with os.scandir(folder) as it:
                entries = list(it)
        except OSError:
            continue
        for entry in entries:
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if stat.S_ISDIR(st.st_mode) and not _is_link(st):
                stack.append(entry.path)
                continue
            yield entry.path
            count += 1
            if count >= limit:
                return


def _is_link(st: os.stat_result) -> bool:
    attrs = getattr(st, "st_file_attributes", 0)
    return stat.S_ISLNK(st.st_mode) or bool(attrs & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT


def _rm_path(native_path: str) -> str:
    # Restart Manager normal yolları en güvenilir şekilde işler; uzun yol önekini gerekmedikçe kaldır.
    plain = paths.from_extended(native_path)
    return native_path if paths.needs_extended_path(plain) else plain


def classify(app_type: int, name: str, exe: str | None, pid: int) -> LockerKind:
    from . import win32

    exe_name = os.path.basename(exe).lower() if exe else name.lower()
    if pid in (0, 4) or app_type == win32.RmCritical or exe_name in CRITICAL_NAMES:
        return LockerKind.CRITICAL
    if app_type == win32.RmExplorer or exe_name == "explorer.exe":
        return LockerKind.EXPLORER
    if app_type == win32.RmService:
        return LockerKind.SERVICE
    if app_type == win32.RmConsole:
        return LockerKind.CONSOLE
    if app_type in (win32.RmMainWindow, win32.RmOtherWindow):
        return LockerKind.APP
    return LockerKind.OTHER


def find_lockers(native_paths: Iterable[str]) -> list[Locker]:
    """Verilen dosyalardan herhangi birini açık tutan süreçleri döndürür (Windows dışında boş liste)."""
    files = [_rm_path(p) for p in native_paths]
    if not paths.IS_WINDOWS or not files:
        return []
    from . import processes, win32

    session = ctypes.c_ulong(0)
    key = ctypes.create_unicode_buffer(win32.CCH_RM_SESSION_KEY + 1)
    rc = win32.RmStartSession(ctypes.byref(session), 0, key)
    if rc != win32.ERROR_SUCCESS:
        raise win32.win_error(rc)
    try:
        for start in range(0, len(files), 500):
            chunk = files[start:start + 500]
            array = (ctypes.c_wchar_p * len(chunk))(*chunk)
            rc = win32.RmRegisterResources(session.value, len(chunk), array, 0, None, 0, None)
            if rc != win32.ERROR_SUCCESS:
                raise win32.win_error(rc)

        needed = ctypes.c_uint(0)
        count = ctypes.c_uint(0)
        reasons = ctypes.c_ulong(0)
        infos = None
        while True:
            rc = win32.RmGetList(session.value, ctypes.byref(needed), ctypes.byref(count), infos,
                                 ctypes.byref(reasons))
            if rc == win32.ERROR_SUCCESS:
                break
            if rc != win32.ERROR_MORE_DATA:
                raise win32.win_error(rc)
            infos = (win32.RM_PROCESS_INFO * (needed.value + 4))()
            count.value = len(infos)
        n = count.value if infos is not None else 0
        result: dict[tuple[int, int], Locker] = {}
        own_pid = os.getpid()
        for info in (infos[:n] if infos is not None else []):
            pid = info.Process.dwProcessId
            if pid == own_pid:
                continue
            start_time = win32.filetime_to_int(info.Process.ProcessStartTime)
            exe = processes.image_path(pid)
            name = info.strAppName or (os.path.basename(exe) if exe else f"PID {pid}")
            kind = classify(info.ApplicationType, name, exe, pid)
            locker = Locker(pid=pid, start_time=start_time, name=name, kind=kind, exe=exe,
                            service=info.strServiceShortName)
            result[locker.key] = locker
        return sorted(result.values(), key=lambda lk: (lk.name.lower(), lk.pid))
    finally:
        win32.RmEndSession(session.value)
