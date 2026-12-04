# -*- mode: python ; coding: utf-8 -*-
# PyInstaller yapılandırması (Windows ve macOS için tek dosya). Doğrudan değil, build.py üzerinden çalıştırın.
import sys
from pathlib import Path

ROOT = Path(SPECPATH)
sys.path.insert(0, str(ROOT / "src"))
from image_to_pdf import APP_DISPLAY_NAME, APP_NAME, BUNDLE_ID, __version__  # noqa: E402

IS_MAC = sys.platform == "darwin"

icon_file = ROOT / "build" / "icons" / ("app.icns" if IS_MAC else "app.ico")
icon = str(icon_file) if icon_file.exists() else None

hiddenimports = ["pillow_heif"]

# Kullanılmayan büyük modüller pakete girmesin (boyut ve açılış süresi için).
excludes = [
    "tkinter", "unittest", "pydoc", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtSql",
    "PySide6.QtOpenGL", "PySide6.QtPdf", "PySide6.QtTest", "PySide6.QtConcurrent", "PySide6.QtNetwork",
    "numpy", "pypdfium2", "pytest",
]

a = Analysis(
    [str(ROOT / "launcher.py")],
    pathex=[str(ROOT / "src")],
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)


def _keep(entry) -> bool:
    """Qt çevirilerinden yalnızca Türkçe/İngilizce temel çevirileri tut (~7 MB tasarruf)."""
    dest = entry[0].replace("\\", "/")
    if "/translations/" in dest:
        name = dest.rsplit("/", 1)[-1]
        return name.startswith(("qtbase_tr", "qtbase_en"))
    return True


a.datas = [d for d in a.datas if _keep(d)]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,  # onedir: tek dosyaya göre çok daha hızlı açılır
    name=APP_NAME,
    console=False,
    icon=icon,
    upx=False,
    argv_emulation=False,  # dosyalar Qt'nin QFileOpenEvent'i ile alınır
)

coll = COLLECT(exe, a.binaries, a.datas, name=APP_NAME, upx=False)

if IS_MAC:
    app = BUNDLE(
        coll,
        name=f"{APP_NAME}.app",
        icon=icon,
        bundle_identifier=BUNDLE_ID,
        version=__version__,
        info_plist={
            "CFBundleName": APP_DISPLAY_NAME,
            "CFBundleDisplayName": APP_DISPLAY_NAME,
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": __version__,
            "LSMinimumSystemVersion": "11.0",
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "MIT License",
            # Finder › Birlikte Aç menüsünde ve Dock simgesine görsel bırakınca görünsün.
            "CFBundleDocumentTypes": [{
                "CFBundleTypeName": "Image",
                "CFBundleTypeRole": "Viewer",
                "LSHandlerRank": "Alternate",
                "LSItemContentTypes": ["public.image"],
            }],
        },
    )
