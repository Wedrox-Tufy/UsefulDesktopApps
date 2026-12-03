"""Qt tabanlı genel arka uç.

Hedef platformlar Windows ve macOS'tur; bu arka uç Linux'ta geliştirme ve arayüz testleri
için vardır. Genel kısayol ve otomatik yapıştırma desteklenmez; geçmiş penceresi tepsi
simgesinden açılır.
"""

from __future__ import annotations

from typing import Optional, Sequence

from ..core.models import ClipboardSnapshot, ClipContent, TextContent
from ..core.osinfo import OTHER
from .autostart_files import XdgAutostart
from .base import (
    ClipboardBackend,
    DefaultPermissions,
    NullFocusBackend,
    NullHotkeyBackend,
    NullPasteBackend,
    PlatformServices,
)

# KDE ve bazı şifre yöneticilerinin (KeePassXC) kullandığı "gizli içerik" işareti.
_KDE_PASSWORD_HINT = "x-kde-passwordManagerHint"


class QtClipboardBackend(ClipboardBackend):
    def __init__(self) -> None:
        self._count = 0
        self._clipboard = None

    def _cb(self):
        if self._clipboard is None:
            from PySide6.QtGui import QGuiApplication

            self._clipboard = QGuiApplication.clipboard()
            self._clipboard.dataChanged.connect(self._bump)
        return self._clipboard

    def _bump(self) -> None:
        self._count += 1

    def change_count(self) -> int:
        self._cb()
        return self._count

    def read(self) -> Optional[ClipboardSnapshot]:
        mime = self._cb().mimeData()
        if mime is None:
            return ClipboardSnapshot()
        sensitive = mime.hasFormat(_KDE_PASSWORD_HINT) and bytes(mime.data(_KDE_PASSWORD_HINT)) == b"secret"
        contents = (TextContent(mime.text()),) if mime.hasText() else ()
        return ClipboardSnapshot(contents=contents, sensitive=sensitive)

    def write(self, content: ClipContent) -> int:
        if isinstance(content, TextContent):
            self._cb().setText(content.text)
        return self._count


def create_services(launch_command: Sequence[str]) -> PlatformServices:
    from .. import APP_NAME

    return PlatformServices(
        os_name=OTHER,
        clipboard=QtClipboardBackend(),
        hotkeys=NullHotkeyBackend(),
        focus=NullFocusBackend(),
        paste=NullPasteBackend(),
        autostart=XdgAutostart(APP_NAME, launch_command),
        permissions=DefaultPermissions(),
    )
