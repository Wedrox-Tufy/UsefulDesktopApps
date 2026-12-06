"""Windows paketlerini üretir.

Kullanım (bu klasörde, ``pip install -r requirements-dev.txt`` sonrası):

    python build.py              # simge + PyInstaller + taşınabilir zip + (Inno Setup varsa) kurulum
    python build.py --no-package # yalnızca PyInstaller çıktısı

Çıktılar ``dist/`` klasörüne yazılır: ``ForceDelete/`` (uygulama klasörü),
``ForceDelete-<sürüm>-windows-portable.zip`` ve Inno Setup kuruluysa ``ForceDelete-<sürüm>-windows-setup.exe``.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from force_delete import APP_NAME, __version__  # noqa: E402

BUILD = ROOT / "build"
DIST = ROOT / "dist"
ICONS = BUILD / "icons"


def run(cmd: list) -> None:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True)


def make_icon() -> Path:
    """Uygulama simgesini (kilitli çöp kutusu) koddan çizer."""
    from PIL import Image, ImageDraw

    size = 1024
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((40, 40, size - 40, size - 40), radius=200, fill=(200, 45, 45, 255))
    white = (255, 255, 255, 255)
    # Çöp kutusu
    d.rounded_rectangle((250, 250, 650, 310), radius=24, fill=white)          # kapak
    d.rounded_rectangle((390, 200, 510, 260), radius=20, fill=white)          # tutamak
    d.polygon([(285, 340), (615, 340), (585, 800), (315, 800)], fill=white)   # gövde
    red = (200, 45, 45, 255)
    for x in (375, 450, 525):
        d.rounded_rectangle((x - 16, 400, x + 16, 740), radius=16, fill=red)
    # Açık asma kilit
    d.rounded_rectangle((566, 556, 894, 844), radius=56, fill=red)            # kilidi gövdeden ayıran boşluk
    d.arc((630, 470, 830, 690), start=180, end=320, fill=white, width=44)
    d.rounded_rectangle((590, 580, 870, 820), radius=40, fill=white)
    d.ellipse((706, 655, 754, 703), fill=red)
    d.rectangle((721, 690, 739, 760), fill=red)

    ICONS.mkdir(parents=True, exist_ok=True)
    ico = ICONS / "app.ico"
    image.save(ICONS / "app.png")
    image.save(ico, sizes=[(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
    return ico


def pyinstaller() -> None:
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", DIST,
         "--workpath", BUILD / "pyinstaller", ROOT / f"{APP_NAME}.spec"])


def write_version(folder: Path) -> Path:
    """Paketin içine sürüm dosyası yazar (uçtan uca güncelleme testi kurulu sürümü buradan okur)."""
    path = Path(folder) / "version.txt"
    path.write_text(__version__, "utf-8")
    return path


def package() -> list[Path]:
    write_version(DIST / APP_NAME)
    outputs = [Path(shutil.make_archive(str(DIST / f"{APP_NAME}-{__version__}-windows-portable"), "zip", DIST,
                                        APP_NAME))]
    iscc = shutil.which("iscc") or next(
        (p for p in (Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6" / "ISCC.exe",
                     Path(os.environ.get("ProgramFiles", "")) / "Inno Setup 6" / "ISCC.exe") if p.exists()),
        None,
    )
    if iscc:
        run([iscc, f"/DAppVersion={__version__}", f"/DSourceDir={DIST / APP_NAME}", f"/DOutputDir={DIST}",
             f"/DIconFile={ICONS / 'app.ico'}", ROOT / "packaging" / "windows" / f"{APP_NAME}.iss"])
        outputs.append(DIST / f"{APP_NAME}-{__version__}-windows-setup.exe")
    else:
        print("! Inno Setup (iscc) bulunamadı; yalnızca taşınabilir zip üretildi.")
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-package", action="store_true", help="zip/kurulum paketi üretme")
    args = parser.parse_args()
    if sys.platform != "win32":
        print("ForceDelete yalnızca Windows'ta derlenir.")
        return 1
    make_icon()
    pyinstaller()
    outputs = [] if args.no_package else package()
    print("\nTamam:")
    for path in [DIST / APP_NAME, *outputs]:
        print("  ", path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
