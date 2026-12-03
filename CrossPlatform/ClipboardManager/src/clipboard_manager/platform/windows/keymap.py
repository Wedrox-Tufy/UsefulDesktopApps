"""Kısayol tuş adlarının Windows sanal tuş kodlarına (VK) eşlenmesi. Saf Python."""

from __future__ import annotations

import string

from ...core.hotkey import Hotkey

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

MODIFIER_FLAGS = {"alt": MOD_ALT, "ctrl": MOD_CONTROL, "shift": MOD_SHIFT, "super": MOD_WIN}

VK_CODES: dict[str, int] = {
    **{c: ord(c.upper()) for c in string.ascii_lowercase},
    **{d: ord(d) for d in string.digits},
    **{f"f{i}": 0x70 + i - 1 for i in range(1, 21)},
    "space": 0x20, "tab": 0x09, "escape": 0x1B, "insert": 0x2D, "delete": 0x2E,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "semicolon": 0xBA, "equal": 0xBB, "comma": 0xBC, "minus": 0xBD, "period": 0xBE,
    "slash": 0xBF, "grave": 0xC0, "bracketleft": 0xDB, "backslash": 0xDC,
    "bracketright": 0xDD, "quote": 0xDE,
}

KEY_FOR_VK = {vk: name for name, vk in VK_CODES.items()}


def to_native(hotkey: Hotkey) -> tuple[int, int]:
    """(RegisterHotKey değiştiricileri, VK kodu)"""
    mods = 0
    for m in hotkey.modifiers:
        mods |= MODIFIER_FLAGS[m]
    return mods, VK_CODES[hotkey.key]
