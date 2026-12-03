"""Klavye kısayolu modeli, ayrıştırma, gösterim ve çakışma kontrolü.

Kısayollar platformdan bağımsız bir metin biçiminde saklanır: ``ctrl+shift+v``.
Değiştirici adları: ``ctrl``, ``alt`` (macOS'ta Option), ``shift``, ``super``
(Windows'ta Win tuşu, macOS'ta Command).
"""

from __future__ import annotations

import string
from dataclasses import dataclass
from typing import Iterable

from .osinfo import MACOS, WINDOWS

MODIFIER_ORDER = ("ctrl", "alt", "shift", "super")

_MODIFIER_ALIASES = {
    "ctrl": "ctrl", "control": "ctrl", "ctl": "ctrl", "⌃": "ctrl",
    "alt": "alt", "option": "alt", "opt": "alt", "⌥": "alt",
    "shift": "shift", "⇧": "shift",
    "super": "super", "win": "super", "windows": "super", "meta": "super",
    "cmd": "super", "command": "super", "⌘": "super",
}

FUNCTION_KEYS = tuple(f"f{i}" for i in range(1, 21))
NAMED_KEYS = (
    "space", "tab", "escape", "insert", "delete", "home", "end", "pageup", "pagedown",
    "up", "down", "left", "right",
    "minus", "equal", "bracketleft", "bracketright", "backslash", "semicolon",
    "quote", "comma", "period", "slash", "grave",
)
LETTER_KEYS = tuple(string.ascii_lowercase)
DIGIT_KEYS = tuple(string.digits)
VALID_KEYS = frozenset(LETTER_KEYS + DIGIT_KEYS + FUNCTION_KEYS + NAMED_KEYS)

_KEY_ALIASES = {
    "spacebar": "space", "esc": "escape", "ins": "insert", "del": "delete", "pgup": "pageup",
    "pgdn": "pagedown", "pagedn": "pagedown", "-": "minus", "=": "equal",
    "[": "bracketleft", "]": "bracketright", "\\": "backslash", ";": "semicolon",
    "'": "quote", ",": "comma", ".": "period", "/": "slash", "`": "grave",
}

_KEY_DISPLAY = {
    "space": "Space", "tab": "Tab", "escape": "Esc", "insert": "Insert", "delete": "Delete", "home": "Home",
    "end": "End", "pageup": "PageUp", "pagedown": "PageDown", "up": "↑", "down": "↓",
    "left": "←", "right": "→", "minus": "-", "equal": "=", "bracketleft": "[",
    "bracketright": "]", "backslash": "\\", "semicolon": ";", "quote": "'", "comma": ",",
    "period": ".", "slash": "/", "grave": "`",
}

_MAC_SYMBOLS = {"ctrl": "⌃", "alt": "⌥", "shift": "⇧", "super": "⌘"}
_WIN_NAMES = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "super": "Win"}


class HotkeyParseError(ValueError):
    pass


@dataclass(frozen=True)
class Hotkey:
    modifiers: frozenset[str]
    key: str

    @classmethod
    def parse(cls, text: str) -> "Hotkey":
        parts = [p.strip().lower() for p in text.replace(" ", "").split("+")]
        # "ctrl++" gibi artı tuşu desteklenmiyor; boş parçalar hata.
        if not parts or any(not p for p in parts):
            raise HotkeyParseError(f"Geçersiz kısayol: {text!r}")
        *mods, key = parts
        modifiers = set()
        for mod in mods:
            if mod not in _MODIFIER_ALIASES:
                raise HotkeyParseError(f"Bilinmeyen değiştirici tuş: {mod!r}")
            modifiers.add(_MODIFIER_ALIASES[mod])
        if key in _MODIFIER_ALIASES:
            raise HotkeyParseError("Kısayol bir değiştirici olmayan tuşla bitmeli.")
        key = _KEY_ALIASES.get(key, key)
        if key not in VALID_KEYS:
            raise HotkeyParseError(f"Desteklenmeyen tuş: {key!r}")
        return cls(frozenset(modifiers), key)

    @classmethod
    def of(cls, key: str, *modifiers: str) -> "Hotkey":
        return cls.parse("+".join((*modifiers, key)))

    def ordered_modifiers(self) -> list[str]:
        return [m for m in MODIFIER_ORDER if m in self.modifiers]

    def to_string(self) -> str:
        return "+".join([*self.ordered_modifiers(), self.key])

    def display(self, os_name: str) -> str:
        key = _KEY_DISPLAY.get(self.key, self.key.upper())
        if os_name == MACOS:
            return "".join(_MAC_SYMBOLS[m] for m in self.ordered_modifiers()) + key
        return "+".join([*(_WIN_NAMES[m] for m in self.ordered_modifiers()), key])

    def __str__(self) -> str:
        return self.to_string()


def default_hotkey(os_name: str) -> Hotkey:
    if os_name == MACOS:
        # ⌃⌘V: ⌘⇧V birçok uygulamada "biçimsiz yapıştır", ⌘⇧C Chrome geliştirici araçları,
        # ⌥⌘V Finder'da "taşı" olarak kullanılır. ⌃⌘V sistem ve yaygın uygulamalarla çakışmaz.
        return Hotkey.of("v", "ctrl", "super")
    return Hotkey.of("v", "ctrl", "shift")


@dataclass(frozen=True)
class HotkeyIssue:
    level: str  # "error" -> kaydedilemez, "warning" -> kaydedilebilir ama uyarılır
    message: str


ERROR = "error"
WARNING = "warning"


def _hk(*specs: str) -> frozenset[Hotkey]:
    return frozenset(Hotkey.parse(s) for s in specs)


# İşletim sisteminin ayırdığı ve uygulamaların alamadığı/almaması gereken kısayollar.
_RESERVED = {
    WINDOWS: _hk(
        "super+v", "super+l", "super+d", "super+e", "super+r", "super+tab", "super+space",
        "super+period", "super+semicolon", "super+shift+s", "super+i", "super+a", "super+x",
        "super+s", "super+m", "super+up", "super+down", "super+left", "super+right",
        "alt+tab", "alt+f4", "ctrl+alt+delete", "ctrl+shift+delete", "alt+space",
        "ctrl+shift+escape",
    ),
    MACOS: _hk(
        "super+space", "ctrl+space", "super+tab", "super+q", "super+w", "super+h",
        "super+m", "super+shift+3", "super+shift+4", "super+shift+5", "ctrl+super+q",
        "ctrl+super+space", "ctrl+super+f", "super+alt+escape", "super+alt+d",
        "super+shift+q", "ctrl+up", "ctrl+down", "ctrl+left", "ctrl+right",
    ),
}

_COMMON_APP_KEYS = set("acvxzysfpnotwqrb")


def check_hotkey(hotkey: Hotkey, os_name: str) -> list[HotkeyIssue]:
    """Kısayolu kurallara ve bilinen sistem kısayollarına göre denetler."""
    issues: list[HotkeyIssue] = []
    is_fkey = hotkey.key in FUNCTION_KEYS
    if not hotkey.modifiers and not is_fkey:
        issues.append(HotkeyIssue(ERROR, "Kısayolda en az bir değiştirici tuş (Ctrl, Alt, …) olmalı."))
    elif hotkey.modifiers == {"shift"} and not is_fkey:
        issues.append(HotkeyIssue(ERROR, "Yalnızca Shift ile oluşan kısayollar yazmayı engeller."))

    if hotkey in _RESERVED.get(os_name, frozenset()):
        issues.append(HotkeyIssue(ERROR, "Bu kısayol işletim sistemi tarafından kullanılıyor."))

    # Ctrl+C / ⌘V gibi tek değiştiricili yaygın uygulama kısayolları.
    primary = "super" if os_name == MACOS else "ctrl"
    if hotkey.modifiers == {primary} and hotkey.key in _COMMON_APP_KEYS:
        issues.append(HotkeyIssue(ERROR, "Bu kısayol neredeyse tüm uygulamalarda kullanılıyor (kopyala, yapıştır, kaydet…)."))
    elif os_name == MACOS and hotkey == Hotkey.of("v", "super", "shift"):
        issues.append(HotkeyIssue(WARNING, "⌘⇧V birçok uygulamada \"biçimsiz yapıştır\" için kullanılır."))
    elif os_name == WINDOWS and hotkey.modifiers == {"alt"}:
        issues.append(HotkeyIssue(WARNING, "Alt + harf kısayolları uygulama menülerini açmak için kullanılır."))
    elif not hotkey.modifiers and is_fkey:
        issues.append(HotkeyIssue(WARNING, "Tek başına F tuşu, uygulamalardaki kısayollarla çakışabilir."))
    return issues


def has_errors(issues: Iterable[HotkeyIssue]) -> bool:
    return any(i.level == ERROR for i in issues)
