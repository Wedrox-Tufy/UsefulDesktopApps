"""macOS genel kısayolu (Carbon ``RegisterEventHotKey``).

Bu API, erişilebilirlik veya girdi izleme izni gerektirmeyen ve tuş vuruşunu diğer
uygulamalara iletmeyen tek genel kısayol yöntemidir. ``kEventHotKeyExclusive`` seçeneği
sayesinde kısayol başka bir uygulamaya kayıtlıysa ``eventHotKeyExistsErr`` döner; bu da
çakışma tespiti için kullanılır. Olaylar ana iş parçacığında, Qt'nin Cocoa olay döngüsü
içinde teslim edilir.
"""

from __future__ import annotations

import ctypes
import logging
from typing import Callable, Optional

from ...core.hotkey import Hotkey
from ..base import HotkeyBackend, HotkeyConflictError, HotkeyError
from .keymap import to_native

log = logging.getLogger(__name__)


def _fourcc(code: str) -> int:
    return int.from_bytes(code.encode("ascii"), "big")


kEventClassKeyboard = _fourcc("keyb")
kEventHotKeyPressed = 5
kEventParamDirectObject = _fourcc("----")
typeEventHotKeyID = _fourcc("hkid")
kEventHotKeyExclusive = 1 << 0
eventHotKeyExistsErr = -9878
eventHotKeyInvalidErr = -9879
SIGNATURE = _fourcc("CBMg")


class EventTypeSpec(ctypes.Structure):
    _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]


class EventHotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


EventHandlerProc = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)


def _load_carbon():
    carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
    carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
    carbon.GetApplicationEventTarget.argtypes = []
    carbon.InstallEventHandler.restype = ctypes.c_int32
    carbon.InstallEventHandler.argtypes = [
        ctypes.c_void_p, EventHandlerProc, ctypes.c_ulong, ctypes.POINTER(EventTypeSpec),
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
    ]
    carbon.RemoveEventHandler.restype = ctypes.c_int32
    carbon.RemoveEventHandler.argtypes = [ctypes.c_void_p]
    carbon.RegisterEventHotKey.restype = ctypes.c_int32
    carbon.RegisterEventHotKey.argtypes = [
        ctypes.c_uint32, ctypes.c_uint32, EventHotKeyID, ctypes.c_void_p, ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    carbon.UnregisterEventHotKey.restype = ctypes.c_int32
    carbon.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
    carbon.GetEventParameter.restype = ctypes.c_int32
    carbon.GetEventParameter.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_ulong,
        ctypes.c_void_p, ctypes.c_void_p,
    ]
    return carbon


class MacHotkeyBackend(HotkeyBackend):
    def __init__(self) -> None:
        self._carbon = _load_carbon()
        self._handler_ref = ctypes.c_void_p()
        self._hotkey_ref: Optional[ctypes.c_void_p] = None
        self._current: Optional[Hotkey] = None
        self._callback: Optional[Callable[[], None]] = None
        self._next_id = 1
        self._active_id = 0
        # ctypes geri çağırma nesnesi çöp toplanmasın diye referansı saklanır.
        self._proc = EventHandlerProc(self._on_event)
        spec = EventTypeSpec(kEventClassKeyboard, kEventHotKeyPressed)
        status = self._carbon.InstallEventHandler(
            self._carbon.GetApplicationEventTarget(), self._proc, 1, ctypes.byref(spec), None,
            ctypes.byref(self._handler_ref),
        )
        if status != 0:
            raise HotkeyError(f"Kısayol olay işleyicisi kurulamadı (OSStatus {status}).")

    def _on_event(self, _next_handler, event, _user_data) -> int:
        hotkey_id = EventHotKeyID()
        status = self._carbon.GetEventParameter(
            event, kEventParamDirectObject, typeEventHotKeyID, None, ctypes.sizeof(hotkey_id),
            None, ctypes.byref(hotkey_id),
        )
        if status == 0 and hotkey_id.signature == SIGNATURE and hotkey_id.id == self._active_id:
            callback = self._callback
            if callback is not None:
                try:
                    callback()
                except Exception:
                    log.exception("Kısayol işleyicisi hata verdi")
        return 0

    def _register_native(self, hotkey: Hotkey) -> tuple[int, Optional[ctypes.c_void_p], int]:
        mods, code = to_native(hotkey)
        ref = ctypes.c_void_p()
        hotkey_id = self._next_id
        self._next_id += 1
        status = self._carbon.RegisterEventHotKey(
            code, mods, EventHotKeyID(SIGNATURE, hotkey_id), self._carbon.GetApplicationEventTarget(),
            kEventHotKeyExclusive, ctypes.byref(ref),
        )
        return status, (ref if status == 0 else None), hotkey_id

    def register(self, hotkey: Hotkey, callback: Callable[[], None]) -> None:
        previous = self._current
        self.unregister()
        status, ref, hotkey_id = self._register_native(hotkey)
        if status == 0:
            self._hotkey_ref, self._current, self._active_id = ref, hotkey, hotkey_id
            self._callback = callback
            return
        if previous is not None:  # başarısızlıkta önceki kısayolu geri yükle
            old_status, old_ref, old_id = self._register_native(previous)
            if old_status == 0:
                self._hotkey_ref, self._current, self._active_id = old_ref, previous, old_id
        if status == eventHotKeyExistsErr:
            raise HotkeyConflictError("Bu kısayol başka bir uygulama tarafından kullanılıyor.")
        raise HotkeyError(f"Kısayol kaydedilemedi (OSStatus {status}).")

    def unregister(self) -> None:
        if self._hotkey_ref is not None:
            self._carbon.UnregisterEventHotKey(self._hotkey_ref)
        self._hotkey_ref = None
        self._current = None
        self._active_id = 0

    @property
    def current(self) -> Optional[Hotkey]:
        return self._current

    def close(self) -> None:
        self.unregister()
        if self._handler_ref:
            self._carbon.RemoveEventHandler(self._handler_ref)
            self._handler_ref = ctypes.c_void_p()
