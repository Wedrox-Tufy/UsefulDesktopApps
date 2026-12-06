"""build.py yardımcıları: macOS imza komutu, sürüm dosyası, güncelleme zip'i."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("build_script", ROOT / "build.py")
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)


def test_adhoc_when_no_identity():
    assert build.signing_command(Path("A.app"), {}) == ["codesign", "--force", "--deep", "--sign", "-", "A.app"]


def test_identity_and_keychain_used():
    env = {"MACOS_SIGNING_IDENTITY": "UsefulDesktopApps Code Signing", "MACOS_SIGNING_KEYCHAIN": "/tmp/k.keychain"}
    assert build.signing_command(Path("A.app"), env) == [
        "codesign", "--force", "--deep", "--sign", "UsefulDesktopApps Code Signing",
        "--keychain", "/tmp/k.keychain", "A.app"]
    env.pop("MACOS_SIGNING_KEYCHAIN")
    assert build.signing_command(Path("A.app"), env)[-2:] == ["UsefulDesktopApps Code Signing", "A.app"]


def test_write_version(tmp_path):
    path = build.write_version(tmp_path)
    assert path == tmp_path / "version.txt" and path.read_text("utf-8") == build.__version__


def test_app_zip_command_and_name():
    out = build.app_zip_path()
    assert out.name == f"{build.APP_NAME}-{build.__version__}-macos-app.zip"
    assert build.app_zip_command(Path("A.app"), out) == ["ditto", "-c", "-k", "--keepParent", "A.app", str(out)]
