"""Bir pano değişikliğinin geçmişe kaydedilip kaydedilmeyeceğine karar verir."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional

from .models import ClipboardSnapshot, ClipContent
from .settings import Settings


@dataclass(frozen=True)
class CaptureDecision:
    record: bool
    reason: str
    content: Optional[ClipContent] = None


class CapturePolicy:
    """Takip duraklatma, hassas içerik, hariç uygulama ve boyut kurallarını uygular."""

    def __init__(self, settings: Callable[[], Settings], clock: Callable[[], float] = time.time):
        self._settings = settings
        self._clock = clock
        self._paused_until: Optional[float] = None

    # -- Duraklatma ------------------------------------------------------- #
    def pause_for(self, seconds: float) -> None:
        self._paused_until = self._clock() + seconds

    def clear_timed_pause(self) -> None:
        self._paused_until = None

    @property
    def paused_until(self) -> Optional[float]:
        if self._paused_until is not None and self._clock() >= self._paused_until:
            self._paused_until = None
        return self._paused_until

    @property
    def paused(self) -> bool:
        return self._settings().tracking_paused or self.paused_until is not None

    # -- Karar ------------------------------------------------------------ #
    def evaluate(self, snapshot: ClipboardSnapshot) -> CaptureDecision:
        settings = self._settings()
        if self.paused:
            return CaptureDecision(False, "paused")
        if snapshot.transient:
            return CaptureDecision(False, "transient")
        if snapshot.sensitive and settings.ignore_sensitive:
            return CaptureDecision(False, "sensitive")
        if snapshot.source is not None and any(
            snapshot.source.matches(rule) for rule in settings.excluded_apps
        ):
            return CaptureDecision(False, "excluded_app")
        content = snapshot.primary()
        if content is None:
            return CaptureDecision(False, "unsupported")
        if content.is_empty():
            return CaptureDecision(False, "empty")
        if content.size_bytes > settings.max_item_bytes:
            return CaptureDecision(False, "too_large")
        return CaptureDecision(True, "ok", content)
