"""Bir sürümün paketlerinden imzalı ``update.json`` ve ``update.json.sig`` üretir (CI yayın işi).

    UPDATE_SIGNING_KEY=<base64 seed> python scripts/make_update_manifest.py \\
        --slug clipboard-manager --version 0.2.0 --dist win-dist --dist mac-dist --out release

Paket türü dosya adından anlaşılır; tanınmayan dosyalar (ör. ``.dmg``) manifeste girmez.
Çıkış kodları: 2 = imza anahtarı yok, 3 = hiç paket bulunamadı.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = "Wedrox-Tufy/UsefulDesktopApps"
KIND_SUFFIXES = {
    "-windows-setup.exe": "windows-installer",
    "-windows-portable.zip": "windows-portable",
    "-macos-app.zip": "macos-app",
    "-windows.exe": "windows-exe",
}


def kind_of(name: str, version: str) -> str | None:
    for suffix, kind in KIND_SUFFIXES.items():
        if name.endswith(f"-{version}{suffix}"):
            return kind
    return None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_key(key_file: Path | None):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    text = key_file.read_text().strip() if key_file else os.environ.get("UPDATE_SIGNING_KEY", "").strip()
    if not text:
        return None
    return Ed25519PrivateKey.from_private_bytes(base64.b64decode(text))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--slug", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--dist", type=Path, action="append", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--key-file", type=Path, help="(test) base64 seed dosyası; yoksa UPDATE_SIGNING_KEY")
    args = parser.parse_args(argv)

    key = load_key(args.key_file)
    if key is None:
        print("UPDATE_SIGNING_KEY secret'ı tanımlı değil; sürüm yayınlanamaz. Kök README › Sürüm yayınlama.",
              file=sys.stderr)
        return 2

    assets: dict[str, dict] = {}
    for folder in args.dist:
        for path in sorted(folder.rglob("*")):
            kind = kind_of(path.name, args.version) if path.is_file() else None
            if kind is None:
                continue
            if kind in assets:
                print(f"Aynı türde iki paket: {assets[kind]['name']} ve {path.name}", file=sys.stderr)
                return 3
            assets[kind] = {"name": path.name, "sha256": _sha256(path), "size": path.stat().st_size}
    if not assets:
        print("Hiç paket bulunamadı.", file=sys.stderr)
        return 3

    manifest = {
        "schema": 1,
        "app": args.slug,
        "version": args.version,
        "published_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "notes_url": f"https://github.com/{REPO}/releases/tag/{args.slug}-v{args.version}",
        "assets": assets,
    }
    raw = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "update.json").write_bytes(raw)
    (args.out / "update.json.sig").write_bytes(base64.b64encode(key.sign(raw)))
    print(f"{args.slug} {args.version}: {', '.join(a['name'] for a in assets.values())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
