import os
import sys
from pathlib import Path

# Linux'ta (konteyner/CI) Qt arayüz testleri ekransız çalışsın. Windows/macOS CI'da ayrıca ayarlanır.
if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import pytest

from .helpers import quadrant_image


@pytest.fixture
def quad():
    return quadrant_image
