"""Kurulum ve dağıtım paketlerini üretir.

Kullanım (bu klasörde, ``pip install -r requirements-dev.txt`` sonrası):

    python build.py              # simgeler + PyInstaller + platform paketi
    python build.py --no-package # yalnızca PyInstaller çıktısı

Çıktılar ``dist/`` klasörüne yazılır:

* Windows: ``ClipboardManager/`` (taşınabilir klasör), ``ClipboardManager-<sürüm>-windows-portable.zip``
  ve Inno Setup kuruluysa ``ClipboardManager-<sürüm>-windows-setup.exe``
* macOS: ``ClipboardManager.app``, ``ClipboardManager-<sürüm>-macos.dmg`` (insanlar için) ve
  ``ClipboardManager-<sürüm>-macos-app.zip`` (otomatik güncelleyici için)

macOS'ta ``MACOS_SIGNING_IDENTITY`` (ve isteğe bağlı ``MACOS_SIGNING_KEYCHAIN``) ortam değişkeni varsa
paket bu sabit sertifikayla imzalanır; böylece güncellemeler arasında izinler (Erişilebilirlik, anahtar
zinciri) korunur. Yoksa ad-hoc imza atılır.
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

from clipboard_manager import APP_DISPLAY_NAME, APP_NAME, __version__  # noqa: E402

BUILD = ROOT / "build"
DIST = ROOT / "dist"
ICONS = BUILD / "icons"


def signing_command(app: Path, env=os.environ) -> list[str]:
    identity = env.get("MACOS_SIGNING_IDENTITY")
    if not identity:
        return ["codesign", "--force", "--deep", "--sign", "-", str(app)]
    keychain = env.get("MACOS_SIGNING_KEYCHAIN")
    return ["codesign", "--force", "--deep", "--sign", identity, *(["--keychain", keychain] if keychain else []),
            str(app)]


def write_version(folder: Path) -> Path:
    """Paketin içine sürüm dosyası yazar (uçtan uca güncelleme testi kurulu sürümü buradan okur)."""
    path = Path(folder) / "version.txt"
    path.write_text(__version__, "utf-8")
    return path


def app_zip_path() -> Path:
    return DIST / f"{APP_NAME}-{__version__}-macos-app.zip"


def app_zip_command(app: Path, out: Path) -> list[str]:
    # ditto, imzayı/sembolik bağlantıları/genişletilmiş öznitelikleri korur.
    return ["ditto", "-c", "-k", "--keepParent", str(app), str(out)]


def run(cmd: list[str], **kwargs) -> None:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kwargs)


def make_icons() -> None:
    """Uygulama simgesini koddan çizip .ico/.icns dosyalarına dönüştürür."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PIL import Image
    from PySide6.QtGui import QGuiApplication

    from clipboard_manager.ui.icons import app_icon

    if QGuiApplication.instance() is None:
        make_icons.app = QGuiApplication([])  # QPixmap için gerekli; çöp toplanmasın diye saklanır
    ICONS.mkdir(parents=True, exist_ok=True)
    png = ICONS / "app.png"
    app_icon().pixmap(1024, 1024).save(str(png))
    image = Image.open(png)
    image.save(ICONS / "app.ico", sizes=[(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
    if sys.platform == "darwin":
        image.save(ICONS / "app.icns")


def pyinstaller() -> None:
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", DIST,
         "--workpath", BUILD / "pyinstaller", ROOT / f"{APP_NAME}.spec"])


def package_windows() -> list[Path]:
    outputs = []
    folder = DIST / APP_NAME
    write_version(folder)
    archive = shutil.make_archive(str(DIST / f"{APP_NAME}-{__version__}-windows-portable"), "zip", DIST, APP_NAME)
    outputs.append(Path(archive))

    iscc = shutil.which("iscc") or next(
        (p for p in (Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6" / "ISCC.exe",
                     Path(os.environ.get("ProgramFiles", "")) / "Inno Setup 6" / "ISCC.exe") if p.exists()),
        None,
    )
    if iscc:
        run([iscc, f"/DAppVersion={__version__}", f"/DSourceDir={folder}", f"/DOutputDir={DIST}",
             f"/DIconFile={ICONS / 'app.ico'}", ROOT / "packaging" / "windows" / "ClipboardManager.iss"])
        outputs.append(DIST / f"{APP_NAME}-{__version__}-windows-setup.exe")
    else:
        print("! Inno Setup (iscc) bulunamadı; yalnızca taşınabilir zip üretildi.")
    return outputs


def package_macos() -> list[Path]:
    app = DIST / f"{APP_NAME}.app"
    write_version(app / "Contents" / "Resources")  # imzadan önce: imza paketin içeriğini kapsar
    # Apple Silicon her pakette bir imza ister; sertifika yoksa ad-hoc imza atılır.
    run(signing_command(app))
    archive = app_zip_path()
    archive.unlink(missing_ok=True)
    run(app_zip_command(app, archive))
    staging = BUILD / "dmg"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    shutil.copytree(app, staging / app.name, symlinks=True)
    (staging / "Applications").symlink_to("/Applications")
    dmg = DIST / f"{APP_NAME}-{__version__}-macos.dmg"
    dmg.unlink(missing_ok=True)
    run(["hdiutil", "create", "-volname", APP_DISPLAY_NAME, "-srcfolder", staging, "-ov", "-format", "UDZO", dmg])
    return [dmg, archive]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-package", action="store_true", help="Kurulum paketi/zip/dmg üretme")
    args = parser.parse_args()

    make_icons()
    pyinstaller()
    outputs: list[Path] = []
    if not args.no_package:
        if sys.platform == "win32":
            outputs = package_windows()
        elif sys.platform == "darwin":
            outputs = package_macos()
    print("\nTamam:")
    for path in [DIST / (f"{APP_NAME}.app" if sys.platform == "darwin" else APP_NAME), *outputs]:
        print("  ", path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
