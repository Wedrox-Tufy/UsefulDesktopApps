"""Windows genel kısayolu (``RegisterHotKey``).

``RegisterHotKey`` ile kaydedilen kısayolun ``WM_HOTKEY`` mesajı, kaydı yapan iş parçacığının
mesaj kuyruğuna gelir. Qt'nin olay döngüsüne bağımlı olmamak için ayrı, hafif bir iş parçacığı
kendi mesaj döngüsünü çalıştırır; kayıt/silme istekleri bu iş parçacığına iletilir.
"""

from __future__ import annotations

import ctypes
import logging
import queue
import threading
from dataclasses import dataclass, field
from typing import Callable, Optional

from ...core.hotkey import Hotkey
from ..base import HotkeyBackend, HotkeyConflictError, HotkeyError
from . import win32 as w
from .keymap import MOD_NOREPEAT, to_native

log = logging.getLogger(__name__)

HOTKEY_ID = 0x0001
WM_REQUEST = w.WM_APP + 1


@dataclass
class _Request:
    action: str
    hotkey: Optional[Hotkey] = None
    error: Optional[int] = None
    done: threading.Event = field(default_factory=threading.Event)


class WindowsHotkeyBackend(HotkeyBackend):
    def __init__(self) -> None:
        self._thread: Optional[threading.Thread] = None
        self._thread_id: Optional[int] = None
        self._ready = threading.Event()
        self._requests: "queue.Queue[_Request]" = queue.Queue()
        self._callback: Optional[Callable[[], None]] = None
        self._current: Optional[Hotkey] = None

    # -- İş parçacığı ----------------------------------------------------- #
    def _ensure_thread(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, name="hotkey-loop", daemon=True)
        self._thread.start()
        if not self._ready.wait(2):
            raise HotkeyError("Kısayol iş parçacığı başlatılamadı")

    def _run(self) -> None:
        msg = w.MSG()
        w.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # iş parçacığı mesaj kuyruğunu oluşturur
        self._thread_id = w.GetCurrentThreadId()
        self._ready.set()
        while True:
            result = w.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if result in (0, -1):
                break
            if msg.message == w.WM_HOTKEY and msg.wParam == HOTKEY_ID:
                callback = self._callback
                if callback is not None:
                    try:
                        callback()
                    except Exception:
                        log.exception("Kısayol işleyicisi hata verdi")
            elif msg.message == WM_REQUEST:
                self._drain_requests()
        w.UnregisterHotKey(None, HOTKEY_ID)

    def _drain_requests(self) -> None:
        while True:
            try:
                req = self._requests.get_nowait()
            except queue.Empty:
                return
            try:
                self._handle(req)
            finally:
                req.done.set()

    def _handle(self, req: _Request) -> None:
        if self._current is not None:
            w.UnregisterHotKey(None, HOTKEY_ID)
        if req.action == "unregister":
            self._current = None
            return
        mods, vk = to_native(req.hotkey)
        if w.RegisterHotKey(None, HOTKEY_ID, mods | MOD_NOREPEAT, vk):
            self._current = req.hotkey
            return
        req.error = ctypes.get_last_error() or -1
        if self._current is not None:  # başarısızlıkta eski kısayolu geri yükle
            old_mods, old_vk = to_native(self._current)
            if not w.RegisterHotKey(None, HOTKEY_ID, old_mods | MOD_NOREPEAT, old_vk):
                self._current = None

    def _submit(self, req: _Request) -> _Request:
        self._ensure_thread()
        self._requests.put(req)
        if not w.PostThreadMessageW(self._thread_id, WM_REQUEST, 0, 0):
            raise HotkeyError("Kısayol iş parçacığına ulaşılamadı")
        if not req.done.wait(2):
            raise HotkeyError("Kısayol kaydı zaman aşımına uğradı")
        return req

    # -- HotkeyBackend ---------------------------------------------------- #
    def register(self, hotkey: Hotkey, callback: Callable[[], None]) -> None:
        req = self._submit(_Request("register", hotkey))
        if req.error is None:
            self._callback = callback
            return
        if req.error == w.ERROR_HOTKEY_ALREADY_REGISTERED:
            raise HotkeyConflictError("Bu kısayol başka bir uygulama tarafından kullanılıyor.")
        raise HotkeyError(f"Kısayol kaydedilemedi (Windows hata kodu {req.error}).")

    def unregister(self) -> None:
        if self._thread and self._thread.is_alive():
            self._submit(_Request("unregister"))

    @property
    def current(self) -> Optional[Hotkey]:
        return self._current

    def close(self) -> None:
        if self._thread and self._thread.is_alive():
            w.PostThreadMessageW(self._thread_id, w.WM_QUIT, 0, 0)
            self._thread.join(1)
        self._thread = None
