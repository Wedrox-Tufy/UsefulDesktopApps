# -*- mode: python ; coding: utf-8 -*-
# PyInstaller yapılandırması (Windows, klasör çıktısı). Doğrudan değil, build.py üzerinden çalıştırın.
import sys
from pathlib import Path

ROOT = Path(SPECPATH)
sys.path.insert(0, str(ROOT / "src"))
from force_delete import APP_NAME  # noqa: E402

icon_file = ROOT / "build" / "icons" / "app.ico"
icon = str(icon_file) if icon_file.exists() else None
datas = [(str(icon_file), ".")] if icon_file.exists() else []

a = Analysis(
    [str(ROOT / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    excludes=["unittest", "pydoc", "pytest", "PIL", "numpy", "test"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,  # onedir: sağ tıklayınca pencere tek dosyaya göre çok daha hızlı açılır
    name=APP_NAME,
    console=False,
    icon=icon,
    upx=False,
)

coll = COLLECT(exe, a.binaries, a.datas, name=APP_NAME, upx=False)
