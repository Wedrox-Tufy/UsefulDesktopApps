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
    if sys.platform != "win32":  # Windows'ta POSIX izin bitleri yok; dosya kullanıcı profilinde kalır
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


# --- read_version.py ------------------------------------------------------------------------------------ #

def make_app(tmp_path, version="0.1.0", pyproject="0.1.0", single_file=False):
    app = tmp_path / "App"
    if single_file:
        app.mkdir(parents=True)
        (app / "tool.py").write_text(f'"""x"""\nimport os\n\n__version__ = "{version}"\n')
    else:
        (app / "src" / "pkg").mkdir(parents=True)
        (app / "src" / "pkg" / "__init__.py").write_text(f'APP_NAME = "X"\n__version__ = "{version}"\n')
    if pyproject is not None:
        (app / "pyproject.toml").write_text(f'[project]\nname = "x"\nversion = "{pyproject}"\n')
    return app


def test_read_version_package_and_single_file(tmp_path):
    r = run("read_version.py", make_app(tmp_path / "a"))
    assert (r.returncode, r.stdout.strip()) == (0, "0.1.0")
    r = run("read_version.py", make_app(tmp_path / "b", "1.0.0", pyproject=None, single_file=True))
    assert (r.returncode, r.stdout.strip()) == (0, "1.0.0")


def test_read_version_mismatch_with_pyproject_fails(tmp_path):
    r = run("read_version.py", make_app(tmp_path, "0.2.0", pyproject="0.1.0"))
    assert r.returncode == 1 and "pyproject" in r.stderr


def test_read_version_bump_sets_next_patch_everywhere(tmp_path):
    app = make_app(tmp_path, "0.2.9", pyproject="0.2.9")
    r = run("read_version.py", app, "--bump")
    assert (r.returncode, r.stdout.strip()) == (0, "0.2.10")
    assert run("read_version.py", app).stdout.strip() == "0.2.10"
    assert 'version = "0.2.10"' in (app / "pyproject.toml").read_text()


def test_read_version_rejects_non_numeric(tmp_path):
    # Inno Setup'ın VersionInfoVersion'ı yalnızca sayısal sürüm kabul eder.
    r = run("read_version.py", make_app(tmp_path, "0.2.0-beta", pyproject=None))
    assert r.returncode == 1


def make_dotnet_app(folder, version="2.0.0"):
    project = folder / "src" / "MyApp"
    project.mkdir(parents=True)
    (project / "MyApp.csproj").write_text(
        f'<Project Sdk="Microsoft.NET.Sdk">\n  <PropertyGroup>\n    <Version>{version}</Version>\n'
        "  </PropertyGroup>\n</Project>\n", encoding="utf-8")
    return folder


def test_read_version_dotnet_project(tmp_path):
    r = run("read_version.py", make_dotnet_app(tmp_path))
    assert (r.returncode, r.stdout.strip()) == (0, "2.0.0")


def test_read_version_bump_dotnet_project(tmp_path):
    app = make_dotnet_app(tmp_path, "2.0.9")
    r = run("read_version.py", app, "--bump")
    assert (r.returncode, r.stdout.strip()) == (0, "2.0.10")
    text = (app / "src" / "MyApp" / "MyApp.csproj").read_text(encoding="utf-8")
    assert "<Version>2.0.10</Version>" in text and text.count("<Version>") == 1


def test_read_version_dotnet_rejects_non_numeric(tmp_path):
    assert run("read_version.py", make_dotnet_app(tmp_path, "2.0.0-beta")).returncode == 1


def test_read_version_real_mouse_jiggler():
    r = run("read_version.py", ROOT / "Windows" / "MouseJiggler")
    assert r.returncode == 0 and r.stdout.strip().count(".") == 2


def test_mouse_jiggler_csharp_updater_matches_python_constants():
    """C# güncelleyicisi (MouseJiggler) Python'la aynı anahtar, depo ve ortam değişkenlerini kullanmalı."""
    import re

    source = (ROOT / "Windows" / "MouseJiggler" / "src" / "MouseJiggler" / "Updates" / "UpdateFeed.cs").read_text("utf-8")
    consts = dict(re.findall(r'public const string (\w+) = "([^"]*)";', source))
    assert consts["PublicKeyBase64"] == updater.PUBLIC_KEY_B64
    assert consts["Repo"] == updater.REPO
    assert consts["DefaultFeed"] == updater.DEFAULT_FEED
    assert (consts["EnvFeed"], consts["EnvPubKey"], consts["EnvDisable"], consts["EnvSmoke"]) == (
        updater.ENV_FEED, updater.ENV_PUBKEY, updater.ENV_DISABLE, updater.ENV_SMOKE)


# --- e2e_update.py -------------------------------------------------------------------------------------- #

sys.path.insert(0, str(SCRIPTS))


def test_e2e_release_listing_and_routes(tmp_path):
    import e2e_update as e

    listing = e.release_listing("http://127.0.0.1:5", "image-to-pdf", "0.2.1",
                                ["ImageToPdf-0.2.1-windows-setup.exe", "update.json", "update.json.sig"])
    (release,) = listing
    assert release["tag_name"] == "image-to-pdf-v0.2.1" and release["draft"] is False
    assert release["prerelease"] is False and release["published_at"].endswith("Z")
    urls = [a["browser_download_url"] for a in release["assets"]]
    assert urls[0] == "http://127.0.0.1:5/dl/ImageToPdf-0.2.1-windows-setup.exe"
    # Güncelleyicinin seçicisi bu listeyi kabul eder
    assert updater.select_release(listing, "image-to-pdf") is release


def test_e2e_inno_install_command():
    import e2e_update as e

    cmd = e.inno_install_command(Path("s.exe"), Path(r"C:\Temp\Gökçe Ş\App"), "autostart")
    assert cmd == ["s.exe", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL",
                   r"/DIR=C:\Temp\Gökçe Ş\App", "/TASKS=autostart"]


def test_e2e_find_asset(tmp_path):
    import e2e_update as e

    (tmp_path / "ClipboardManager-0.2.0-windows-setup.exe").write_bytes(b"x")
    (tmp_path / "ClipboardManager-0.2.0-windows-portable.zip").write_bytes(b"x")
    assert e.find_asset(tmp_path, "windows-installer").name == "ClipboardManager-0.2.0-windows-setup.exe"
    with pytest.raises(SystemExit):
        e.find_asset(tmp_path, "macos-app")


def test_e2e_feed_serves_signed_release(tmp_path, key):
    import e2e_update as e
    import urllib.request

    new = tmp_path / "new"
    files = make_dist(new, "0.2.1")
    feed = e.Feed("clipboard-manager", "0.2.1", new, tmp_path / "work", key_file=key[0])
    try:
        env = feed.env()
        assert env[updater.ENV_FEED] == feed.url and env[updater.ENV_SMOKE] == "1"
        m = updater.fetch_latest("clipboard-manager", "0.2.0", feed=feed.url, public_key=key[1])
        assert m.version == "0.2.1" and set(m.assets) == {"windows-installer", "windows-portable", "macos-app"}
        path = updater.download(m.assets["windows-installer"], tmp_path / "dl", user_agent="t")
        assert path.read_bytes() == files["ClipboardManager-0.2.1-windows-setup.exe"]
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"{feed.url}/dl/..%2Fsecret")
    finally:
        feed.close()


# --- publish_release.py --------------------------------------------------------------------------------- #

def test_publish_selects_release_files(tmp_path):
    import publish_release as p

    (tmp_path / "a" / "win").mkdir(parents=True)
    (tmp_path / "a" / "mac").mkdir(parents=True)
    (tmp_path / "out").mkdir()
    for name in ("ImageToPdf-0.2.0-windows-setup.exe", "ImageToPdf-0.2.0-windows-portable.zip"):
        (tmp_path / "a" / "win" / name).write_bytes(b"x")
    for name in ("ImageToPdf-0.2.0-macos.dmg", "ImageToPdf-0.2.0-macos-app.zip", "ImageToPdf-0.1.0-macos.dmg"):
        (tmp_path / "a" / "mac" / name).write_bytes(b"x")
    (tmp_path / "out" / "update.json").write_text("{}")
    (tmp_path / "out" / "update.json.sig").write_text("s")
    names = [f.name for f in p.release_files([tmp_path / "a", tmp_path / "out"], "0.2.0")]
    assert names == ["ImageToPdf-0.2.0-macos-app.zip", "ImageToPdf-0.2.0-macos.dmg",
                     "ImageToPdf-0.2.0-windows-portable.zip", "ImageToPdf-0.2.0-windows-setup.exe",
                     "update.json", "update.json.sig"]
    (tmp_path / "out" / "update.json.sig").unlink()
    with pytest.raises(SystemExit):
        p.release_files([tmp_path / "a", tmp_path / "out"], "0.2.0")


def test_publish_release_payloads():
    import publish_release as p

    body = p.create_payload("image-to-pdf", "Image to PDF", "0.2.0", "abc123")
    assert body == {"tag_name": "image-to-pdf-v0.2.0", "target_commitish": "abc123", "name": "Image to PDF 0.2.0",
                    "body": body["body"], "draft": True, "make_latest": "false"}
    assert p.upload_url("Wedrox-Tufy/UsefulDesktopApps", 42, "a b+c.exe") == \
        "https://uploads.github.com/repos/Wedrox-Tufy/UsefulDesktopApps/releases/42/assets?name=a%20b%2Bc.exe"


def test_e2e_posix_pids_matches_decomposed_paths(monkeypatch):
    # macOS "open" ile açılan uygulamanın yolu ps çıktısında ayrışık (NFD) Unicode olarak görünür.
    import unicodedata

    import e2e_update as e

    nfc = "/private/var/x/Uygulamalar (Gökçe Ş)/App.app"
    ps_out = f"  4242 {unicodedata.normalize('NFD', nfc)}/Contents/MacOS/App\n  4243 /bin/sh\n"
    monkeypatch.setattr(e.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=ps_out, stderr=""))
    assert e.posix_pids(nfc) == [4242]
    assert e.posix_pids(unicodedata.normalize("NFD", nfc)) == [4242]


def test_e2e_only_bundle_left_waits_for_helper_cleanup(tmp_path, monkeypatch):
    # Yardımcı betik yeni paketi yerine koyduktan sonra geçici klasörü siler; sürüm dosyası daha önce görünür.
    import threading

    import e2e_update as e

    (tmp_path / "App.app").mkdir()
    leftover = tmp_path / ".App.update-1234"
    leftover.mkdir()
    timer = threading.Timer(1.5, leftover.rmdir)
    timer.start()
    try:
        e.wait_only_bundle_left(tmp_path, "App.app", timeout=10)
    finally:
        timer.cancel()
    assert not leftover.exists()
    leftover.mkdir()
    with pytest.raises(SystemExit):
        e.wait_only_bundle_left(tmp_path, "App.app", timeout=1)
