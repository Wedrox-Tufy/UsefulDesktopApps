"""Testlerde kullanılan sahte platform arka uçları."""

from __future__ import annotations

from typing import Any, Callable, Optional

from clipboard_manager.core.hotkey import Hotkey
from clipboard_manager.core.models import ClipboardSnapshot, ClipContent, SourceApp, TextContent
from clipboard_manager.platform.base import (
    AutostartBackend,
    ClipboardBackend,
    FocusBackend,
    HotkeyBackend,
    HotkeyConflictError,
    PasteBackend,
    PermissionsBackend,
    PlatformServices,
)


class FakeClipboard(ClipboardBackend):
    def __init__(self) -> None:
        self.count = 0
        self.snapshot = ClipboardSnapshot()
        self.busy = False
        self.writes: list[ClipContent] = []

    def copy(self, text: str, source: Optional[SourceApp] = None, sensitive=False, transient=False) -> None:
        """Kullanıcının başka bir uygulamada kopyalamasını taklit eder."""
        self.count += 1
        self.snapshot = ClipboardSnapshot((TextContent(text),), source, sensitive, transient)

    def change_count(self) -> int:
        return self.count

    def read(self) -> Optional[ClipboardSnapshot]:
        return None if self.busy else self.snapshot

    def write(self, content: ClipContent) -> int:
        self.writes.append(content)
        self.count += 1
        self.snapshot = ClipboardSnapshot((content,))
        return self.count


class FakeHotkeys(HotkeyBackend):
    def __init__(self) -> None:
        self.current: Optional[Hotkey] = None
        self.callback: Optional[Callable[[], None]] = None
        self.taken: set[Hotkey] = set()  # "başka uygulamaların" kullandığı kısayollar

    def register(self, hotkey: Hotkey, callback: Callable[[], None]) -> None:
        if hotkey in self.taken:
            raise HotkeyConflictError("taken")
        self.current, self.callback = hotkey, callback

    def unregister(self) -> None:
        self.current = None

    def press(self) -> None:
        if self.current is not None and self.callback is not None:
            self.callback()


class FakeFocus(FocusBackend):
    def __init__(self) -> None:
        self.foreground: Any = "editor-window"
        self.restored: list[Any] = []
        self.activated: list[int] = []

    def capture(self) -> Optional[Any]:
        return self.foreground

    def restore(self, target: Any) -> bool:
        self.restored.append(target)
        return True

    def activate_self(self, window_id: int) -> None:
        self.activated.append(window_id)


class FakePaste(PasteBackend):
    def __init__(self) -> None:
        self.count = 0

    def send_paste(self) -> None:
        self.count += 1


class FakeAutostart(AutostartBackend):
    def __init__(self) -> None:
        self.enabled = False

    def is_enabled(self) -> bool:
        return self.enabled

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled


class FakePermissions(PermissionsBackend):
    def __init__(self, granted: bool = True) -> None:
        self.granted = granted
        self.requested = 0

    def can_paste(self) -> bool:
        return self.granted

    def request_paste_permission(self) -> None:
        self.requested += 1


def fake_services(os_name: str = "windows") -> PlatformServices:
    return PlatformServices(
        os_name=os_name,
        clipboard=FakeClipboard(),
        hotkeys=FakeHotkeys(),
        focus=FakeFocus(),
        paste=FakePaste(),
        autostart=FakeAutostart(),
        permissions=FakePermissions(),
    )


class Clock:
    def __init__(self, now: float = 1_700_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds
