"""Dosyayı kilitleyen programları kapatma.

Önce programın pencerelerine normal "kapat" isteği (WM_CLOSE) gönderilir; program kaydedilmemiş değişiklik
varsa kullanıcıya sorar. Zorla sonlandırma yalnızca kullanıcı açıkça isterse yapılır ve sistem için kritik
süreçlerde hiç yapılmaz. Her işlemden önce sürecin başlangıç zamanı karşılaştırılır; böylece aynı PID'yi
sonradan almış başka bir program yanlışlıkla kapatılmaz.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import subprocess
import time
from dataclasses import dataclass

from . import paths
from .models import Locker, LockerKind


class ProcessError(Exception):
    pass


@dataclass
class CloseOutcome:
    closed: bool
    message: str


def can_close(locker: Locker) -> str | None:
    """Program kapatılamıyorsa kullanıcıya gösterilecek nedeni döndürür."""
    if locker.kind == LockerKind.CRITICAL:
        return "Bu bir Windows sistem süreci; kapatılması bilgisayarı kilitleyebilir."
    if locker.kind == LockerKind.SERVICE:
        name = locker.service or locker.name
        return (f"Bu bir Windows hizmeti ({name}). Gerekirse Hizmetler (services.msc) üzerinden durdurun "
                "ya da yeniden başlatınca silmeyi kullanın.")
    return None


def image_path(pid: int) -> str | None:
    if not paths.IS_WINDOWS:
        return None
    from . import win32

    handle = win32.OpenProcess(win32.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        size = ctypes.c_ulong(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        if win32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return None
    finally:
        win32.CloseHandle(handle)


def _open(locker: Locker, access: int):
    """Süreci açar; PID başka bir sürece geçmişse ya da süreç bittiyse ``None`` döndürür."""
    from . import win32

    handle = win32.OpenProcess(access | win32.PROCESS_QUERY_LIMITED_INFORMATION, False, locker.pid)
    if not handle:
        error = win32.last_error()
        if error == win32.ERROR_ACCESS_DENIED:
            raise ProcessError("Bu programa erişim izni yok. ForceDelete'i yönetici olarak açıp tekrar deneyin.")
        return None
    creation, exit_, kernel, user = (ctypes.wintypes.FILETIME() for _ in range(4))
    if win32.GetProcessTimes(handle, ctypes.byref(creation), ctypes.byref(exit_), ctypes.byref(kernel),
                             ctypes.byref(user)):
        if locker.start_time and win32.filetime_to_int(creation) != locker.start_time:
            win32.CloseHandle(handle)
            return None
    if win32.WaitForSingleObject(handle, 0) == win32.WAIT_OBJECT_0:  # zaten bitmiş
        win32.CloseHandle(handle)
        return None
    return handle


def is_running(locker: Locker) -> bool:
    if not paths.IS_WINDOWS:
        return False
    from . import win32

    try:
        handle = _open(locker, win32.SYNCHRONIZE)
    except ProcessError:
        return True
    if handle:
        win32.CloseHandle(handle)
        return True
    return False


def top_level_windows(pid: int) -> list[int]:
    """Sürecin görünür, sahipsiz üst düzey pencereleri."""
    if not paths.IS_WINDOWS:
        return []
    from . import win32

    found: list[int] = []

    def callback(hwnd, _lparam):
        owner = ctypes.c_ulong(0)
        win32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and win32.IsWindowVisible(hwnd) and not win32.GetWindow(hwnd, win32.GW_OWNER):
            found.append(hwnd)
        return True

    win32.EnumWindows(win32.WNDENUMPROC(callback), 0)
    return found


def _wait(handle, timeout: float) -> bool:
    from . import win32

    return win32.WaitForSingleObject(handle, int(timeout * 1000)) == win32.WAIT_OBJECT_0


def close_gracefully(locker: Locker, timeout: float = 10.0) -> CloseOutcome:
    """Programdan kendini kapatmasını ister ve ``timeout`` saniye bekler."""
    reason = can_close(locker)
    if reason:
        return CloseOutcome(False, reason)
    if not paths.IS_WINDOWS:
        return CloseOutcome(False, "Yalnızca Windows'ta desteklenir.")
    from . import win32

    handle = _open(locker, win32.SYNCHRONIZE)
    if not handle:
        return CloseOutcome(True, "Program zaten kapanmış.")
    try:
        windows = top_level_windows(locker.pid)
        if not windows:
            return CloseOutcome(False, "Programın kapatılabilecek bir penceresi yok; ancak zorla sonlandırılabilir.")
        for hwnd in windows:
            win32.PostMessageW(hwnd, win32.WM_CLOSE, 0, 0)
        if _wait(handle, timeout):
            return CloseOutcome(True, "Program kapandı.")
        return CloseOutcome(False, "Program kapanmadı. Açık bir “Kaydedilsin mi?” penceresi olabilir; programa "
                                   "dönüp kontrol edin ya da zorla sonlandırın.")
    finally:
        win32.CloseHandle(handle)


def terminate(locker: Locker, timeout: float = 5.0) -> CloseOutcome:
    """Programı zorla sonlandırır (kaydedilmemiş veriler kaybolur). Gezgin ise yeniden başlatılır."""
    reason = can_close(locker)
    if reason:
        return CloseOutcome(False, reason)
    if not paths.IS_WINDOWS:
        return CloseOutcome(False, "Yalnızca Windows'ta desteklenir.")
    from . import win32

    try:
        handle = _open(locker, win32.PROCESS_TERMINATE | win32.SYNCHRONIZE)
    except ProcessError as exc:
        return CloseOutcome(False, str(exc))
    if not handle:
        return CloseOutcome(True, "Program zaten kapanmış.")
    try:
        if not win32.TerminateProcess(handle, 1):
            error = win32.last_error()
            if error == win32.ERROR_ACCESS_DENIED:
                return CloseOutcome(False, "Sonlandırma izni yok. ForceDelete'i yönetici olarak açıp tekrar deneyin.")
            return CloseOutcome(False, f"Sonlandırılamadı: {ctypes.FormatError(error)}")
        _wait(handle, timeout)
    finally:
        win32.CloseHandle(handle)
    if locker.kind == LockerKind.EXPLORER:
        _ensure_explorer()
        return CloseOutcome(True, "Gezgin yeniden başlatıldı.")
    return CloseOutcome(True, "Program sonlandırıldı.")


def _explorer_running() -> bool:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq explorer.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return "explorer.exe" in out.stdout.lower()


def _ensure_explorer() -> None:
    """Windows (AutoRestartShell) Gezgin'i genelde kendisi yeniden başlatır; başlatmazsa biz başlatırız."""
    for _ in range(6):
        time.sleep(0.5)
        if _explorer_running():
            return
    subprocess.Popen(["explorer.exe"], close_fds=True)
