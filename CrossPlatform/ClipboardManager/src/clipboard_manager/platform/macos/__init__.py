"""macOS platform servisleri (AppKit/Quartz için PyObjC, Carbon kısayolları için ctypes)."""

from __future__ import annotations

from typing import Sequence

from ...core.osinfo import MACOS
from ..autostart_files import LaunchAgentAutostart
from ..base import PlatformServices


def create_services(launch_command: Sequence[str]) -> PlatformServices:
    from ... import BUNDLE_ID
    from .clipboard import MacClipboardBackend
    from .hotkey import MacHotkeyBackend
    from .input import MacFocusBackend, MacPasteBackend, MacPermissions, make_accessory_app

    return PlatformServices(
        os_name=MACOS,
        clipboard=MacClipboardBackend(),
        hotkeys=MacHotkeyBackend(),
        focus=MacFocusBackend(),
        paste=MacPasteBackend(),
        autostart=LaunchAgentAutostart(BUNDLE_ID, launch_command),
        permissions=MacPermissions(),
        prepare_app=make_accessory_app,
    )
