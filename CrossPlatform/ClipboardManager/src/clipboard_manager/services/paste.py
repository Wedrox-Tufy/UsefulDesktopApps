"""Geçmişten seçilen içeriği önceki uygulamaya yapıştırma akışı.

1. Pencere açılmadan önce odaktaki uygulama/pencere kaydedilir (``begin``).
2. Kullanıcı bir kayıt seçince içerik panoya yazılır ve kayıt en üste taşınır.
3. Seçim penceresi gizlenir, önceki uygulamanın odağı geri yüklenir.
4. Kısa bir gecikmeden sonra (odak değişiminin tamamlanması için) Ctrl+V / ⌘V gönderilir.
"""

from __future__ import annotations

import enum
import logging
from typing import Any, Callable, Optional

from ..core.history import HistoryService
from ..core.settings import Settings
from ..platform.base import PlatformServices

log = logging.getLogger(__name__)

PASTE_DELAY_MS = 120

Scheduler = Callable[[int, Callable[[], None]], None]


class PasteResult(enum.Enum):
    PASTED = "pasted"  # yapıştırma tuşu gönderildi
    COPIED = "copied"  # yalnızca panoya kopyalandı (ayar gereği)
    NEEDS_PERMISSION = "needs_permission"  # panoya kopyalandı, yapıştırma izni yok
    MISSING = "missing"  # kayıt bulunamadı


class PasteController:
    def __init__(
        self,
        services: PlatformServices,
        history: HistoryService,
        settings: Callable[[], Settings],
        scheduler: Scheduler,
        on_own_write: Callable[[int], None],
    ):
        self._services = services
        self._history = history
        self._settings = settings
        self._schedule = scheduler
        self._on_own_write = on_own_write
        self._target: Optional[Any] = None

    def begin(self) -> None:
        """Seçim penceresi açılmadan hemen önce çağrılır."""
        try:
            self._target = self._services.focus.capture()
        except Exception:
            log.exception("Odaktaki pencere alınamadı")
            self._target = None

    def cancel(self, restore_focus: bool = True) -> None:
        """Pencere seçim yapılmadan kapandı."""
        target, self._target = self._target, None
        if restore_focus and target is not None:
            self._restore(target)

    def paste(self, entry_id: int, hide_window: Callable[[], None]) -> PasteResult:
        entry = self._history.get(entry_id)
        if entry is None:
            return PasteResult.MISSING

        count = self._services.clipboard.write(entry.content)
        self._on_own_write(count)
        self._history.touch(entry_id)

        hide_window()
        target, self._target = self._target, None
        if target is not None:
            self._restore(target)

        if not self._settings().paste_on_select:
            return PasteResult.COPIED
        if not self._services.permissions.can_paste():
            return PasteResult.NEEDS_PERMISSION
        self._schedule(PASTE_DELAY_MS, self._send_paste)
        return PasteResult.PASTED

    def _restore(self, target: Any) -> None:
        try:
            self._services.focus.restore(target)
        except Exception:
            log.exception("Önceki pencerenin odağı geri yüklenemedi")

    def _send_paste(self) -> None:
        try:
            self._services.paste.send_paste()
        except Exception:
            log.exception("Yapıştırma tuşu gönderilemedi")
