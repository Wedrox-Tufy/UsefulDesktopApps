"""Pano geçmişi iş mantığı: ekleme, tekilleştirme, sabitleme, silme, kapasite ve süre sınırları.

Sıralama ``last_used_at`` alanına göre yapılır (en yeni en üstte). Aynı içerik yeniden
kopyalandığında yeni kayıt açılmaz; mevcut kayıt en üste taşınır. Sabitlenmiş kayıtlar kapasite
ve saklama süresi temizliğinden etkilenmez.
"""

from __future__ import annotations

import time
from typing import Callable, Iterable, Optional, Protocol

from .models import ClipContent, ClipEntry, SourceApp

DAY = 86_400


class HistoryRepository(Protocol):
    def load_all(self) -> list[ClipEntry]: ...
    def insert(self, entry: ClipEntry) -> int: ...
    def update(self, entry: ClipEntry) -> None: ...
    def delete(self, ids: Iterable[int]) -> None: ...
    def close(self) -> None: ...


Listener = Callable[[], None]


class HistoryService:
    def __init__(
        self,
        repository: HistoryRepository,
        digester: Callable[[ClipContent], bytes],
        *,
        max_entries: int = 25,
        retention_days: int = 0,
        clock: Callable[[], float] = time.time,
    ):
        self._repo = repository
        self._digest = digester
        self._clock = clock
        self.max_entries = max_entries
        self.retention_days = retention_days
        self._entries: list[ClipEntry] = []
        self._by_digest: dict[bytes, ClipEntry] = {}
        self._listeners: list[Listener] = []

    # -- Gözlemciler ------------------------------------------------------ #
    def subscribe(self, listener: Listener) -> None:
        self._listeners.append(listener)

    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    # -- Okuma ------------------------------------------------------------ #
    def load(self) -> None:
        # Aynı zaman damgasında (ör. Windows'ta kaba saat çözünürlüğü) daha yüksek id daha yenidir.
        self._entries = sorted(self._repo.load_all(), key=lambda e: (e.last_used_at, e.id or 0), reverse=True)
        self._by_digest = {e.digest: e for e in self._entries}
        self.enforce_limits(notify=False)
        self._notify()

    @property
    def entries(self) -> list[ClipEntry]:
        """En yeniden eskiye sıralı kayıtların kopyası."""
        return list(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def unpinned_count(self) -> int:
        return sum(1 for e in self._entries if not e.pinned)

    def get(self, entry_id: int) -> Optional[ClipEntry]:
        return next((e for e in self._entries if e.id == entry_id), None)

    # -- Yazma ------------------------------------------------------------ #
    def add(self, content: ClipContent, source: Optional[SourceApp] = None) -> ClipEntry:
        now = self._clock()
        digest = self._digest(content)
        entry = self._by_digest.get(digest)
        if entry is not None:
            entry.last_used_at = now
            entry.copy_count += 1
            if source is not None:
                entry.source = source
            self._repo.update(entry)
            self._move_to_top(entry)
        else:
            entry = ClipEntry(content=content, digest=digest, created_at=now, last_used_at=now, source=source)
            entry.id = self._repo.insert(entry)
            self._entries.insert(0, entry)
            self._by_digest[digest] = entry
            self.enforce_limits(notify=False)
        self._notify()
        return entry

    def touch(self, entry_id: int) -> Optional[ClipEntry]:
        """Geçmişten seçilen kaydı en üste taşır."""
        entry = self.get(entry_id)
        if entry is None:
            return None
        entry.last_used_at = self._clock()
        self._repo.update(entry)
        self._move_to_top(entry)
        self._notify()
        return entry

    def set_pinned(self, entry_id: int, pinned: bool) -> None:
        entry = self.get(entry_id)
        if entry is None or entry.pinned == pinned:
            return
        entry.pinned = pinned
        self._repo.update(entry)
        if not pinned:
            self.enforce_limits(notify=False)
        self._notify()

    def delete(self, entry_id: int) -> None:
        entry = self.get(entry_id)
        if entry is None:
            return
        self._remove([entry])
        self._notify()

    def clear(self, include_pinned: bool = False) -> int:
        victims = [e for e in self._entries if include_pinned or not e.pinned]
        self._remove(victims)
        self._notify()
        return len(victims)

    def configure(self, max_entries: int, retention_days: int) -> None:
        self.max_entries = max_entries
        self.retention_days = retention_days
        self.enforce_limits()

    def enforce_limits(self, notify: bool = True) -> int:
        """Süresi dolan ve kapasiteyi aşan sabitlenmemiş kayıtları siler."""
        victims: list[ClipEntry] = []
        if self.retention_days > 0:
            cutoff = self._clock() - self.retention_days * DAY
            victims += [e for e in self._entries if not e.pinned and e.last_used_at < cutoff]
        expired = {id(v) for v in victims}
        survivors = [e for e in self._entries if not e.pinned and id(e) not in expired]
        if len(survivors) > self.max_entries:
            victims += survivors[self.max_entries:]
        if victims:
            self._remove(victims)
            if notify:
                self._notify()
        return len(victims)

    # -- Yardımcılar ------------------------------------------------------ #
    def _move_to_top(self, entry: ClipEntry) -> None:
        self._entries.remove(entry)
        self._entries.insert(0, entry)

    def _remove(self, victims: list[ClipEntry]) -> None:
        if not victims:
            return
        ids = {id(v) for v in victims}
        self._entries = [e for e in self._entries if id(e) not in ids]
        for v in victims:
            self._by_digest.pop(v.digest, None)
        self._repo.delete([v.id for v in victims if v.id is not None])
