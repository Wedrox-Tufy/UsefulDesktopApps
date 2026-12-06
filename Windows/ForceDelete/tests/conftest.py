import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


@pytest.fixture(scope="session")
def tk_root():
    # Tüm arayüz testleri için tek bir Tk yorumlayıcısı: Windows'ta birden çok tk.Tk() oluşturmak
    # "tcl_findLibrary" / "Can't find a usable init.tcl" hatalarına yol açıyor. Her pencere bir Toplevel olur.
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()
