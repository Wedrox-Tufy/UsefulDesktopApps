"""Windows platform servisleri (Win32 API, ctypes)."""

from __future__ import annotations

from typing import Sequence

from ...core.osinfo import WINDOWS
from ..base import DefaultPermissions, PlatformServices


def create_services(launch_command: Sequence[str]) -> PlatformServices:
    from ... import APP_NAME
    from .autostart import WindowsAutostart
    from .clipboard import WindowsClipboardBackend
    from .hotkey import WindowsHotkeyBackend
    from .input import WindowsFocusBackend, WindowsPasteBackend

    permissions = DefaultPermissions()
    permissions.paste_permission_help = (
        "Yönetici olarak çalışan pencerelere, Clipboard Manager da yönetici olarak "
        "çalışmıyorsa otomatik yapıştırma yapılamaz (Windows UIPI kısıtı)."
    )
    return PlatformServices(
        os_name=WINDOWS,
        clipboard=WindowsClipboardBackend(),
        hotkeys=WindowsHotkeyBackend(),
        focus=WindowsFocusBackend(),
        paste=WindowsPasteBackend(),
        autostart=WindowsAutostart(APP_NAME, launch_command),
        permissions=permissions,
    )
