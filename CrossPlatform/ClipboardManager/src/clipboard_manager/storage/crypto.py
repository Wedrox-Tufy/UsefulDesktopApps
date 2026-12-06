"""Yerel verilerin şifrelenmesi.

Tek bir 256 bit ana anahtar işletim sisteminin güvenli anahtar deposunda tutulur
(Windows: Credential Manager, macOS: Keychain). Ana anahtardan HKDF ile iki alt anahtar türetilir:

* AES-256-GCM içerik şifreleme anahtarı
* HMAC-SHA256 tekilleştirme anahtarı (aynı içeriği tanımak için; düz SHA-256 kullanılsaydı
  veritabanındaki özetler kısa/tahmin edilebilir içerikleri sızdırabilirdi)

Anahtar deposu kullanılamıyorsa (ör. imzasız geliştirme ortamı, Linux'ta oturum anahtarlığı yok)
anahtar yalnızca kullanıcının okuyabileceği bir dosyada saklanır ve bu durum günlüğe yazılır.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from ..core.models import ClipContent

log = logging.getLogger(__name__)

KEY_SIZE = 32
NONCE_SIZE = 12
FORMAT_VERSION = b"\x01"


class DecryptionError(Exception):
    pass


class Cipher:
    def __init__(self, master_key: bytes):
        if len(master_key) != KEY_SIZE:
            raise ValueError("Ana anahtar 32 bayt olmalı")
        self._aead = AESGCM(self._derive(master_key, b"clipboard-manager/enc/v1"))
        self._mac_key = self._derive(master_key, b"clipboard-manager/mac/v1")

    @staticmethod
    def _derive(master: bytes, info: bytes) -> bytes:
        return HKDF(algorithm=hashes.SHA256(), length=KEY_SIZE, salt=None, info=info).derive(master)

    def encrypt(self, plaintext: bytes, aad: bytes = b"") -> bytes:
        nonce = secrets.token_bytes(NONCE_SIZE)
        return FORMAT_VERSION + nonce + self._aead.encrypt(nonce, plaintext, aad)

    def decrypt(self, blob: bytes, aad: bytes = b"") -> bytes:
        if not blob or blob[:1] != FORMAT_VERSION:
            raise DecryptionError("Bilinmeyen şifreli veri biçimi")
        nonce = blob[1 : 1 + NONCE_SIZE]
        try:
            return self._aead.decrypt(nonce, blob[1 + NONCE_SIZE :], aad)
        except InvalidTag as exc:
            raise DecryptionError("Veri çözülemedi (anahtar değişmiş ya da veri bozuk)") from exc

    def digest(self, content: ClipContent) -> bytes:
        mac = hmac.new(self._mac_key, content.kind.value.encode() + b"\x00", hashlib.sha256)
        mac.update(content.to_bytes())
        return mac.digest()


# --------------------------------------------------------------------------- #
# Anahtar depoları
# --------------------------------------------------------------------------- #


class KeyStore(ABC):
    name = "abstract"

    @abstractmethod
    def get(self) -> Optional[bytes]: ...

    @abstractmethod
    def set(self, key: bytes) -> None: ...


class MemoryKeyStore(KeyStore):
    name = "memory"

    def __init__(self, key: Optional[bytes] = None):
        self._key = key

    def get(self) -> Optional[bytes]:
        return self._key

    def set(self, key: bytes) -> None:
        self._key = key


class KeyringKeyStore(KeyStore):
    """İşletim sisteminin anahtar deposu (``keyring`` kütüphanesi üzerinden)."""

    name = "keyring"

    def __init__(self, service: str, account: str = "history-key"):
        self.service = service
        self.account = account

    def get(self) -> Optional[bytes]:
        import keyring

        value = keyring.get_password(self.service, self.account)
        return base64.b64decode(value) if value else None

    def set(self, key: bytes) -> None:
        import keyring

        keyring.set_password(self.service, self.account, base64.b64encode(key).decode("ascii"))


class FileKeyStore(KeyStore):
    """Yedek: anahtarı yalnızca sahibinin okuyabileceği bir dosyada saklar."""

    name = "file"

    def __init__(self, path: Path):
        self.path = Path(path)

    def get(self) -> Optional[bytes]:
        try:
            return base64.b64decode(self.path.read_bytes())
        except FileNotFoundError:
            return None

    def set(self, key: bytes) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        fd = os.open(self.path, flags, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(base64.b64encode(key))
        restrict_to_owner(self.path)


def restrict_to_owner(path: Path) -> None:
    """POSIX'te dosya iznini 0600 yapar. Windows'ta %APPDATA% zaten kullanıcıya özeldir."""
    if os.name == "posix":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def _safe_get(store: KeyStore) -> Optional[bytes]:
    try:
        key = store.get()
    except Exception as exc:  # anahtar deposu arka uçları çok çeşitli hatalar fırlatabilir
        log.warning("%s anahtar deposu okunamadı: %s", store.name, exc)
        return None
    return key if key and len(key) == KEY_SIZE else None


class MissingKeyError(Exception):
    """Anahtar bulunamadı ve yenisinin üretilmesine izin verilmedi (mevcut geçmiş okunamaz olurdu)."""


def load_or_create_master_key(primary: KeyStore, fallback: KeyStore, *,
                              allow_create: bool = True) -> tuple[bytes, str]:
    """Mevcut anahtarı bulur, yoksa (``allow_create`` ise) üretip mümkün olan en güvenli depoya yazar.

    Dönen değer: (anahtar, kullanılan deponun adı)
    """
    for store in (primary, fallback):
        key = _safe_get(store)
        if key:
            return key, store.name

    if not allow_create:
        raise MissingKeyError("Şifreleme anahtarı bulunamadı")
    key = secrets.token_bytes(KEY_SIZE)
    try:
        primary.set(key)
        if _safe_get(primary) == key:
            return key, primary.name
    except Exception as exc:
        log.warning("%s anahtar deposuna yazılamadı: %s", primary.name, exc)
    log.warning("Şifreleme anahtarı yedek depoda (%s) saklanıyor.", fallback.name)
    fallback.set(key)
    return key, fallback.name
