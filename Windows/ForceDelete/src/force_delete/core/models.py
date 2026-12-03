"""Çekirdeğin paylaştığı veri tipleri."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class LockerKind(str, Enum):
    APP = "app"              # pencereli normal program
    CONSOLE = "console"      # komut satırı programı
    EXPLORER = "explorer"    # Windows Gezgini
    SERVICE = "service"      # Windows hizmeti
    CRITICAL = "critical"    # sistem için kritik süreç
    OTHER = "other"


@dataclass(frozen=True)
class Locker:
    """Dosyayı açık tutan bir süreç. ``start_time`` PID yeniden kullanımına karşı kimlik doğrulamasıdır."""

    pid: int
    start_time: int
    name: str
    kind: LockerKind
    exe: str | None = None
    service: str = ""

    @property
    def key(self) -> tuple[int, int]:
        return (self.pid, self.start_time)

    @property
    def label(self) -> str:
        return f"{self.name} ({self.service})" if self.service else self.name


class Status(str, Enum):
    DELETED = "deleted"
    RECYCLED = "recycled"
    SCHEDULED = "scheduled"          # yeniden başlatınca silinecek
    NOT_FOUND = "not_found"
    LOCKED = "locked"
    ACCESS_DENIED = "access_denied"
    NEEDS_ADMIN = "needs_admin"
    NEEDS_PERMANENT = "needs_permanent"  # Geri Dönüşüm Kutusu bu öğeyi alamıyor
    PROTECTED = "protected"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def ok(self) -> bool:
        return self in (Status.DELETED, Status.RECYCLED, Status.SCHEDULED, Status.NOT_FOUND)


@dataclass
class Inspection:
    """Silmeden önce bir öğe hakkında toplanan bilgi."""

    path: str                       # kullanıcıya gösterilen yol
    exists: bool
    is_dir: bool = False
    protected: str | None = None    # korunuyorsa nedeni
    recycle_problem: str | None = None  # Geri Dönüşüm Kutusu'na taşınamıyorsa nedeni
    lockers: list[Locker] = field(default_factory=list)
    files_scanned: int = 0
    scan_truncated: bool = False


@dataclass
class Result:
    path: str
    status: Status
    message: str = ""
    lockers: list[Locker] = field(default_factory=list)
    remaining: int = 0              # kalıcı silmede silinemeyen öğe sayısı

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "status": self.status.value,
            "message": self.message,
            "remaining": self.remaining,
            "lockers": [{"pid": lk.pid, "name": lk.name, "kind": lk.kind.value, "exe": lk.exe,
                         "service": lk.service} for lk in self.lockers],
        }
