"""Bir uygulamanın sürümünü (``__version__``) yazdırır; CI sürüm kontrolü ve uçtan uca test derlemesi için.

    python scripts/read_version.py CrossPlatform/ClipboardManager          # → 0.2.0
    python scripts/read_version.py CrossPlatform/ClipboardManager --bump   # sürümü bir yama artırır (yalnızca CI)

Sürüm ``src/<paket>/__init__.py`` ya da (tek dosyalık uygulamalarda) uygulama klasöründeki bir ``.py``
dosyasındaki ``__version__ = "X.Y.Z"`` satırından okunur. ``pyproject.toml`` varsa oradaki ``version`` aynı
olmalıdır. .NET uygulamalarında (ör. MouseJiggler) sürüm ``src/<Proje>/<Proje>.csproj`` içindeki
``<Version>X.Y.Z</Version>`` öğesidir. Sürüm yalnızca sayılardan oluşmalı (Inno Setup'ın VersionInfoVersion kuralı).
Çıkış kodları: 1 = tutarsız ya da geçersiz sürüm, 2 = sürüm bulunamadı.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

VERSION_LINE = re.compile(r'^__version__\s*=\s*"([^"]*)"', re.MULTILINE)
CSPROJ_LINE = re.compile(r"<Version>([^<]*)</Version>")
PYPROJECT_LINE = re.compile(r'^version\s*=\s*"([^"]*)"', re.MULTILINE)
NUMERIC = re.compile(r"\d+(\.\d+){1,3}")


def version_file(app: Path) -> tuple[Path, re.Pattern[str]] | None:
    """Sürümü taşıyan dosya ve sürümü bulan desen."""
    for path in sorted(app.glob("src/*/__init__.py")) + sorted(app.glob("*.py")):
        if VERSION_LINE.search(path.read_text(encoding="utf-8")):
            return path, VERSION_LINE
    for path in sorted(app.glob("src/*/*.csproj")):
        if CSPROJ_LINE.search(path.read_text(encoding="utf-8")):
            return path, CSPROJ_LINE
    return None


def bump(version: str) -> str:
    parts = version.split(".")
    parts[-1] = str(int(parts[-1]) + 1)
    return ".".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("app", type=Path, help="uygulama klasörü")
    parser.add_argument("--bump", action="store_true", help="sürümü bir yama artırıp dosyalara yaz")
    args = parser.parse_args(argv)

    found = version_file(args.app)
    if found is None:
        print(f"{args.app}: __version__ / <Version> bulunamadı", file=sys.stderr)
        return 2
    source, pattern = found
    text = source.read_text(encoding="utf-8")
    version = pattern.search(text).group(1)
    if not NUMERIC.fullmatch(version):
        print(f"{source}: sürüm yalnızca sayılardan oluşmalı (ör. 1.2.3): {version!r}", file=sys.stderr)
        return 1
    pyproject = args.app / "pyproject.toml"
    py_text = pyproject.read_text(encoding="utf-8") if pyproject.exists() else None
    if py_text is not None:
        match = PYPROJECT_LINE.search(py_text)
        if match is None or match.group(1) != version:
            print(f"{pyproject}: version ({match.group(1) if match else 'yok'}) ile {source.name} "
                  f"__version__ ({version}) aynı olmalı", file=sys.stderr)
            return 1

    if args.bump:
        new = bump(version)
        replacement = f"<Version>{new}</Version>" if pattern is CSPROJ_LINE else f'__version__ = "{new}"'
        source.write_text(pattern.sub(replacement, text, count=1), encoding="utf-8")
        if py_text is not None:
            pyproject.write_text(PYPROJECT_LINE.sub(f'version = "{new}"', py_text, count=1), encoding="utf-8")
        version = new
    print(version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
