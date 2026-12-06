"""Ortak ``updater.py`` dosyasının her uygulamadaki kopyası kaynakla bayt bayt aynı mı?

Kaynak kopya ilk satırdakidir; değişiklik orada yapılır ve diğerlerine kopyalanır:

    python scripts/check_updater_copies.py          # denetle
    python scripts/check_updater_copies.py --sync   # kaynağı diğerlerine kopyala
"""

from __future__ import annotations

import argparse
import difflib
import shutil
import sys
from pathlib import Path

COPIES = [
    "CrossPlatform/ClipboardManager/src/clipboard_manager/updater.py",  # kaynak
    "CrossPlatform/ImageToPdf/src/image_to_pdf/updater.py",
    "Windows/ForceDelete/src/force_delete/updater.py",
    "Windows/MouseJiggler/updater.py",
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--sync", action="store_true", help="kaynağı diğer kopyaların üzerine yaz")
    args = parser.parse_args(argv)

    source = args.root / COPIES[0]
    if not source.exists():
        print(f"Kaynak bulunamadı: {COPIES[0]}")
        return 1
    expected = source.read_bytes()
    failed = False
    for rel in COPIES[1:]:
        path = args.root / rel
        if args.sync:
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, path)
            continue
        if not path.exists():
            print(f"EKSİK: {rel}")
            failed = True
        elif path.read_bytes() != expected:
            print(f"FARKLI: {rel}")
            diff = difflib.unified_diff(expected.decode("utf-8", "replace").splitlines(),
                                        path.read_bytes().decode("utf-8", "replace").splitlines(),
                                        COPIES[0], rel, lineterm="", n=1)
            print("\n".join(list(diff)[:40]))
            failed = True
    if failed:
        print("\nDüzeltmek için: python scripts/check_updater_copies.py --sync")
        return 1
    print(f"{len(COPIES)} kopya aynı.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
