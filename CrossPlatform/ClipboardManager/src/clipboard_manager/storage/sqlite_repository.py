"""SQLite tabanlı, içerikleri şifreleyerek saklayan geçmiş deposu.

Düz metin olarak yalnızca tür, boyut, zaman damgaları ve sabitleme bilgisi tutulur. İçerik ve
kaynak uygulama bilgisi AES-GCM ile şifrelenir. ``secure_delete`` açık olduğundan silinen
kayıtların verisi diskte sıfırlarla üzerine yazılır.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Iterable

from ..core.models import ClipEntry, ContentKind, SourceApp, decode_content
from .crypto import Cipher, DecryptionError, restrict_to_owner

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1

_MIGRATIONS = {
    1: """
        CREATE TABLE entries (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            kind          TEXT    NOT NULL,
            digest        BLOB    NOT NULL UNIQUE,
            payload       BLOB    NOT NULL,
            meta          BLOB,
            size          INTEGER NOT NULL,
            pinned        INTEGER NOT NULL DEFAULT 0,
            copy_count    INTEGER NOT NULL DEFAULT 1,
            created_at    REAL    NOT NULL,
            last_used_at  REAL    NOT NULL
        );
        CREATE INDEX idx_entries_last_used ON entries(last_used_at DESC);
    """,
}


class SqliteHistoryRepository:
    def __init__(self, path: Path | str, cipher: Cipher):
        self._cipher = cipher
        self._path = str(path)
        if self._path != ":memory:":
            Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._path)
        self._conn.execute("PRAGMA secure_delete = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA synchronous = NORMAL")
        self._migrate()
        if self._path != ":memory:":
            for suffix in ("", "-wal", "-shm"):
                p = Path(self._path + suffix)
                if p.exists():
                    restrict_to_owner(p)

    # -- Şema ------------------------------------------------------------- #
    def _migrate(self) -> None:
        version = self._conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError(
                f"Veritabanı daha yeni bir sürümle oluşturulmuş (şema {version}); uygulamayı güncelleyin."
            )
        for target in range(version + 1, SCHEMA_VERSION + 1):
            with self._conn:
                self._conn.executescript(_MIGRATIONS[target])
                self._conn.execute(f"PRAGMA user_version = {target}")

    # -- Kodlama ---------------------------------------------------------- #
    @staticmethod
    def _aad(kind: str, field: str) -> bytes:
        return f"{kind}/{field}".encode()

    def _encode_meta(self, entry: ClipEntry) -> bytes | None:
        if entry.source is None:
            return None
        raw = json.dumps({"id": entry.source.identifier, "name": entry.source.name}).encode()
        return self._cipher.encrypt(raw, self._aad(entry.kind.value, "meta"))

    def _decode_meta(self, kind: str, blob: bytes | None) -> SourceApp | None:
        if not blob:
            return None
        data = json.loads(self._cipher.decrypt(blob, self._aad(kind, "meta")))
        return SourceApp(identifier=data.get("id", ""), name=data.get("name", ""))

    # -- Depo arayüzü ----------------------------------------------------- #
    def load_all(self) -> list[ClipEntry]:
        rows = self._conn.execute(
            "SELECT id, kind, digest, payload, meta, pinned, copy_count, created_at, last_used_at "
            "FROM entries ORDER BY last_used_at DESC, id DESC"
        ).fetchall()
        entries: list[ClipEntry] = []
        broken: list[int] = []
        for row_id, kind, digest, payload, meta, pinned, copy_count, created, used in rows:
            try:
                ContentKind(kind)
                content = decode_content(kind, self._cipher.decrypt(payload, self._aad(kind, "payload")))
                source = self._decode_meta(kind, meta)
            except (ValueError, KeyError, DecryptionError) as exc:
                log.warning("Kayıt %s okunamadı, siliniyor: %s", row_id, exc)
                broken.append(row_id)
                continue
            entries.append(
                ClipEntry(
                    id=row_id, content=content, digest=bytes(digest), created_at=created,
                    last_used_at=used, pinned=bool(pinned), copy_count=copy_count, source=source,
                )
            )
        if broken:
            self.delete(broken)
        return entries

    def insert(self, entry: ClipEntry) -> int:
        kind = entry.kind.value
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO entries (kind, digest, payload, meta, size, pinned, copy_count, created_at, last_used_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    kind, entry.digest,
                    self._cipher.encrypt(entry.content.to_bytes(), self._aad(kind, "payload")),
                    self._encode_meta(entry), entry.content.size_bytes, int(entry.pinned),
                    entry.copy_count, entry.created_at, entry.last_used_at,
                ),
            )
        return int(cur.lastrowid)

    def update(self, entry: ClipEntry) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE entries SET pinned = ?, copy_count = ?, last_used_at = ?, meta = ? WHERE id = ?",
                (int(entry.pinned), entry.copy_count, entry.last_used_at, self._encode_meta(entry), entry.id),
            )

    def delete(self, ids: Iterable[int]) -> None:
        ids = list(ids)
        if not ids:
            return
        with self._conn:
            self._conn.executemany("DELETE FROM entries WHERE id = ?", [(i,) for i in ids])

    def count(self) -> int:
        return self._conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]

    def compact(self) -> None:
        """Toplu silmeden sonra WAL dosyasını boşaltır ve dosyayı küçültür."""
        self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self._conn.execute("VACUUM")

    def close(self) -> None:
        if self._conn is None:
            return
        try:
            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            self._conn.close()
            self._conn = None


class InMemoryHistoryRepository:
    """Testler ve geçici kullanım için."""

    def __init__(self):
        self.rows: dict[int, ClipEntry] = {}
        self._next = 1

    def load_all(self) -> list[ClipEntry]:
        return list(self.rows.values())

    def insert(self, entry: ClipEntry) -> int:
        entry_id = self._next
        self._next += 1
        self.rows[entry_id] = entry
        return entry_id

    def update(self, entry: ClipEntry) -> None:
        if entry.id in self.rows:
            self.rows[entry.id] = entry

    def delete(self, ids: Iterable[int]) -> None:
        for i in ids:
            self.rows.pop(i, None)

    def close(self) -> None:
        pass
