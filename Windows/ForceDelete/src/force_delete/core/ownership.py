"""Erişimi reddedilen öğelerin sahipliğini alıp Yöneticiler grubuna tam yetki verir (yönetici gerekir).

``takeown /D`` yanıtı Windows diline göre değiştiği (Türkçe'de "E") için onun yerine yalnızca SID'lerle
çalışan ``icacls`` kullanılır. ``/L`` bağlantıların hedefine değil kendisine uygulanmasını sağlar.
"""

from __future__ import annotations

import subprocess

from . import paths

ADMINISTRATORS_SID = "*S-1-5-32-544"


def _icacls(args: list[str]) -> int:
    completed = subprocess.run(
        ["icacls", *args], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return completed.returncode


def take_ownership(native_path: str, recursive: bool) -> bool:
    """Sahipliği alır ve tam yetki verir. Tüm öğelerde başarılı olursa ``True``."""
    if not paths.IS_WINDOWS:
        return False
    target = native_path if paths.needs_extended_path(native_path) else paths.from_extended(native_path)
    tree = ["/T"] if recursive else []
    ok = False
    # İki tur: alt klasörlerin içi ancak üst klasöre yetki verildikten sonra listelenebilir.
    for _ in range(2):
        owner = _icacls([target, "/setowner", ADMINISTRATORS_SID, *tree, "/C", "/L", "/Q"])
        grant = _icacls([target, "/grant", f"{ADMINISTRATORS_SID}:F", *tree, "/C", "/L", "/Q"])
        ok = owner == 0 and grant == 0
        if ok or not recursive:
            break
    return ok
