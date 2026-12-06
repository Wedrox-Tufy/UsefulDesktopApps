"""build.py yardımcıları (Windows gerektirmez)."""

import importlib.util
from pathlib import Path

from force_delete import __version__

ROOT = Path(__file__).resolve().parents[2]


def load_build():
    spec = importlib.util.spec_from_file_location("fd_build", ROOT / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_write_version(tmp_path):
    build = load_build()
    path = build.write_version(tmp_path)
    assert path == tmp_path / "version.txt" and path.read_text("utf-8") == __version__
