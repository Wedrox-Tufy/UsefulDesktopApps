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
import plistlib
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path

REPO = "Wedrox-Tufy/UsefulDesktopApps"
DEFAULT_FEED = "https://api.github.com"
# Release'leri imzalayan anahtarın açık yarısı (Ed25519, ham 32 bayt, base64).
PUBLIC_KEY_B64 = "2npkLmgjwiYvCN5GPdlyLTx135bg1F9J4Yn3kHjDcMs="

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
    ready_version: str = ""  # indirilip doğrulanmış ama henüz kurulmamış sürüm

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


# --------------------------------------------------------------------------------------------- #
# Ağ ve indirme
# --------------------------------------------------------------------------------------------- #

_CHUNK = 64 * 1024
_MAX_METADATA = 4 * 1024 * 1024


def user_agent(slug: str, version: str) -> str:
    return f"UsefulDesktopApps-Updater/{slug}/{version}"


def _open(url: str, agent: str, timeout: float, accept: str = "application/octet-stream"):
    request = urllib.request.Request(url, headers={"User-Agent": agent, "Accept": accept})
    return urllib.request.urlopen(request, timeout=timeout)  # noqa: S310 - yalnızca https/yerel test beslemesi


def _read_small(url: str, agent: str, timeout: float, accept: str = "application/octet-stream") -> bytes:
    with _open(url, agent, timeout, accept) as response:
        data = response.read(_MAX_METADATA + 1)
    if len(data) > _MAX_METADATA:
        raise UpdateError("Beklenmeyen büyüklükte yanıt")
    return data


def fetch_latest(slug: str, current_version: str, *, feed: str, public_key: bytes,
                 timeout: float = 30) -> Manifest | None:
    """Uygulamanın en son yayınlanan sürümünün doğrulanmış manifesti; Release yoksa ``None``."""
    agent = user_agent(slug, current_version)
    url = f"{feed.rstrip('/')}/repos/{REPO}/releases?per_page=100"
    try:
        releases = json.loads(_read_small(url, agent, timeout, "application/vnd.github+json").decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise UpdateError("Sürüm listesi okunamadı") from exc
    if not isinstance(releases, list):
        raise UpdateError("Sürüm listesi okunamadı")
    release = select_release(releases, slug)
    if release is None:
        return None
    urls = {
        a.get("name"): a.get("browser_download_url")
        for a in release.get("assets") or []
        if isinstance(a, dict) and isinstance(a.get("name"), str) and isinstance(a.get("browser_download_url"), str)
    }
    if MANIFEST_NAME not in urls or SIGNATURE_NAME not in urls:
        raise UpdateError("Sürümde güncelleme bilgisi yok")
    raw = _read_small(urls[MANIFEST_NAME], agent, timeout)
    signature = _read_small(urls[SIGNATURE_NAME], agent, timeout)
    return parse_manifest(raw, signature, slug=slug, tag_version=tag_version(release["tag_name"], slug),
                          public_key=public_key, asset_urls=urls)


def download(asset: Asset, dest_dir: Path, *, user_agent: str, cancel: threading.Event | None = None,
             timeout: float = 30) -> Path:
    """Paketi indirir; boyut ve SHA-256 tutmazsa dosyayı silip ``UpdateError`` verir."""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / asset.name
    part = dest_dir / (asset.name + ".part")
    digest = hashlib.sha256()
    total = 0
    try:
        with _open(asset.url, user_agent, timeout) as response, open(part, "wb") as out:
            while True:
                if cancel is not None and cancel.is_set():
                    raise UpdateError("İndirme iptal edildi")
                chunk = response.read(_CHUNK)
                if not chunk:
                    break
                total += len(chunk)
                if total > asset.size:
                    raise UpdateError("İndirilen paket beklenenden büyük")
                digest.update(chunk)
                out.write(chunk)
        if total != asset.size or digest.hexdigest() != asset.sha256:
            raise UpdateError("İndirilen paket doğrulanamadı")
        os.replace(part, target)
    except BaseException:
        for leftover in (part, target):
            try:
                leftover.unlink()
            except OSError:
                pass
        raise
    return target


def verified_file(asset: Asset, dest_dir: Path) -> Path | None:
    """Daha önce indirilmiş paket boyut ve SHA-256 ile tutuyorsa yolu; yoksa ``None``."""
    target = Path(dest_dir) / asset.name
    try:
        if target.stat().st_size != asset.size:
            return None
        digest = hashlib.sha256()
        with open(target, "rb") as f:
            for chunk in iter(lambda: f.read(_CHUNK), b""):
                digest.update(chunk)
    except OSError:
        return None
    return target if digest.hexdigest() == asset.sha256 else None


def cleanup(dest_dir: Path, keep: Path | None = None) -> None:
    """İndirme klasöründe ``keep`` dışındaki her dosyayı siler (yarım kalmış indirmeler dahil)."""
    try:
        entries = list(Path(dest_dir).iterdir())
    except OSError:
        return
    for entry in entries:
        if keep is not None and entry == Path(keep):
            continue
        try:
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink()
        except OSError:
            pass


def friendly_error(exc: BaseException) -> str:
    if isinstance(exc, UpdateError):
        return str(exc)
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in (403, 429):
            return "GitHub şu an isteği kabul etmiyor (çok fazla istek). Daha sonra yeniden denenecek."
        return f"Güncelleme sunucusu hata verdi (HTTP {exc.code})."
    if isinstance(exc, (urllib.error.URLError, OSError, TimeoutError)):
        return "Güncelleme sunucusuna ulaşılamadı. İnternet bağlantını kontrol et."
    return f"Güncelleme denetlenemedi: {exc}"


# --------------------------------------------------------------------------------------------- #
# Orkestratör
# --------------------------------------------------------------------------------------------- #

@dataclass(frozen=True)
class UpdateEvent:
    """``kind``: checking, up_to_date, downloading, ready, manual, error."""

    kind: str
    manifest: Manifest | None = None
    file: Path | None = None
    message: str = ""


class Updater:
    """Kontrol + indirme. ``on_event`` arka plan iş parçacığından çağrılır; arayüze taşımak uygulamanın işi.

    ``asset_kind`` bu kurulumun kendini güncelleyebileceği paket türüdür (``install_kind``); ``None`` ise
    güncelleme yalnızca elle yapılabilir ve ``manual`` olayı Release sayfasını bildirir.
    """

    def __init__(self, slug: str, current_version: str, data_dir: Path, asset_kind: str | None,
                 on_event: Callable[[UpdateEvent], None], *, env: Mapping[str, str] = os.environ,
                 clock: Callable[[], float] = time.time):
        self.slug = slug
        self.current_version = current_version
        self.asset_kind = asset_kind
        self.download_dir = Path(data_dir) / "updates"
        self.state_path = Path(data_dir) / "update-state.json"
        self.ready: UpdateEvent | None = None
        self._on_event = on_event
        self._env = env
        self._clock = clock
        self._lock = threading.Lock()
        self._busy = False

    def _emit(self, event: UpdateEvent) -> None:
        try:
            self._on_event(event)
        except Exception:  # noqa: BLE001 - arayüz hatası güncelleyiciyi durdurmasın
            pass

    def check(self, manual: bool = False) -> None:
        """Kontrolü arka planda başlatır (zaten sürüyorsa hiçbir şey yapmaz)."""
        threading.Thread(target=self.run_check, args=(manual,), name="updater", daemon=True).start()

    def run_check(self, manual: bool = False) -> UpdateEvent | None:
        """Kontrol + indirme, çağıran iş parçacığında. Son olayı döndürür (atlandıysa ``None``)."""
        with self._lock:
            if self._busy:
                return None
            state = UpdateState.load(self.state_path)
            # Önceki açılışta indirilip kurulamamış bir sürüm varsa 24 saat beklenmez.
            pending = bool(state.ready_version) and state.ready_version != self.current_version
            if not manual and not pending and not state.due(self._clock()):
                return None
            if self.ready is not None and not manual:
                return None
            self._busy = True
        try:
            return self._run(state)
        finally:
            with self._lock:
                self._busy = False

    def _fail(self, state: UpdateState, exc: BaseException, manifest: Manifest | None = None) -> UpdateEvent:
        state.last_error = friendly_error(exc)
        state.last_check = self._clock()
        self._save(state)
        event = UpdateEvent("error", manifest, message=state.last_error)
        self._emit(event)
        return event

    def _save(self, state: UpdateState) -> None:
        try:
            state.save(self.state_path)
        except OSError:
            pass

    def _run(self, state: UpdateState) -> UpdateEvent:
        self._emit(UpdateEvent("checking"))
        try:
            feed, key = feed_config(self._env)
            manifest = fetch_latest(self.slug, self.current_version, feed=feed, public_key=key)
        except Exception as exc:  # noqa: BLE001 - ağ/doğrulama hatası uygulamayı çökertmesin
            return self._fail(state, exc)
        state.last_error = ""

        asset = None
        if manifest is not None and needs_update(manifest, self.current_version):
            asset = manifest.assets.get(self.asset_kind) if self.asset_kind else None
        if asset is None:
            # Kurulacak bir şey yok: bekleyen (geri çekilmiş olabilecek) indirme de bırakılır.
            self.ready = None
            state.ready_version = ""
            state.last_check = self._clock()
            self._save(state)
            cleanup(self.download_dir)
            if manifest is None or not needs_update(manifest, self.current_version):
                event = UpdateEvent("up_to_date", manifest)
            else:
                event = UpdateEvent("manual", manifest, message=manifest.notes_url)
            self._emit(event)
            return event

        # last_check indirme bitince yazılır: süreç indirme sırasında kapanırsa sonraki açılış yeniden dener.
        self._emit(UpdateEvent("downloading", manifest))
        path = verified_file(asset, self.download_dir)
        cleanup(self.download_dir, keep=path)
        if path is None:
            try:
                path = download(asset, self.download_dir, user_agent=user_agent(self.slug, self.current_version))
            except Exception as exc:  # noqa: BLE001
                return self._fail(state, exc, manifest)
        state.last_check = self._clock()
        state.ready_version = manifest.version
        self._save(state)
        event = UpdateEvent("ready", manifest, path)
        self.ready = event
        self._emit(event)
        return event

    def mark_installed(self, version: str) -> None:
        """Kurulum başlatılmadan hemen önce çağrılır; yeni sürüm açılınca bir kez bildirim gösterilir."""
        state = UpdateState.load(self.state_path)
        state.pending_notice = version
        state.ready_version = ""
        self._save(state)

    def take_notice(self) -> str:
        """Bu açılış bir güncellemenin sonucuysa yeni sürüm numarası (bir kez), değilse boş metin."""
        state = UpdateState.load(self.state_path)
        if not state.pending_notice:
            return ""
        version = state.pending_notice
        state.pending_notice = ""
        self._save(state)
        return version if version == self.current_version else ""


# --------------------------------------------------------------------------------------------- #
# Kurulum
# --------------------------------------------------------------------------------------------- #

DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
_SYNCHRONIZE = 0x00100000


def _writable(folder: Path) -> bool:
    """Klasöre gerçekten dosya yazılabiliyor mu (Windows'ta ``os.access`` ACL'lere bakmaz)."""
    if not Path(folder).is_dir():
        return False
    try:
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


def app_bundle_of(executable: Path) -> Path | None:
    """``…/X.app/Contents/MacOS/X`` → ``…/X.app``."""
    executable = Path(executable)
    if len(executable.parents) < 3:
        return None
    bundle = executable.parents[2]
    if bundle.suffix != ".app" or executable.parent.name != "MacOS" or executable.parents[1].name != "Contents":
        return None
    return bundle


def install_kind(executable: Path, *, onefile: bool = False, platform: str = sys.platform) -> str | None:
    """Bu kurulumun kendini güncelleyebileceği paket türü; ``None`` → yalnızca elle güncelleme."""
    executable = Path(executable)
    if platform == "win32":
        if onefile:
            return "windows-exe" if _writable(executable.parent) else None
        return "windows-installer" if (executable.parent / "unins000.exe").exists() else None
    if platform == "darwin":
        bundle = app_bundle_of(executable)
        if bundle is not None and bundle.is_dir() and _writable(bundle.parent):
            return "macos-app"
    return None


def child_env(env: Mapping[str, str] = os.environ) -> dict[str, str]:
    """Başlatılan kurulum/yeni sürüm için ortam: PyInstaller'ın iç değişkenleri atılır ve sıfırlama istenir.

    Paketlenmiş bir uygulamanın başlattığı başka bir paketlenmiş uygulama bu değişkenleri devralırsa kendini
    eskinin alt süreci sanar ve onun geçici (_MEI) klasörünü kullanır; eski süreç kapanamaz.
    """
    clean = {k: v for k, v in env.items() if not k.startswith("_PYI_") and k != "_MEIPASS2"}
    clean["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return clean


def _detached_flags() -> dict:
    if sys.platform == "win32":
        return {"creationflags": DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP, "close_fds": True, "env": child_env()}
    return {"start_new_session": True, "close_fds": True, "env": child_env()}


def inno_command(setup: Path, relaunch: bool) -> list[str]:
    # /TASKS= (boş liste): hiçbir görev seçilmez; kullanıcının kapattığı kısayol/başlangıç kaydı geri gelmez.
    command = [str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", "/TASKS="]
    return command + (["/RELAUNCH"] if relaunch else [])


def apply_inno(setup: Path, relaunch: bool) -> None:
    """Inno kurulumunu sessizce ve ayrık süreç olarak başlatır; ardından çağıran uygulama kapanmalıdır."""
    if sys.platform != "win32":
        raise UpdateError("Inno kurulumu yalnızca Windows'ta çalışır")
    subprocess.Popen(inno_command(setup, relaunch), **_detached_flags())


def _old_path(current: Path) -> Path:
    return current.with_name(current.name + ".old")


def swap_onefile(new_exe: Path, current_exe: Path) -> None:
    """Çalışan exe'yi ``.old`` yapıp yenisini yerine koyar (Windows çalışan exe'nin adını değiştirmeye izin verir)."""
    new_exe, current_exe = Path(new_exe), Path(current_exe)
    old = _old_path(current_exe)
    try:
        old.unlink()
    except OSError:
        pass
    try:
        os.replace(current_exe, old)
    except OSError as exc:
        raise UpdateError(f"Uygulama dosyası değiştirilemedi: {exc}") from exc
    try:
        os.replace(new_exe, current_exe)
    except OSError as exc:
        try:
            os.replace(old, current_exe)
        except OSError:
            pass
        raise UpdateError(f"Yeni sürüm yerine konamadı: {exc}") from exc


def apply_onefile(new_exe: Path, current_exe: Path, pid: int) -> None:
    swap_onefile(new_exe, current_exe)
    subprocess.Popen([str(current_exe), "--after-update", str(pid)], **_detached_flags())


def _process_alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        handle = kernel32.OpenProcess(_SYNCHRONIZE, False, pid)
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 0x102  # WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def wait_for_exit(pid: int, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while _process_alive(pid):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)
    return True


def finish_onefile_update(current_exe: Path, pid: int, timeout: float = 30) -> None:
    """Yeni exe açılışında: eski süreç bitene kadar bekler, sonra ``.old`` dosyasını silmeyi dener."""
    wait_for_exit(pid, timeout)
    old = _old_path(Path(current_exe))
    for _ in range(20):
        try:
            old.unlink()
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(0.1)


_MACOS_HELPER = r"""
pid="$1"; old="$2"; new="$3"; relaunch="$4"; work="$5"
i=0
while kill -0 "$pid" 2>/dev/null; do
  i=$((i + 1))
  if [ "$i" -gt 600 ]; then rm -rf "$work"; exit 1; fi
  sleep 0.1
done
backup="$old.old"
rm -rf "$backup"
if mv "$old" "$backup"; then
  if mv "$new" "$old"; then
    rm -rf "$backup"
  else
    mv "$backup" "$old"
  fi
fi
rm -rf "$work"
if [ "$relaunch" = 1 ]; then open "$old"; fi
exit 0
"""


def macos_helper_script() -> str:
    """Uygulama kapandıktan sonra ``.app`` paketini değiştiren ``/bin/sh`` betiği.

    Argümanlar: ``pid eski_app yeni_app relaunch(0|1) geçici_klasör``. Yeni paket yerine konamazsa eskisi
    geri konur. ``relaunch=1`` ise sonunda (başarılı ya da değil) yerindeki uygulama açılır.
    """
    return _MACOS_HELPER


def apply_macos_app(app_zip: Path, app_bundle: Path, bundle_id: str, relaunch: bool, pid: int) -> None:
    """Zip'i paketin yanındaki geçici klasöre açar, kimliğini doğrular ve değiştirme betiğini başlatır."""
    app_bundle = Path(app_bundle)
    work = app_bundle.parent / f".{app_bundle.stem}.update-{secrets.token_hex(4)}"
    try:
        work.mkdir()
        subprocess.run(["ditto", "-x", "-k", str(app_zip), str(work)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        new = work / app_bundle.name
        try:
            with open(new / "Contents" / "Info.plist", "rb") as f:
                identifier = plistlib.load(f).get("CFBundleIdentifier")
        except (OSError, ValueError, plistlib.InvalidFileException) as exc:
            raise UpdateError("Güncelleme paketi okunamadı") from exc
        if identifier != bundle_id:
            raise UpdateError("Güncelleme paketi bu uygulamaya ait değil")
    except (OSError, subprocess.CalledProcessError, UpdateError) as exc:
        shutil.rmtree(work, ignore_errors=True)
        raise exc if isinstance(exc, UpdateError) else UpdateError(f"Güncelleme açılamadı: {exc}") from exc
    subprocess.Popen(["/bin/sh", "-c", macos_helper_script(), "sh", str(pid), str(app_bundle), str(new),
                      "1" if relaunch else "0", str(work)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True, env=child_env())
