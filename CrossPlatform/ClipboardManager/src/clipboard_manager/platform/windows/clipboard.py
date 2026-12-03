"""Windows panosu: okuma, yazma, hassas içerik işaretleri ve kaynak uygulama tespiti."""

from __future__ import annotations

import ctypes
import logging
import time
from pathlib import PureWindowsPath
from typing import Optional

from ...core.models import ClipboardSnapshot, ClipContent, SourceApp, TextContent
from ..base import ClipboardBackend
from . import win32 as w

log = logging.getLogger(__name__)

# Şifre yöneticilerinin ve Windows'un kullandığı "bu içeriği izleme/kaydetme" işaretleri.
# https://learn.microsoft.com/windows/win32/dataxchg/clipboard-formats#cloud-clipboard-and-clipboard-history-formats
FMT_EXCLUDE_MONITOR = "ExcludeClipboardContentFromMonitorProcessing"
FMT_VIEWER_IGNORE = "Clipboard Viewer Ignore"
FMT_CAN_INCLUDE_HISTORY = "CanIncludeInClipboardHistory"


def process_image_name(pid: int) -> Optional[str]:
    handle = w.OpenProcess(w.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        size = w.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if w.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return None
    finally:
        w.CloseHandle(handle)


def window_process_id(hwnd) -> int:
    pid = w.DWORD(0)
    w.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def source_from_window(hwnd) -> Optional[SourceApp]:
    if not hwnd:
        return None
    pid = window_process_id(hwnd)
    if not pid:
        return None
    path = process_image_name(pid)
    if not path:
        return None
    exe = PureWindowsPath(path).name
    return SourceApp(identifier=exe, name=PureWindowsPath(path).stem)


class WindowsClipboardBackend(ClipboardBackend):
    def __init__(self) -> None:
        # Panoya yazarken sahip pencere gerekir (OpenClipboard(NULL) + EmptyClipboard sonrası
        # SetClipboardData başarısız olabilir). Görünmez, yalnızca mesaj alan bir pencere kullanılır.
        self._hwnd = w.CreateWindowExW(
            0, "STATIC", "ClipboardManagerOwner", 0, 0, 0, 0, 0, w.HWND_MESSAGE, None, None, None
        )
        self._pid = w.GetCurrentProcessId()
        self._fmt_exclude = w.RegisterClipboardFormatW(FMT_EXCLUDE_MONITOR)
        self._fmt_viewer_ignore = w.RegisterClipboardFormatW(FMT_VIEWER_IGNORE)
        self._fmt_history = w.RegisterClipboardFormatW(FMT_CAN_INCLUDE_HISTORY)

    def change_count(self) -> int:
        return int(w.GetClipboardSequenceNumber())

    def _open(self, attempts: int = 4) -> bool:
        for attempt in range(attempts):
            if w.OpenClipboard(self._hwnd):
                return True
            time.sleep(0.005 * (attempt + 1))
        return False

    def _source(self) -> Optional[SourceApp]:
        owner = w.GetClipboardOwner()
        if owner and window_process_id(owner) != self._pid:
            src = source_from_window(owner)
            if src:
                return src
        # Bazı uygulamalar sahipsiz yazar; o anda öndeki uygulamayı kaynak kabul et.
        return source_from_window(w.GetForegroundWindow())

    def read(self) -> Optional[ClipboardSnapshot]:
        source = self._source()
        if not self._open():
            return None
        try:
            sensitive = bool(
                w.IsClipboardFormatAvailable(self._fmt_exclude)
                or w.IsClipboardFormatAvailable(self._fmt_viewer_ignore)
                or self._history_disallowed()
            )
            text = None if sensitive else self._read_text()
        finally:
            w.CloseClipboard()
        contents = (TextContent(text),) if text is not None else ()
        return ClipboardSnapshot(contents=contents, source=source, sensitive=sensitive)

    def _history_disallowed(self) -> bool:
        """``CanIncludeInClipboardHistory`` = 0 ise içerik geçmişe alınmamalıdır."""
        if not w.IsClipboardFormatAvailable(self._fmt_history):
            return False
        handle = w.GetClipboardData(self._fmt_history)
        if not handle:
            return False
        ptr = w.GlobalLock(handle)
        if not ptr:
            return False
        try:
            if w.GlobalSize(handle) < 4:
                return False
            return ctypes.c_uint32.from_address(ptr).value == 0
        finally:
            w.GlobalUnlock(handle)

    @staticmethod
    def _read_text() -> Optional[str]:
        if not w.IsClipboardFormatAvailable(w.CF_UNICODETEXT):
            return None
        handle = w.GetClipboardData(w.CF_UNICODETEXT)
        if not handle:
            return None
        ptr = w.GlobalLock(handle)
        if not ptr:
            return None
        try:
            chars = w.GlobalSize(handle) // ctypes.sizeof(ctypes.c_wchar)
            return ctypes.wstring_at(ptr, chars).split("\x00", 1)[0]
        finally:
            w.GlobalUnlock(handle)

    def write(self, content: ClipContent) -> int:
        if not isinstance(content, TextContent):
            raise TypeError(f"Desteklenmeyen içerik türü: {content.kind}")
        data = ctypes.create_unicode_buffer(content.text)
        size = ctypes.sizeof(data)
        if not self._open(attempts=10):
            raise OSError("Pano başka bir uygulama tarafından kullanılıyor")
        try:
            w.EmptyClipboard()
            handle = w.GlobalAlloc(w.GMEM_MOVEABLE, size)
            if not handle:
                raise MemoryError("GlobalAlloc başarısız")
            ptr = w.GlobalLock(handle)
            ctypes.memmove(ptr, data, size)
            w.GlobalUnlock(handle)
            if not w.SetClipboardData(w.CF_UNICODETEXT, handle):
                w.GlobalFree(handle)
                raise OSError(f"SetClipboardData başarısız ({ctypes.get_last_error()})")
            # Başarılı olunca bellek sahipliği sisteme geçer; serbest bırakılmamalı.
        finally:
            w.CloseClipboard()
        return self.change_count()

    def close(self) -> None:
        if self._hwnd:
            w.DestroyWindow(self._hwnd)
            self._hwnd = None
