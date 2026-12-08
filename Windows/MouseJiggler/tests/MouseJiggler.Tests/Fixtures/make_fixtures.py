"""C# testleri için imzalı manifest örneklerini üretir (.NET'te Ed25519 imzalama olmadığı için).

    python Windows/MouseJiggler/tests/MouseJiggler.Tests/Fixtures/make_fixtures.py

Her örnek için Python güncelleyicisinin (ClipboardManager'daki kaynak ``updater.py``) verdiği sonuç da yazılır;
C# testleri aynı sonucu bekler, böylece iki uygulama birbirinden ayrılırsa test başarısız olur.

Yalnızca testlere ait, herkesçe bilinen sabit bir anahtar kullanır (Ed25519 imzaları belirlenimcidir; çıktı her
seferinde aynıdır). Gerçek yayın anahtarıyla ilgisi yoktur. Gereksinim: ``cryptography`` (scripts/requirements.txt).
"""

import base64
import json
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "CrossPlatform" / "ClipboardManager" / "src"))
from clipboard_manager import updater  # noqa: E402 - Python güncelleyicisi ölçüt olarak kullanılır

KEY = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))  # yalnızca test
NAME = "MouseJiggler-2.0.1-windows.exe"


def manifest(app="mouse-jiggler", version="2.0.1", schema=1, assets=None):
    if assets is None:
        assets = {"windows-exe": {"name": NAME, "sha256": "ab" * 32, "size": 10}}
    return json.dumps({"schema": schema, "app": app, "version": version, "published_at": "2026-12-08T10:00:00Z",
                       "notes_url": "https://example.invalid/notes", "assets": assets}).encode()


def entry(name=NAME, sha="ab" * 32, size=10):
    return {"windows-exe": {"name": name, "sha256": sha, "size": size}}


CASES = {
    "ok": manifest(),
    "wrong_app": manifest(app="clipboard-manager"),
    "wrong_version": manifest(version="9.9.9"),
    "schema2": manifest(schema=2),
    "not_object": b"[1, 2, 3]",
    "bad_sha_upper": manifest(assets=entry(sha="AB" * 32)),
    "bad_sha_short": manifest(assets=entry(sha="ab" * 31)),
    "bad_size_zero": manifest(assets=entry(size=0)),
    "bad_size_float": manifest(assets=entry(size=1.5)),
    "bad_size_string": manifest(assets=entry(size="10")),
    "bad_size_bool": manifest(assets=entry(size=True)),
    "bad_sha_newline": manifest(assets=entry(sha="ab" * 32 + "\n")),
}
for i, name in enumerate(["../evil.exe", "a/b.exe", "a\\b.exe", "", "x..exe", "with space.exe", "ğ.exe", "a.exe\n"]):
    CASES[f"unsafe_name_{i}"] = manifest(assets=entry(name=name))


def python_verdict(raw: bytes, signature: bytes) -> str:
    """Python güncelleyicisinin aynı girdiye verdiği sonuç: "OK" ya da hata iletisi. C# birebir aynısını vermeli."""
    try:
        updater.parse_manifest(raw, signature, slug="mouse-jiggler", tag_version="2.0.1",
                               public_key=KEY.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw),
                               asset_urls={NAME: "https://example.invalid/dl"})
        return "OK"
    except updater.UpdateError as exc:
        return str(exc)


def main():
    out = {
        "public_key": base64.b64encode(KEY.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode(),
        "slug": "mouse-jiggler",
        "tag_version": "2.0.1",
        "asset_name": NAME,
        "cases": {label: {"manifest": base64.b64encode(raw).decode(),
                          "signature": base64.b64encode(KEY.sign(raw)).decode(),
                          "python": python_verdict(raw, base64.b64encode(KEY.sign(raw)))}
                  for label, raw in CASES.items()},
        # cryptography ile üretilmiş ek imzalar: C# doğrulayıcısıyla aynı sonucu vermeli.
        "vectors": [],
    }
    for i in range(8):
        key = Ed25519PrivateKey.from_private_bytes(bytes([i + 1] * 32))
        message = bytes(range(i * 7)) * (i + 1)
        out["vectors"].append({
            "public_key": key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex(),
            "message": message.hex(),
            "signature": key.sign(message).hex(),
        })
    path = Path(__file__).with_name("signed_manifests.json")
    path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"{path}: {len(CASES)} örnek, {len(out['vectors'])} imza")


if __name__ == "__main__":
    main()
