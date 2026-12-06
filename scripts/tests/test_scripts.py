"""Depo geneli güncelleme betiklerinin testleri: ``python -m pytest scripts/tests``."""

import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, NoEncryption, PublicFormat

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(ROOT / "CrossPlatform" / "ClipboardManager" / "src"))

from clipboard_manager import updater  # noqa: E402


def run(script, *args, env=None, cwd=None):
    import os

    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True,
                          text=True, env={**os.environ, **(env or {})}, cwd=cwd)


@pytest.fixture
def key(tmp_path):
    private = Ed25519PrivateKey.generate()
    seed = private.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    path = tmp_path / "seed.txt"
    path.write_text(base64.b64encode(seed).decode())
    return path, private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def make_dist(folder: Path, version="0.2.0"):
    folder.mkdir(parents=True)
    files = {
        f"ClipboardManager-{version}-windows-setup.exe": b"setup",
        f"ClipboardManager-{version}-windows-portable.zip": b"portable",
        f"ClipboardManager-{version}-macos-app.zip": b"app",
        f"ClipboardManager-{version}-macos.dmg": b"dmg",  # insanlar için; manifestte yok
    }
    for name, data in files.items():
        (folder / name).write_bytes(data)
    return files


def test_manifest_roundtrip_verifies_with_updater(tmp_path, key):
    key_file, public = key
    files = make_dist(tmp_path / "win")
    out = tmp_path / "out"
    r = run("make_update_manifest.py", "--slug", "clipboard-manager", "--version", "0.2.0",
            "--dist", tmp_path / "win", "--out", out, "--key-file", key_file)
    assert r.returncode == 0, r.stderr
    raw = (out / "update.json").read_bytes()
    urls = {n: f"https://x/{n}" for n in files}
    m = updater.parse_manifest(raw, (out / "update.json.sig").read_bytes(), slug="clipboard-manager",
                               tag_version="0.2.0", public_key=public, asset_urls=urls)
    assert set(m.assets) == {"windows-installer", "windows-portable", "macos-app"}
    setup = m.assets["windows-installer"]
    assert setup.sha256 == hashlib.sha256(b"setup").hexdigest() and setup.size == 5
    assert json.loads(raw)["notes_url"].endswith("/releases/tag/clipboard-manager-v0.2.0")


def test_manifest_kinds_from_filenames(tmp_path, key):
    folder = tmp_path / "d"
    folder.mkdir()
    (folder / "MouseJiggler-1.0.0-windows.exe").write_bytes(b"exe")
    (folder / "MouseJiggler.exe").write_bytes(b"exe")  # sürümsüz ad yok sayılır
    out = tmp_path / "out"
    r = run("make_update_manifest.py", "--slug", "mouse-jiggler", "--version", "1.0.0", "--dist", folder,
            "--out", out, "--key-file", key[0])
    assert r.returncode == 0, r.stderr
    assets = json.loads((out / "update.json").read_text())["assets"]
    assert list(assets) == ["windows-exe"] and assets["windows-exe"]["name"] == "MouseJiggler-1.0.0-windows.exe"


def test_manifest_missing_key_exits_2(tmp_path):
    make_dist(tmp_path / "d")
    r = run("make_update_manifest.py", "--slug", "clipboard-manager", "--version", "0.2.0", "--dist",
            tmp_path / "d", "--out", tmp_path / "o", env={"UPDATE_SIGNING_KEY": ""})
    assert r.returncode == 2 and "UPDATE_SIGNING_KEY" in r.stderr
    assert not (tmp_path / "o" / "update.json").exists()


def test_manifest_no_assets_fails(tmp_path, key):
    (tmp_path / "empty").mkdir()
    r = run("make_update_manifest.py", "--slug", "clipboard-manager", "--version", "0.2.0", "--dist",
            tmp_path / "empty", "--out", tmp_path / "o", "--key-file", key[0])
    assert r.returncode == 3


def test_check_copies_detects_difference(tmp_path):
    sys.path.insert(0, str(SCRIPTS))
    import check_updater_copies as c

    for rel in c.COPIES:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("aynı\n")
    assert run("check_updater_copies.py", "--root", tmp_path).returncode == 0
    (tmp_path / c.COPIES[-1]).write_text("farklı\n")
    r = run("check_updater_copies.py", "--root", tmp_path)
    assert r.returncode == 1 and c.COPIES[-1] in r.stdout
    (tmp_path / c.COPIES[-1]).unlink()
    assert run("check_updater_copies.py", "--root", tmp_path).returncode == 1


def test_generate_keys_writes_secrets_only_to_file(tmp_path):
    out = tmp_path / "keys.txt"
    r = run("generate_signing_keys.py", "--out", out)
    assert r.returncode == 0, r.stderr
    values = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line and not line.startswith("#"))
    for secret in ("UPDATE_SIGNING_KEY", "MACOS_SIGNING_P12", "MACOS_SIGNING_P12_PASSWORD"):
        assert values[secret] and values[secret] not in r.stdout and values[secret] not in r.stderr
    assert values["UPDATE_PUBLIC_KEY"] in r.stdout
    seed = base64.b64decode(values["UPDATE_SIGNING_KEY"])
    public = Ed25519PrivateKey.from_private_bytes(seed).public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    assert base64.b64encode(public).decode() == values["UPDATE_PUBLIC_KEY"]
    assert (out.stat().st_mode & 0o077) == 0
    # p12 parola ile açılır ve kod imzalama sertifikası içerir
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import ExtendedKeyUsageOID

    _, cert, _ = pkcs12.load_key_and_certificates(base64.b64decode(values["MACOS_SIGNING_P12"]),
                                                  values["MACOS_SIGNING_P12_PASSWORD"].encode())
    assert "UsefulDesktopApps Code Signing" in cert.subject.rfc4514_string()
    from cryptography import x509

    eku = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert ExtendedKeyUsageOID.CODE_SIGNING in eku
    # var olan dosyanın üzerine yazmaz
    assert run("generate_signing_keys.py", "--out", out).returncode != 0
