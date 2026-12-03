"""Kısayol kaydedici: odaklanınca basılan tuş kombinasyonunu yakalar."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QLineEdit

from ..core.hotkey import Hotkey, HotkeyParseError
from ..core.osinfo import MACOS, WINDOWS

_QT_KEYS: dict[int, str] = {
    **{int(Qt.Key.Key_A) + i: chr(ord("a") + i) for i in range(26)},
    **{int(Qt.Key.Key_0) + i: str(i) for i in range(10)},
    **{int(Qt.Key.Key_F1) + i: f"f{i + 1}" for i in range(20)},
    int(Qt.Key.Key_Space): "space", int(Qt.Key.Key_Tab): "tab", int(Qt.Key.Key_Insert): "insert",
    int(Qt.Key.Key_Delete): "delete", int(Qt.Key.Key_Home): "home", int(Qt.Key.Key_End): "end",
    int(Qt.Key.Key_PageUp): "pageup", int(Qt.Key.Key_PageDown): "pagedown",
    int(Qt.Key.Key_Up): "up", int(Qt.Key.Key_Down): "down", int(Qt.Key.Key_Left): "left",
    int(Qt.Key.Key_Right): "right", int(Qt.Key.Key_Minus): "minus", int(Qt.Key.Key_Equal): "equal",
    int(Qt.Key.Key_BracketLeft): "bracketleft", int(Qt.Key.Key_BracketRight): "bracketright",
    int(Qt.Key.Key_Backslash): "backslash", int(Qt.Key.Key_Semicolon): "semicolon",
    int(Qt.Key.Key_Apostrophe): "quote", int(Qt.Key.Key_Comma): "comma",
    int(Qt.Key.Key_Period): "period", int(Qt.Key.Key_Slash): "slash", int(Qt.Key.Key_QuoteLeft): "grave",
}

_MODIFIER_KEYS = {
    Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta, Qt.Key.Key_AltGr,
    Qt.Key.Key_Super_L, Qt.Key.Key_Super_R,
}


def native_key_name(os_name: str, native_virtual_key: int) -> Optional[str]:
    """Klavye düzeninden bağımsız fiziksel tuş adını işletim sistemi tuş kodundan bulur."""
    if not native_virtual_key:
        return None
    if os_name == WINDOWS:
        from ..platform.windows.keymap import KEY_FOR_VK

        return KEY_FOR_VK.get(native_virtual_key)
    if os_name == MACOS:
        from ..platform.macos.keymap import KEY_FOR_CODE

        return KEY_FOR_CODE.get(native_virtual_key)
    return None


def modifiers_from_qt(os_name: str, mods: Qt.KeyboardModifier) -> set[str]:
    result = set()
    ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
    meta = bool(mods & Qt.KeyboardModifier.MetaModifier)
    if os_name == MACOS:  # Qt macOS'ta Command=Control, Control=Meta olarak bildirir
        ctrl, meta = meta, ctrl
    if ctrl:
        result.add("ctrl")
    if meta:
        result.add("super")
    if mods & Qt.KeyboardModifier.AltModifier:
        result.add("alt")
    if mods & Qt.KeyboardModifier.ShiftModifier:
        result.add("shift")
    return result


def hotkey_from_event(os_name: str, event: QKeyEvent) -> Optional[Hotkey]:
    key = native_key_name(os_name, event.nativeVirtualKey()) or _QT_KEYS.get(int(event.key()))
    if key is None:
        return None
    try:
        return Hotkey.of(key, *modifiers_from_qt(os_name, event.modifiers()))
    except HotkeyParseError:
        return None


class HotkeyEdit(QLineEdit):
    hotkeyChanged = Signal(str)
    recordingChanged = Signal(bool)

    PROMPT = "Yeni kısayola basın… (iptal: Esc)"

    def __init__(self, os_name: str, parent=None):
        super().__init__(parent)
        self.os_name = os_name
        self._hotkey: Optional[Hotkey] = None
        self.setReadOnly(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setPlaceholderText(self.PROMPT)

    def hotkey(self) -> Optional[Hotkey]:
        return self._hotkey

    def set_hotkey(self, hotkey: Hotkey) -> None:
        self._hotkey = hotkey
        self.setText(hotkey.display(self.os_name))

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self.clear()
        self.recordingChanged.emit(True)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        if self._hotkey is not None:
            self.setText(self._hotkey.display(self.os_name))
        self.recordingChanged.emit(False)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key = event.key()
        if key in _MODIFIER_KEYS:
            mods = modifiers_from_qt(self.os_name, event.modifiers())
            preview = Hotkey(frozenset(mods), "?").display(self.os_name).rstrip("?")
            self.setText(preview)
            return
        if key == Qt.Key.Key_Escape and event.modifiers() == Qt.KeyboardModifier.NoModifier:
            self.clearFocus()
            return
        hotkey = hotkey_from_event(self.os_name, event)
        if hotkey is None:
            return
        self.set_hotkey(hotkey)
        self.hotkeyChanged.emit(hotkey.to_string())
        self.clearFocus()
