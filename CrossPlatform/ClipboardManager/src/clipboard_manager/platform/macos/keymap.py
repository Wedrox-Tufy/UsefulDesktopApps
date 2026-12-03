"""Kısayol tuş adlarının macOS sanal tuş kodlarına (kVK_*, Carbon Events.h) eşlenmesi. Saf Python.

Not: Harf/rakam kodları ANSI klavyedeki fiziksel konumlardır.
"""

from __future__ import annotations

from ...core.hotkey import Hotkey

CMD_KEY = 0x0100
SHIFT_KEY = 0x0200
OPTION_KEY = 0x0800
CONTROL_KEY = 0x1000

MODIFIER_FLAGS = {"super": CMD_KEY, "shift": SHIFT_KEY, "alt": OPTION_KEY, "ctrl": CONTROL_KEY}

KEY_CODES: dict[str, int] = {
    "a": 0x00, "s": 0x01, "d": 0x02, "f": 0x03, "h": 0x04, "g": 0x05, "z": 0x06, "x": 0x07,
    "c": 0x08, "v": 0x09, "b": 0x0B, "q": 0x0C, "w": 0x0D, "e": 0x0E, "r": 0x0F, "y": 0x10,
    "t": 0x11, "1": 0x12, "2": 0x13, "3": 0x14, "4": 0x15, "6": 0x16, "5": 0x17, "equal": 0x18,
    "9": 0x19, "7": 0x1A, "minus": 0x1B, "8": 0x1C, "0": 0x1D, "bracketright": 0x1E, "o": 0x1F,
    "u": 0x20, "bracketleft": 0x21, "i": 0x22, "p": 0x23, "l": 0x25, "j": 0x26, "quote": 0x27,
    "k": 0x28, "semicolon": 0x29, "backslash": 0x2A, "comma": 0x2B, "slash": 0x2C, "n": 0x2D,
    "m": 0x2E, "period": 0x2F, "grave": 0x32,
    "tab": 0x30, "space": 0x31, "escape": 0x35,
    "f1": 0x7A, "f2": 0x78, "f3": 0x63, "f4": 0x76, "f5": 0x60, "f6": 0x61, "f7": 0x62,
    "f8": 0x64, "f9": 0x65, "f10": 0x6D, "f11": 0x67, "f12": 0x6F, "f13": 0x69, "f14": 0x6B,
    "f15": 0x71, "f16": 0x6A, "f17": 0x40, "f18": 0x4F, "f19": 0x50, "f20": 0x5A,
    "insert": 0x72, "home": 0x73, "pageup": 0x74, "delete": 0x75, "end": 0x77, "pagedown": 0x79,
    "left": 0x7B, "right": 0x7C, "down": 0x7D, "up": 0x7E,
}

KEY_FOR_CODE = {code: name for name, code in KEY_CODES.items()}


def to_native(hotkey: Hotkey) -> tuple[int, int]:
    """(Carbon değiştiricileri, sanal tuş kodu)"""
    mods = 0
    for m in hotkey.modifiers:
        mods |= MODIFIER_FLAGS[m]
    return mods, KEY_CODES[hotkey.key]
