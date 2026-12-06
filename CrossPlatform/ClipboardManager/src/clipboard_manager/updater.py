"""UsefulDesktopApps ortak otomatik güncelleyicisi.

Bu dosya depodaki her uygulamaya **birebir** kopyalanır (kaynak kopya:
``CrossPlatform/ClipboardManager/src/clipboard_manager/updater.py``); kopyaların aynı kaldığını
``scripts/check_updater_copies.py`` denetler. Yalnızca Python standart kütüphanesini kullanır ve hiçbir
arayüz çatısını içe aktarmaz: uygulamaya özgü her şey (slug, sürüm, kurulum türü, arayüz) parametredir.

Akış: GitHub Release'leri arasından uygulamanın en son yayınlanan sürümü bulunur → ``update.json``
Ed25519 imzasıyla doğrulanır → sürüm çalışan sürümden farklıysa ilgili paket indirilir ve SHA-256/boyut
doğrulanır → platforma göre kurulur. Kullanıcıya ait hiçbir veri ağa gönderilmez.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import sys
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path

REPO = "Wedrox-Tufy/UsefulDesktopApps"
DEFAULT_FEED = "https://api.github.com"
# Release'leri imzalayan anahtarın açık yarısı (Ed25519, ham 32 bayt, base64).
PUBLIC_KEY_B64 = ""

CHECK_INTERVAL = 24 * 3600
RETRY_AFTER_ERROR = 6 * 3600

ENV_FEED = "USEFULAPPS_UPDATE_FEED"
ENV_PUBKEY = "USEFULAPPS_UPDATE_PUBKEY"
ENV_DISABLE = "USEFULAPPS_DISABLE_UPDATE"
ENV_SMOKE = "USEFULAPPS_UPDATE_SMOKE"

MANIFEST_NAME = "update.json"
SIGNATURE_NAME = "update.json.sig"
ASSET_KINDS = ("windows-installer", "windows-portable", "macos-app", "windows-exe")

_SAFE_NAME = re.compile(r"[A-Za-z0-9._+-]+")
_SHA256 = re.compile(r"[0-9a-f]{64}")


class UpdateError(Exception):
    """Güncelleme bulunamadı, doğrulanamadı ya da uygulanamadı."""


# --------------------------------------------------------------------------------------------- #
# Ed25519 doğrulama (RFC 8032 §5.1.7), saf Python
# --------------------------------------------------------------------------------------------- #

_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)


def _recover_x(y: int, sign: int) -> int | None:
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


def _point_add(a: tuple, b: tuple) -> tuple:
    ea = (a[1] - a[0]) * (b[1] - b[0]) % _P
    eb = (a[1] + a[0]) * (b[1] + b[0]) % _P
    c = 2 * a[3] * b[3] * _D % _P
    d = 2 * a[2] * b[2] % _P
    e, f, g, h = eb - ea, d - c, d + c, eb + ea
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _point_mul(s: int, pt: tuple) -> tuple:
    q = (0, 1, 1, 0)
    while s:
        if s & 1:
            q = _point_add(q, pt)
        pt = _point_add(pt, pt)
        s >>= 1
    return q


def _point_equal(a: tuple, b: tuple) -> bool:
    return (a[0] * b[2] - b[0] * a[2]) % _P == 0 and (a[1] * b[2] - b[1] * a[2]) % _P == 0


def _decode_point(data: bytes) -> tuple | None:
    if len(data) != 32:
        return None
    y = int.from_bytes(data, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, x * y % _P)


_BY = 4 * pow(5, _P - 2, _P) % _P
_B = (_recover_x(_BY, 0), _BY, 1, _recover_x(_BY, 0) * _BY % _P)


def ed25519_verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
    """``signature``, ``message`` için ``public_key`` ile üretilmiş geçerli bir Ed25519 imzası mı?"""
    if len(public_key) != 32 or len(signature) != 64:
        return False
    a = _decode_point(public_key)
    r = _decode_point(signature[:32])
    if a is None or r is None:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= _L:
        return False
    h = int.from_bytes(hashlib.sha512(signature[:32] + public_key + message).digest(), "little") % _L
    return _point_equal(_point_mul(s, _B), _point_add(r, _point_mul(h, a)))


# --------------------------------------------------------------------------------------------- #
# Release seçimi ve manifest
# --------------------------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Asset:
    kind: str
    name: str
    url: str
    sha256: str
    size: int


@dataclass(frozen=True)
class Manifest:
    app: str
    version: str
    notes_url: str
    assets: dict[str, Asset] = field(default_factory=dict)


def _tag_prefix(slug: str) -> str:
    return f"{slug}-v"


def tag_version(tag: str, slug: str) -> str:
    return tag[len(_tag_prefix(slug)):]


def select_release(releases: list, slug: str) -> dict | None:
    """Uygulamanın (taslak/ön sürüm olmayan) en son yayınlanan Release'i; yoksa ``None``."""
    prefix = _tag_prefix(slug)
    candidates = [
        r for r in releases
        if isinstance(r, dict)
        and isinstance(r.get("tag_name"), str)
        and r["tag_name"].startswith(prefix)
        and len(r["tag_name"]) > len(prefix)
        and not r.get("draft")
        and not r.get("prerelease")
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda r: str(r.get("published_at") or ""))


def _safe_name(name: object) -> bool:
    return isinstance(name, str) and bool(_SAFE_NAME.fullmatch(name)) and ".." not in name


def parse_manifest(raw: bytes, signature_b64: bytes, *, slug: str, tag_version: str, public_key: bytes,
                   asset_urls: Mapping[str, str]) -> Manifest:
    """İmzayı ve içeriği doğrulayıp manifesti döndürür; herhangi bir sorun ``UpdateError``."""
    try:
        signature = base64.b64decode(signature_b64.strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise UpdateError("İmza okunamadı") from exc
    if not ed25519_verify(public_key, raw, signature):
        raise UpdateError("Güncelleme imzası geçersiz")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise UpdateError("Güncelleme bilgisi okunamadı") from exc
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise UpdateError("Desteklenmeyen güncelleme biçimi")
    if data.get("app") != slug:
        raise UpdateError("Güncelleme başka bir uygulamaya ait")
    version = data.get("version")
    if not isinstance(version, str) or version != tag_version:
        raise UpdateError("Güncelleme sürümü etiketle uyuşmuyor")
    raw_assets = data.get("assets")
    if not isinstance(raw_assets, dict):
        raise UpdateError("Güncelleme paketleri eksik")
    assets: dict[str, Asset] = {}
    for kind, entry in raw_assets.items():
        if not isinstance(entry, dict):
            raise UpdateError("Bozuk paket bilgisi")
        name, sha, size = entry.get("name"), entry.get("sha256"), entry.get("size")
        if not _safe_name(name):
            raise UpdateError("Güvensiz paket adı")
        if not isinstance(sha, str) or not _SHA256.fullmatch(sha):
            raise UpdateError("Bozuk paket özeti")
        if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
            raise UpdateError("Bozuk paket boyutu")
        url = asset_urls.get(name)
        if not url:
            raise UpdateError(f"Paket Release'te yok: {name}")
        assets[str(kind)] = Asset(str(kind), name, url, sha, size)
    notes = data.get("notes_url")
    return Manifest(slug, version, notes if isinstance(notes, str) else "", assets)


def needs_update(manifest: Manifest, current_version: str) -> bool:
    """En son yayınlanan sürüm çalışandan farklıysa kurulur (geri alma dahil)."""
    return manifest.version != current_version


# --------------------------------------------------------------------------------------------- #
# Durum dosyası ve ortam
# --------------------------------------------------------------------------------------------- #

@dataclass
class UpdateState:
    last_check: float = 0.0
    last_error: str = ""
    pending_notice: str = ""

    @classmethod
    def load(cls, path: Path) -> UpdateState:
        try:
            data = json.loads(Path(path).read_text("utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        state = cls()
        for key, default in asdict(cls()).items():
            value = data.get(key)
            if isinstance(default, float) and isinstance(value, (int, float)) and not isinstance(value, bool):
                setattr(state, key, float(value))
            elif isinstance(default, str) and isinstance(value, str):
                setattr(state, key, value)
        return state

    def save(self, path: Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False), "utf-8")
        os.replace(tmp, path)

    def due(self, now: float) -> bool:
        interval = RETRY_AFTER_ERROR if self.last_error else CHECK_INTERVAL
        return self.last_check <= 0 or now < self.last_check or now - self.last_check >= interval


def _override(env: Mapping[str, str]) -> tuple[str, bytes] | None:
    feed, key = env.get(ENV_FEED), env.get(ENV_PUBKEY)
    if not feed or not key:
        return None
    try:
        raw = base64.b64decode(key, validate=True)
    except (binascii.Error, ValueError):
        return None
    return (feed.rstrip("/"), raw) if len(raw) == 32 else None


def feed_config(env: Mapping[str, str] = os.environ) -> tuple[str, bytes]:
    """(API taban adresi, açık anahtar). Test beslemesi yalnızca iki değişken birlikte verilirse geçerli."""
    return _override(env) or (DEFAULT_FEED, base64.b64decode(PUBLIC_KEY_B64))


def updates_disabled(env: Mapping[str, str] = os.environ, frozen: bool | None = None) -> bool:
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    return not frozen or env.get(ENV_DISABLE) == "1"


def smoke_mode(env: Mapping[str, str] = os.environ) -> bool:
    return env.get(ENV_SMOKE) == "1" and _override(env) is not None
