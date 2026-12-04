"""Dosya/klasör listelerini görsel sayfalarına çevirme ve doğal sıralama."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .images import SUPPORTED_EXTENSIONS, PageInfo, UnsupportedImageError, probe

_DIGITS = re.compile(r"(\d+)")


def natural_key(text: str) -> list:
    """"foto2" < "foto10" olacak şekilde, büyük/küçük harf duyarsız sıralama anahtarı."""
    return [(0, int(part), "") if part.isdigit() else (1, 0, part.casefold()) for part in _DIGITS.split(text)]


def is_supported(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_EXTENSIONS


def expand_paths(paths) -> list[Path]:
    """Klasörleri içlerindeki görsellerle (alt klasörler hariç, ada göre doğal sırada) değiştirir.

    Dosyalar verildiği sırada kalır; desteklenmeyen uzantılı dosyalar da döner ki okunamadıkları bildirilsin.
    """
    result: list[Path] = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            children = [p for p in path.iterdir() if p.is_file() and is_supported(p) and not p.name.startswith(".")]
            result.extend(sorted(children, key=lambda p: natural_key(p.name)))
        elif path.is_file():
            result.append(path)
    return result


@dataclass
class ProbeResult:
    pages: list[PageInfo] = field(default_factory=list)
    failed: list[Path] = field(default_factory=list)


def probe_all(paths) -> ProbeResult:
    """Dosyaları sırayla açıp sayfa bilgilerini toplar; okunamayanları ayrı listeler."""
    result = ProbeResult()
    for path in expand_paths(paths):
        try:
            result.pages.extend(probe(path))
        except (UnsupportedImageError, OSError, ValueError, SyntaxError):
            result.failed.append(path)
    return result
