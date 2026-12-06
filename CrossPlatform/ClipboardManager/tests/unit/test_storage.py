import os
import sqlite3
import stat

import pytest

from clipboard_manager.core.history import HistoryService
from clipboard_manager.core.models import SourceApp, TextContent
from clipboard_manager.storage.crypto import (
    Cipher,
    DecryptionError,
    FileKeyStore,
    KeyStore,
    MemoryKeyStore,
    load_or_create_master_key,
)
from clipboard_manager.storage.sqlite_repository import SqliteHistoryRepository

SECRET = "çok gizli parola 12345"


class TestCipher:
    def test_roundtrip_and_random_nonce(self, cipher):
        a = cipher.encrypt(b"veri", b"aad")
        b = cipher.encrypt(b"veri", b"aad")
        assert a != b
        assert cipher.decrypt(a, b"aad") == b"veri"

    def test_tamper_and_wrong_aad_detected(self, cipher):
        blob = bytearray(cipher.encrypt(b"veri", b"aad"))
        blob[-1] ^= 1
        with pytest.raises(DecryptionError):
            cipher.decrypt(bytes(blob), b"aad")
        with pytest.raises(DecryptionError):
            cipher.decrypt(cipher.encrypt(b"veri", b"aad"), b"other")
        with pytest.raises(DecryptionError):
            cipher.decrypt(b"", b"")

    def test_wrong_key_fails(self, cipher):
        other = Cipher(bytes(32))
        with pytest.raises(DecryptionError):
            other.decrypt(cipher.encrypt(b"veri"))

    def test_digest_is_deterministic_and_keyed(self, cipher):
        c = TextContent("abc")
        assert cipher.digest(c) == cipher.digest(TextContent("abc"))
        assert cipher.digest(c) != cipher.digest(TextContent("abd"))
        assert cipher.digest(c) != Cipher(bytes(32)).digest(c)

    def test_rejects_bad_key_length(self):
        with pytest.raises(ValueError):
            Cipher(b"short")


class BrokenStore(KeyStore):
    name = "broken"

    def get(self):
        raise RuntimeError("anahtar deposu yok")

    def set(self, key):
        raise RuntimeError("anahtar deposu yok")


class TestMasterKey:
    def test_creates_in_primary(self):
        primary, fallback = MemoryKeyStore(), MemoryKeyStore()
        key, name = load_or_create_master_key(primary, fallback)
        assert len(key) == 32 and name == "memory"
        assert primary.get() == key and fallback.get() is None
        assert load_or_create_master_key(primary, fallback)[0] == key

    def test_falls_back_to_file(self, tmp_path):
        fallback = FileKeyStore(tmp_path / "k" / "history.key")
        key, name = load_or_create_master_key(BrokenStore(), fallback)
        assert name == "file"
        assert load_or_create_master_key(BrokenStore(), fallback)[0] == key
        if os.name == "posix":
            mode = stat.S_IMODE(os.stat(fallback.path).st_mode)
            assert mode == 0o600

    def test_existing_fallback_key_preferred_over_creating_new(self, tmp_path):
        fallback = FileKeyStore(tmp_path / "history.key")
        fallback.set(b"k" * 32)
        key, name = load_or_create_master_key(MemoryKeyStore(), fallback)
        assert key == b"k" * 32 and name == "file"

    def test_missing_key_not_created_when_creation_disallowed(self):
        from clipboard_manager.storage.crypto import MissingKeyError

        primary, fallback = MemoryKeyStore(), MemoryKeyStore()
        with pytest.raises(MissingKeyError):
            load_or_create_master_key(primary, fallback, allow_create=False)
        assert primary.get() is None and fallback.get() is None
        primary.set(b"p" * 32)
        assert load_or_create_master_key(primary, fallback, allow_create=False) == (b"p" * 32, "memory")


class TestSqliteRepository:
    def make(self, tmp_path, cipher):
        return SqliteHistoryRepository(tmp_path / "history.db", cipher)

    def test_persists_across_reopen(self, tmp_path, cipher, clock):
        repo = self.make(tmp_path, cipher)
        h = HistoryService(repo, cipher.digest, clock=clock)
        h.add(TextContent("ilk"), SourceApp("chrome.exe", "Chrome"))
        clock.advance(1)
        e = h.add(TextContent(SECRET))
        h.set_pinned(e.id, True)
        repo.close()

        repo2 = self.make(tmp_path, cipher)
        h2 = HistoryService(repo2, cipher.digest, clock=clock)
        h2.load()
        assert [x.content.text for x in h2.entries] == [SECRET, "ilk"]
        assert h2.entries[0].pinned
        assert h2.entries[1].source == SourceApp("chrome.exe", "Chrome")
        # Yeniden açıldıktan sonra da tekilleştirme çalışır.
        clock.advance(1)
        h2.add(TextContent("ilk"))
        assert repo2.count() == 2
        repo2.close()

    def test_content_is_not_stored_in_plaintext(self, tmp_path, cipher):
        repo = self.make(tmp_path, cipher)
        HistoryService(repo, cipher.digest).add(TextContent(SECRET), SourceApp("Secret.exe", "GizliUygulama"))
        repo.close()
        raw = b"".join(p.read_bytes() for p in tmp_path.iterdir() if p.name.startswith("history.db"))
        assert SECRET.encode() not in raw
        assert b"GizliUygulama" not in raw

    def test_unreadable_rows_are_dropped(self, tmp_path, cipher):
        repo = self.make(tmp_path, cipher)
        HistoryService(repo, cipher.digest).add(TextContent("x"))
        repo.close()
        repo2 = self.make(tmp_path, Cipher(bytes(32)))
        assert repo2.load_all() == []
        assert repo2.count() == 0
        repo2.close()

    def test_refuses_newer_schema(self, tmp_path, cipher):
        path = tmp_path / "history.db"
        conn = sqlite3.connect(path)
        conn.execute("PRAGMA user_version = 99")
        conn.close()
        with pytest.raises(RuntimeError):
            SqliteHistoryRepository(path, cipher)

    def test_compact(self, tmp_path, cipher):
        repo = self.make(tmp_path, cipher)
        h = HistoryService(repo, cipher.digest)
        for i in range(20):
            h.add(TextContent(f"kayıt {i}" * 100))
        h.clear()
        repo.compact()
        assert repo.count() == 0
        repo.close()
