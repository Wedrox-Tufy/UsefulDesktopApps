"""Panoyu arka planda izler.

Her iki işletim sisteminde de panonun bir "değişiklik sayacı" vardır (Windows:
``GetClipboardSequenceNumber``, macOS: ``NSPasteboard.changeCount``). Bu sayaç çok ucuz bir
çağrıdır; ``tick`` yalnızca sayaç değiştiğinde panoyu okur. Böylece boştayken CPU kullanımı
pratikte sıfırdır.
"""

from __future__ import annotations

import logging
from typing import Optional

from ..core.history import HistoryService
from ..core.privacy import CaptureDecision, CapturePolicy
from ..platform.base import ClipboardBackend

log = logging.getLogger(__name__)

DEFAULT_INTERVAL_MS = 400
MAX_READ_RETRIES = 5


class ClipboardMonitor:
    def __init__(self, backend: ClipboardBackend, history: HistoryService, policy: CapturePolicy):
        self._backend = backend
        self._history = history
        self._policy = policy
        self._last_count: Optional[int] = None
        self._own_write_count: Optional[int] = None
        self._retries = 0
        self.last_decision: Optional[CaptureDecision] = None

    def prime(self) -> None:
        """Başlangıçta panoda duran içeriği yeni kopyalanmış saymamak için sayacı kaydeder."""
        self._last_count = self._safe_count()

    def mark_own_write(self, change_count: int) -> None:
        """Uygulamanın kendi yazdığı içerik geçmişe yeniden eklenmesin."""
        self._own_write_count = change_count

    def _safe_count(self) -> Optional[int]:
        try:
            return self._backend.change_count()
        except Exception:
            log.exception("Pano sayacı okunamadı")
            return None

    def tick(self) -> Optional[CaptureDecision]:
        count = self._safe_count()
        if count is None or count == self._last_count:
            return None
        if count == self._own_write_count:
            self._last_count = count
            return None
        if self._policy.paused:
            # Duraklatılmışken kopyalananlar, devam edilince de kaydedilmemeli.
            self._last_count = count
            return self._remember(CaptureDecision(False, "paused"))

        try:
            snapshot = self._backend.read()
        except Exception:
            log.exception("Pano okunamadı")
            snapshot = None
        if snapshot is None:
            # Pano başka bir uygulama tarafından kilitli olabilir; birkaç kez yeniden dene.
            self._retries += 1
            if self._retries >= MAX_READ_RETRIES:
                self._retries = 0
                self._last_count = count
            return None
        self._retries = 0
        self._last_count = count

        decision = self._policy.evaluate(snapshot)
        if decision.record and decision.content is not None:
            self._history.add(decision.content, snapshot.source)
        else:
            log.debug("Pano değişikliği kaydedilmedi: %s", decision.reason)
        return self._remember(decision)

    def _remember(self, decision: CaptureDecision) -> CaptureDecision:
        self.last_decision = decision
        return decision
