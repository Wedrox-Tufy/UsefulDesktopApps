"""Windows'ta pencere odağı ve otomatik yapıştırma."""

from __future__ import annotations

import ctypes
from typing import Any, Optional

from ..base import FocusBackend, PasteBackend
from . import win32 as w


def force_foreground(hwnd: int) -> bool:
    """Pencereyi öne getirir.

    Windows, ön plandaki uygulama dışındaki işlemlerin odak çalmasını kısıtlar. Kısayola yeni
    basıldığında bu kısıt genelde uygulanmaz; uygulandığı durumlarda girdi kuyruğunu geçici
    olarak öndeki iş parçacığına bağlamak (AttachThreadInput) bilinen güvenilir yöntemdir.
    """
    if w.SetForegroundWindow(hwnd):
        return True
    foreground = w.GetForegroundWindow()
    fg_thread = w.GetWindowThreadProcessId(foreground, None) if foreground else 0
    me = w.GetCurrentThreadId()
    attached = bool(fg_thread and fg_thread != me and w.AttachThreadInput(me, fg_thread, True))
    try:
        w.BringWindowToTop(hwnd)
        return bool(w.SetForegroundWindow(hwnd))
    finally:
        if attached:
            w.AttachThreadInput(me, fg_thread, False)


class WindowsFocusBackend(FocusBackend):
    def capture(self) -> Optional[Any]:
        return w.GetForegroundWindow() or None

    def restore(self, target: Any) -> bool:
        if not target or not w.IsWindow(target):
            return False
        if w.IsIconic(target):
            w.ShowWindow(target, w.SW_RESTORE)
        return force_foreground(target)

    def activate_self(self, window_id: int) -> None:
        force_foreground(window_id)


def _key(vk: int, up: bool = False) -> w.INPUT:
    event = w.INPUT(type=w.INPUT_KEYBOARD)
    event.u.ki = w.KEYBDINPUT(wVk=vk, wScan=0, dwFlags=w.KEYEVENTF_KEYUP if up else 0, time=0, dwExtraInfo=0)
    return event


class WindowsPasteBackend(PasteBackend):
    def send_paste(self) -> None:
        events = [_key(w.VK_CONTROL), _key(w.VK_V), _key(w.VK_V, True), _key(w.VK_CONTROL, True)]
        array = (w.INPUT * len(events))(*events)
        sent = w.SendInput(len(events), array, ctypes.sizeof(w.INPUT))
        if sent != len(events):
            raise OSError(f"SendInput başarısız ({ctypes.get_last_error()})")
