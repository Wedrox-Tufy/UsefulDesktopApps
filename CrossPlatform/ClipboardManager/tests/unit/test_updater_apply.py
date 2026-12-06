"""Güncelleyicinin kurulum adımları: kurulum türü, Inno komutu, tek dosya exe takası, macOS yardımcı betiği."""

import os
import plistlib
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from clipboard_manager import updater as u

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX sh gerekir")


def make_bundle(path: Path, bundle_id="com.usefuldesktopapps.clipboardmanager", marker="old") -> Path:
    (path / "Contents" / "MacOS").mkdir(parents=True)
    with open(path / "Contents" / "Info.plist", "wb") as f:
        plistlib.dump({"CFBundleIdentifier": bundle_id}, f)
    (path / "Contents" / "MacOS" / "marker").write_text(marker)
    return path


def short_lived(seconds: float) -> subprocess.Popen:
    """Birkaç yüz ms yaşayan süreç; biter bitmez toplanır (zombi kalmaz, gerçek üst süreç gibi)."""
    p = subprocess.Popen([sys.executable, "-c", f"import time; time.sleep({seconds})"])
    threading.Thread(target=p.wait, daemon=True).start()
    return p


def finished_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


# --- install_kind ------------------------------------------------------------------------------- #

def test_install_kind_detection(tmp_path):
    win = tmp_path / "Programs" / "ClipboardManager"
    win.mkdir(parents=True)
    exe = win / "ClipboardManager.exe"
    exe.write_bytes(b"")
    assert u.install_kind(exe, platform="win32") is None  # taşınabilir
    (win / "unins000.exe").write_bytes(b"")
    assert u.install_kind(exe, platform="win32") == "windows-installer"
    assert u.install_kind(exe, onefile=True, platform="win32") == "windows-exe"

    bundle = make_bundle(tmp_path / "Applications" / "ClipboardManager.app")
    mac_exe = bundle / "Contents" / "MacOS" / "ClipboardManager"
    assert u.install_kind(mac_exe, platform="darwin") == "macos-app"
    assert u.install_kind(tmp_path / "x" / "ClipboardManager", platform="darwin") is None
    assert u.install_kind(exe, platform="linux") is None


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="root her yere yazabilir")
def test_install_kind_none_when_not_writable(tmp_path):
    apps = tmp_path / "Applications"
    bundle = make_bundle(apps / "ClipboardManager.app")
    apps.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        assert u.install_kind(bundle / "Contents" / "MacOS" / "ClipboardManager", platform="darwin") is None
    finally:
        apps.chmod(stat.S_IRWXU)


# --- Inno --------------------------------------------------------------------------------------- #

def test_inno_command_exact():
    base = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", "/TASKS="]
    assert u.inno_command(Path("s.exe"), True) == ["s.exe", *base, "/RELAUNCH"]
    assert u.inno_command(Path("s.exe"), False) == ["s.exe", *base]


def test_apply_inno_starts_detached_installer(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(u.subprocess, "Popen", lambda cmd, **kw: calls.append((cmd, kw)))
    monkeypatch.setattr(u.sys, "platform", "win32")
    u.apply_inno(tmp_path / "setup.exe", relaunch=False)
    (cmd, kw), = calls
    assert cmd == u.inno_command(tmp_path / "setup.exe", False)
    assert kw["creationflags"] == u.DETACHED_PROCESS | u.CREATE_NEW_PROCESS_GROUP
    assert kw["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"


# --- Tek dosya exe ------------------------------------------------------------------------------ #

def _onefile(folder: Path):
    folder.mkdir(parents=True)
    current = folder / "MouseJiggler.exe"
    new = folder / "MouseJiggler.exe.new"
    current.write_bytes(b"v1")
    new.write_bytes(b"v2")
    return current, new


def test_swap_onefile_and_rollback(tmp_path, monkeypatch):
    current, new = _onefile(tmp_path / "a")
    u.swap_onefile(new, current)
    assert current.read_bytes() == b"v2" and (current.parent / "MouseJiggler.exe.old").read_bytes() == b"v1"
    assert not new.exists()

    current, new = _onefile(tmp_path / "b")
    real_replace = os.replace

    def flaky_replace(src, dst):
        if Path(src) == new:
            raise PermissionError("kilitli")
        return real_replace(src, dst)

    monkeypatch.setattr(u.os, "replace", flaky_replace)
    with pytest.raises(u.UpdateError):
        u.swap_onefile(new, current)
    assert current.read_bytes() == b"v1"  # geri alındı


def test_onefile_swap_unicode_path(tmp_path):
    current, new = _onefile(tmp_path / "Gökçe Şahin" / "Mouse Jiggler")
    u.swap_onefile(new, current)
    assert current.read_bytes() == b"v2"


def test_finish_onefile_update_waits_and_removes_old(tmp_path):
    current, new = _onefile(tmp_path / "c")
    u.swap_onefile(new, current)
    slow = short_lived(0.4)
    started = time.monotonic()
    u.finish_onefile_update(current, slow.pid, timeout=10)
    assert 0.3 <= time.monotonic() - started < 5
    assert not (current.parent / "MouseJiggler.exe.old").exists()


def test_apply_onefile_launches_new_exe_with_pid(tmp_path, monkeypatch):
    current, new = _onefile(tmp_path / "d")
    calls = []
    monkeypatch.setattr(u.subprocess, "Popen", lambda cmd, **kw: calls.append((cmd, kw)))
    u.apply_onefile(new, current, 4321)
    assert [c for c, _ in calls] == [[str(current), "--after-update", "4321"]]
    assert calls[0][1]["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    assert current.read_bytes() == b"v2"


def test_child_env_resets_pyinstaller_state(monkeypatch):
    # Paketlenmiş uygulamanın başlattığı yeni sürüm/kurulum, eskinin açtığı _MEI klasörünü devralmamalı.
    env = u.child_env({"PATH": "x", "_PYI_APPLICATION_HOME_DIR": "C:\\t\\_MEI1", "_PYI_PARENT_PROCESS_LEVEL": "1",
                       "_MEIPASS2": "C:\\t\\_MEI1", "USEFULAPPS_UPDATE_SMOKE": "1"})
    assert env == {"PATH": "x", "USEFULAPPS_UPDATE_SMOKE": "1", "PYINSTALLER_RESET_ENVIRONMENT": "1"}


# --- macOS -------------------------------------------------------------------------------------- #

def run_helper(tmp_path, pid, old, new, relaunch, workdir):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    log = tmp_path / "opened.txt"
    fake_open = bin_dir / "open"
    fake_open.write_text(f'#!/bin/sh\necho "$1" >> "{log}"\n')
    fake_open.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    subprocess.run(["/bin/sh", "-c", u.macos_helper_script(), "sh", str(pid), str(old), str(new),
                    "1" if relaunch else "0", str(workdir)], env=env, check=True, timeout=30)
    return log.read_text().splitlines() if log.exists() else []


@posix_only
def test_macos_helper_swaps_and_cleans(tmp_path):
    apps = tmp_path / "Applications"
    old = make_bundle(apps / "ClipboardManager.app")
    work = apps / ".ClipboardManager.update-x"
    new = make_bundle(work / "ClipboardManager.app", marker="new")
    opened = run_helper(tmp_path, finished_pid(), old, new, True, work)
    assert (old / "Contents" / "MacOS" / "marker").read_text() == "new"
    assert sorted(p.name for p in apps.iterdir()) == ["ClipboardManager.app"]
    assert opened == [str(old)]


@posix_only
def test_macos_helper_no_relaunch(tmp_path):
    apps = tmp_path / "Applications"
    old = make_bundle(apps / "ImageToPdf.app")
    work = apps / ".ImageToPdf.update-x"
    new = make_bundle(work / "ImageToPdf.app", marker="new")
    assert run_helper(tmp_path, finished_pid(), old, new, False, work) == []
    assert (old / "Contents" / "MacOS" / "marker").read_text() == "new"


@posix_only
def test_macos_helper_handles_spaces_and_unicode(tmp_path):
    apps = tmp_path / "Gökçe Şahin" / "Uygulamalar (kişisel)"
    old = make_bundle(apps / "Clipboard Manager.app")
    work = apps / ".Clipboard Manager.update-ç"
    new = make_bundle(work / "Clipboard Manager.app", marker="new")
    opened = run_helper(tmp_path, finished_pid(), old, new, True, work)
    assert (old / "Contents" / "MacOS" / "marker").read_text() == "new"
    assert opened == [str(old)] and not work.exists()


@posix_only
def test_macos_helper_restores_old_on_failure(tmp_path):
    apps = tmp_path / "Applications"
    old = make_bundle(apps / "ClipboardManager.app")
    work = apps / ".ClipboardManager.update-x"
    work.mkdir()
    opened = run_helper(tmp_path, finished_pid(), old, work / "ClipboardManager.app", True, work)
    assert (old / "Contents" / "MacOS" / "marker").read_text() == "old"
    assert sorted(p.name for p in apps.iterdir()) == ["ClipboardManager.app"]
    assert opened == [str(old)]


@posix_only
def test_macos_helper_waits_for_process(tmp_path):
    apps = tmp_path / "Applications"
    old = make_bundle(apps / "ClipboardManager.app")
    work = apps / ".u"
    new = make_bundle(work / "ClipboardManager.app", marker="new")
    slow = short_lived(0.5)
    started = time.monotonic()
    run_helper(tmp_path, slow.pid, old, new, False, work)
    assert 0.4 <= time.monotonic() - started < 5


def _fake_ditto(bundle_id):
    def run(cmd, **kw):
        assert cmd[:3] == ["ditto", "-x", "-k"]
        make_bundle(Path(cmd[4]) / "ClipboardManager.app", bundle_id=bundle_id, marker="new")
        return subprocess.CompletedProcess(cmd, 0)
    return run


def test_macos_bundle_id_mismatch_rejected(tmp_path, monkeypatch):
    apps = tmp_path / "Applications"
    old = make_bundle(apps / "ClipboardManager.app")
    monkeypatch.setattr(u.subprocess, "run", _fake_ditto("com.evil.app"))
    monkeypatch.setattr(u.subprocess, "Popen", lambda *a, **k: pytest.fail("betik başlatılmamalı"))
    with pytest.raises(u.UpdateError):
        u.apply_macos_app(tmp_path / "x.zip", old, "com.usefuldesktopapps.clipboardmanager", True, 1)
    assert sorted(p.name for p in apps.iterdir()) == ["ClipboardManager.app"]
    assert (old / "Contents" / "MacOS" / "marker").read_text() == "old"


def test_apply_macos_app_starts_helper(tmp_path, monkeypatch):
    apps = tmp_path / "Applications"
    old = make_bundle(apps / "ClipboardManager.app")
    calls = []
    monkeypatch.setattr(u.subprocess, "run", _fake_ditto("com.usefuldesktopapps.clipboardmanager"))
    monkeypatch.setattr(u.subprocess, "Popen", lambda cmd, **kw: calls.append((cmd, kw)))
    u.apply_macos_app(tmp_path / "x.zip", old, "com.usefuldesktopapps.clipboardmanager", False, 77)
    (cmd, kw), = calls
    assert cmd[:3] == ["/bin/sh", "-c", u.macos_helper_script()]
    pid, old_arg, new_arg, flag, work = cmd[4:]
    assert (pid, old_arg, flag) == ("77", str(old), "0")
    assert Path(new_arg).parent == Path(work) and Path(work).parent == apps
    assert kw["start_new_session"] is True
    assert kw["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"


def test_writable_probes_with_a_real_file(tmp_path, monkeypatch):
    # Windows'ta os.access klasör ACL'lerine bakmaz (Program Files "yazılabilir" görünür); karar gerçek denemeyle.
    monkeypatch.setattr(u.os, "access", lambda *a, **k: False)
    assert u._writable(tmp_path) is True
    assert list(tmp_path.iterdir()) == []  # deneme dosyası kalmaz
    monkeypatch.setattr(u.os, "access", lambda *a, **k: True)

    def denied(*a, **k):
        raise PermissionError("erişim engellendi")

    monkeypatch.setattr(u.tempfile, "TemporaryFile", denied)
    assert u._writable(tmp_path) is False
    assert u._writable(tmp_path / "yok") is False
