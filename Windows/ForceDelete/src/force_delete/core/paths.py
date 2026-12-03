"""Yol işlemleri: uzun yol öneki, korunan konumlar, Geri Dönüşüm Kutusu uyumluluğu.

Buradaki işlevler saf metin işlemleridir; ``windows`` parametresiyle Windows kuralları Linux'ta da test edilebilir.
"""

from __future__ import annotations

import ntpath
import os
import posixpath
import sys
from collections.abc import Mapping

IS_WINDOWS = sys.platform == "win32"

EXTENDED_PREFIX = "\\\\?\\"
EXTENDED_UNC_PREFIX = "\\\\?\\UNC\\"
DEVICE_PREFIX = "\\\\.\\"

# MAX_PATH (260) sondaki NUL dahil; Gezgin ve Geri Dönüşüm Kutusu bunu aşan yolları işleyemez.
MAX_PATH = 260

RESERVED_NAMES = frozenset(
    ["CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"]
    + [f"COM{c}" for c in "0123456789¹²³"]
    + [f"LPT{c}" for c in "0123456789¹²³"]
)

# Sürücü kökünde bulunan, silinmemesi gereken sistem öğeleri.
ROOT_SYSTEM_ENTRIES = frozenset(
    ["pagefile.sys", "hiberfil.sys", "swapfile.sys", "bootmgr", "bootnxt", "system volume information",
     "boot", "recovery", "efi", "$recycle.bin", "$windows.~bt", "$windows.~ws"]
)

# Bu konumların kendisi silinmez (içlerindeki öğeler silinebilir).
_EXACT_PROTECTED_ENV = [
    ("ProgramFiles", "Program Files klasörü"),
    ("ProgramFiles(x86)", "Program Files (x86) klasörü"),
    ("ProgramW6432", "Program Files klasörü"),
    ("ProgramData", "ProgramData klasörü"),
    ("PUBLIC", "Ortak kullanıcı klasörü"),
    ("USERPROFILE", "Kullanıcı klasörü"),
    ("APPDATA", "AppData klasörü"),
    ("LOCALAPPDATA", "AppData klasörü"),
]
_USER_SUBFOLDERS = ["Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", "AppData",
                    "OneDrive"]


def _mod(windows: bool):
    return ntpath if windows else posixpath


def to_extended(path: str) -> str:
    r"""Windows yolunu ``\\?\`` önekli uzun yol biçimine çevirir.

    Önek; 260 karakteri aşan yolları, ``CON``/``NUL`` gibi ayrılmış adları ve sonu nokta ya da boşlukla biten
    adları silebilmeyi sağlar. Bu yüzden yol normalleştirilirken sondaki nokta/boşluklar **silinmez**
    (``os.path.abspath`` bunları siler; yalnızca göreli yollarda kullanılır).
    """
    if path.startswith((EXTENDED_PREFIX, DEVICE_PREFIX)):
        return path
    p = path.replace("/", "\\")
    if p.startswith("\\\\"):
        return EXTENDED_UNC_PREFIX + _clean(p[2:])
    if not (len(p) >= 3 and p[1] == ":" and p[2] == "\\"):
        p = ntpath.abspath(p) if IS_WINDOWS else ntpath.join("C:\\", p)
    return EXTENDED_PREFIX + p[:3] + _clean(p[3:])


def _clean(rest: str) -> str:
    """Yinelenen ayraçları ve ``.``/``..`` bileşenlerini çözer; sondaki nokta/boşlukları korur."""
    parts: list[str] = []
    for part in rest.split("\\"):
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
            continue
        parts.append(part)
    return "\\".join(parts)


def from_extended(path: str) -> str:
    r"""``\\?\`` önekini kaldırıp kullanıcıya gösterilecek biçime çevirir."""
    if path.startswith(EXTENDED_UNC_PREFIX):
        return "\\\\" + path[len(EXTENDED_UNC_PREFIX):]
    if path.startswith(EXTENDED_PREFIX):
        return path[len(EXTENDED_PREFIX):]
    return path


def native(path: str) -> str:
    """İşletim sisteminin dosya işlemlerinde kullanılacak yol (Windows'ta uzun yol biçimi)."""
    return to_extended(path) if IS_WINDOWS else os.path.abspath(path)


def display(path: str) -> str:
    return from_extended(path) if IS_WINDOWS else path


def _components(path: str) -> list[str]:
    plain = from_extended(path).replace("/", "\\")
    if plain.startswith("\\\\"):
        parts = plain[2:].split("\\")[2:]  # sunucu ve paylaşım adını atla
    else:
        parts = plain.split("\\")[1:]  # sürücü harfini atla
    return [p for p in parts if p]


def is_reserved_name(name: str) -> bool:
    base = name.split(".", 1)[0].rstrip(" ").upper()
    return base in RESERVED_NAMES


def needs_extended_path(path: str) -> str | None:
    """Gezgin'in/Geri Dönüşüm Kutusu'nun işleyemediği bir yolsa nedenini döndürür, değilse ``None``."""
    plain = from_extended(path)
    if len(plain) >= MAX_PATH:
        return f"yol çok uzun ({len(plain)} karakter)"
    for part in _components(path):
        if part.endswith((".", " ")) and part not in (".", ".."):
            return f"“{part}” adı nokta ya da boşlukla bitiyor"
        if is_reserved_name(part):
            return f"“{part}” Windows'ta ayrılmış bir ad"
    return None


def _norm(path: str, windows: bool) -> str:
    mod = _mod(windows)
    if windows:
        p = from_extended(path).replace("/", "\\")
        p = p.rstrip("\\") if not (len(p) == 3 and p[1] == ":") else p
        return mod.normcase(p)
    return mod.normpath(path)


def _is_within(path: str, parent: str, windows: bool) -> bool:
    sep = "\\" if windows else "/"
    parent = parent.rstrip(sep)
    return path == parent or path.startswith(parent + sep)


def protection_reason(path: str, env: Mapping[str, str] | None = None, windows: bool = IS_WINDOWS,
                      extra_protected: tuple[str, ...] = ()) -> str | None:
    """Yol silinmemesi gereken bir sistem konumuysa nedenini döndürür, değilse ``None``.

    Kural: Windows klasörü ve sürücü kökündeki sistem öğeleri hiç silinmez; Program Files, kullanıcı klasörü
    gibi konumların **kendisi** silinmez ama içlerindeki öğeler silinebilir. ``extra_protected`` (ör. uygulamanın
    kendi klasörü) içindekilerle birlikte korunur.
    """
    env = os.environ if env is None else env
    p = _norm(path, windows)
    mod = _mod(windows)

    if not windows:
        home = env.get("HOME")
        if p == "/" or (home and p == _norm(home, False)):
            return "Sistem konumu"
        for extra in extra_protected:
            if _is_within(p, _norm(extra, False), False):
                return "ForceDelete'in kendi klasörü"
        return None

    comps = _components(p)
    if not comps:
        return "Sürücü kökü"
    if len(comps) == 1 and comps[0].lower() in ROOT_SYSTEM_ENTRIES:
        return "Windows sistem dosyası"
    if comps[0].lower() == "system volume information":
        return "Windows sistem dosyası"

    windir = env.get("SystemRoot") or env.get("windir")
    if windir and _is_within(p, _norm(windir, True), True):
        return "Windows sistem klasörü"

    for extra in extra_protected:
        if _is_within(p, _norm(extra, True), True):
            return "ForceDelete'in kendi klasörü"

    exact: dict[str, str] = {}
    for key, reason in _EXACT_PROTECTED_ENV:
        value = env.get(key)
        if value:
            exact[_norm(value, True)] = reason
    system_drive = env.get("SystemDrive")
    users_dirs = set()
    if system_drive:
        users_dirs.add(_norm(system_drive + "\\Users", True))
    profile = env.get("USERPROFILE")
    if profile:
        users_dirs.add(_norm(mod.dirname(from_extended(profile).rstrip("\\")), True))
        for sub in _USER_SUBFOLDERS:
            exact[_norm(mod.join(profile, sub), True)] = f"Kullanıcı klasörü ({sub})"
    for users in users_dirs:
        exact[users] = "Kullanıcılar klasörü"
        # Kullanıcı profillerinin kendisi (C:\Users\<ad>) silinmez.
        if mod.dirname(p) == users:
            return "Kullanıcı profil klasörü"
    return exact.get(p)
