"""PyInstaller giriş noktası."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from clipboard_manager.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
