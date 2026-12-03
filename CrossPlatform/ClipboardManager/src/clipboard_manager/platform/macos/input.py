"""macOS'ta uygulama odağı, otomatik yapıştırma ve erişilebilirlik izni."""

from __future__ import annotations

import os
from typing import Any, Optional

import Quartz
from AppKit import (
    NSApplication,
    NSApplicationActivateIgnoringOtherApps,
    NSApplicationActivationPolicyAccessory,
    NSURL,
    NSWorkspace,
)

from ..base import FocusBackend, PasteBackend, PermissionsBackend
from .keymap import KEY_CODES

ACCESSIBILITY_SETTINGS_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"


def make_accessory_app() -> None:
    """Dock simgesi göstermeyen, yalnızca menü çubuğunda yaşayan uygulama (LSUIElement)."""
    NSApplication.sharedApplication().setActivationPolicy_(NSApplicationActivationPolicyAccessory)


class MacFocusBackend(FocusBackend):
    def capture(self) -> Optional[Any]:
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        if app is None or app.processIdentifier() == os.getpid():
            return None
        return app

    def restore(self, target: Any) -> bool:
        if target is None or target.isTerminated():
            return False
        return bool(target.activateWithOptions_(NSApplicationActivateIgnoringOtherApps))

    def activate_self(self, window_id: int) -> None:
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)


class MacPasteBackend(PasteBackend):
    def send_paste(self) -> None:
        source = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateCombinedSessionState)
        v = KEY_CODES["v"]
        for key_down in (True, False):
            event = Quartz.CGEventCreateKeyboardEvent(source, v, key_down)
            Quartz.CGEventSetFlags(event, Quartz.kCGEventFlagMaskCommand)
            Quartz.CGEventPost(Quartz.kCGAnnotatedSessionEventTap, event)


class MacPermissions(PermissionsBackend):
    paste_permission_help = (
        "Seçilen içeriği otomatik yapıştırmak için Clipboard Manager'a "
        "Sistem Ayarları › Gizlilik ve Güvenlik › Erişilebilirlik bölümünden izin verin. "
        "İzin verilene kadar içerik yalnızca panoya kopyalanır; ⌘V ile yapıştırabilirsiniz."
    )

    def can_paste(self) -> bool:
        from ApplicationServices import AXIsProcessTrusted

        return bool(AXIsProcessTrusted())

    def request_paste_permission(self) -> None:
        from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt

        if not AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True}):
            NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(ACCESSIBILITY_SETTINGS_URL))
