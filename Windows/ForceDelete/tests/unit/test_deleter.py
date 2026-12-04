"""Platformdan bağımsız silme mantığı testleri (Linux'ta da çalışır)."""

import errno
import os
import sys

import pytest

from force_delete.core import deleter, lockers, ownership, paths
from force_delete.core.models import Locker, LockerKind, Status


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "silinecek"
    (root / "alt" / "derin").mkdir(parents=True)
    (root / "a.txt").write_text("a", encoding="utf-8")
    (root / "alt" / "b.bin").write_bytes(b"\0" * 10)
    (root / "alt" / "derin" / "c.txt").write_text("c", encoding="utf-8")
    return root


def test_permanent_delete_file(tmp_path):
    target = tmp_path / "rapor.docx"
    target.write_text("x", encoding="utf-8")
    result = deleter.delete(str(target), permanent=True)
    assert result.status == Status.DELETED
    assert not target.exists()


def test_permanent_delete_tree(tree):
    result = deleter.delete(str(tree), permanent=True)
    assert result.status == Status.DELETED, result.message
    assert not tree.exists()


def test_missing_item(tmp_path):
    result = deleter.delete(str(tmp_path / "yok.txt"), permanent=True)
    assert result.status == Status.NOT_FOUND
    assert result.status.ok


def test_very_deep_tree_without_recursion_error(tmp_path):
    folder = tmp_path / "d"
    current = folder
    depth = 1200 if sys.platform != "win32" else 300  # Windows'ta yol 32767 karakteri aşmasın
    os.mkdir(paths.native(str(folder)))
    for _ in range(depth):  # os.makedirs özyinelemeli; bu derinlikte kendisi patlar
        current = current / "x"
        os.mkdir(paths.native(str(current)))
    with open(paths.native(str(current / "f.txt")), "w") as fh:
        fh.write("x")
    result = deleter.delete(str(folder), permanent=True)
    assert result.status == Status.DELETED, result.message
    assert not folder.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows'ta sembolik bağlantı oluşturmak izin gerektirir")
def test_links_are_not_followed(tmp_path, tree):
    outside = tmp_path / "dokunma"
    outside.mkdir()
    (outside / "onemli.txt").write_text("kalmalı", encoding="utf-8")
    os.symlink(outside, tree / "baglanti")
    os.symlink(outside / "onemli.txt", tree / "dosya-baglanti")
    result = deleter.delete(str(tree), permanent=True)
    assert result.status == Status.DELETED
    assert (outside / "onemli.txt").read_text(encoding="utf-8") == "kalmalı"


def test_protected_item_is_never_deleted(tmp_path, monkeypatch):
    target = tmp_path / "sistem.dat"
    target.write_text("x", encoding="utf-8")
    monkeypatch.setattr(paths, "protection_reason", lambda *a, **k: "Windows sistem klasörü")
    for result in (deleter.delete(str(target), True), deleter.delete(str(target), False),
                   deleter.schedule_on_reboot(str(target))):
        assert result.status == Status.PROTECTED
    assert target.exists()
    assert deleter.inspect(str(target)).protected == "Windows sistem klasörü"


def _fail_on(monkeypatch, name, exc):
    real_unlink = os.unlink

    def fake_unlink(path, *args, **kwargs):
        if os.path.basename(path) == name:
            raise exc
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", fake_unlink)


def test_access_denied_needs_admin_and_keeps_going(tree, monkeypatch):
    _fail_on(monkeypatch, "b.bin", PermissionError(errno.EACCES, "Erişim engellendi"))
    monkeypatch.setattr(deleter.elevation, "is_admin", lambda: False)
    monkeypatch.setattr(lockers, "find_lockers", lambda files: [])
    result = deleter.delete(str(tree), permanent=True)
    assert result.status == Status.NEEDS_ADMIN
    assert result.remaining == 1  # klasörlerin boşalmaması ayrıca sayılmaz
    assert not (tree / "a.txt").exists()
    assert not (tree / "alt" / "derin").exists()
    assert (tree / "alt" / "b.bin").exists()


def test_access_denied_as_admin_takes_ownership_and_retries(tree, monkeypatch):
    calls = []
    real_unlink = os.unlink

    def flaky_unlink(path, *args, **kwargs):
        if os.path.basename(path) == "b.bin" and not calls:
            raise PermissionError(errno.EACCES, "Erişim engellendi")
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", flaky_unlink)
    monkeypatch.setattr(deleter.elevation, "is_admin", lambda: True)
    monkeypatch.setattr(lockers, "find_lockers", lambda files: [])
    monkeypatch.setattr(ownership, "take_ownership", lambda path, recursive: calls.append((path, recursive)) or True)
    result = deleter.delete(str(tree), permanent=True)
    assert result.status == Status.DELETED, result.message
    assert calls and calls[0][1] is True
    assert not tree.exists()


def test_locked_file_reports_lockers(tree, monkeypatch):
    word = Locker(pid=4242, start_time=1, name="Microsoft Word", kind=LockerKind.APP, exe=r"C:\WINWORD.EXE")
    _fail_on(monkeypatch, "c.txt", OSError(errno.EBUSY, "Kullanımda"))
    seen = []
    monkeypatch.setattr(lockers, "find_lockers", lambda files: seen.extend(files) or [word])
    result = deleter.delete(str(tree), permanent=True)
    assert result.status == Status.LOCKED
    assert result.lockers == [word]
    assert "Microsoft Word" in result.message
    assert any(f.endswith("c.txt") for f in seen)


def test_locked_without_known_locker_suggests_reboot(tmp_path, monkeypatch):
    target = tmp_path / "kilitli.db"
    target.write_text("x", encoding="utf-8")
    _fail_on(monkeypatch, "kilitli.db", OSError(errno.EBUSY, "Kullanımda"))
    monkeypatch.setattr(lockers, "find_lockers", lambda files: [])
    result = deleter.delete(str(target), permanent=True)
    assert result.status == Status.LOCKED
    assert "Yeniden başlatınca" in result.message


def test_inspect_reports_folder_and_lockers(tree, monkeypatch):
    excel = Locker(pid=7, start_time=2, name="Excel", kind=LockerKind.APP)
    monkeypatch.setattr(lockers, "find_lockers", lambda files: [excel] if len(list(files)) == 3 else [])
    info = deleter.inspect(str(tree))
    assert info.exists and info.is_dir and info.files_scanned == 3
    assert info.lockers == [excel]


def test_inspect_missing(tmp_path):
    assert deleter.inspect(str(tmp_path / "yok")).exists is False


@pytest.mark.skipif(sys.platform == "win32", reason="Windows dışı davranış")
def test_recycle_and_reboot_are_windows_only(tmp_path):
    target = tmp_path / "x.txt"
    target.write_text("x", encoding="utf-8")
    assert deleter.delete(str(target), permanent=False).status == Status.NEEDS_PERMANENT
    assert deleter.schedule_on_reboot(str(target)).status in (Status.FAILED, Status.NEEDS_ADMIN)
    assert target.exists()


def test_error_kind():
    assert deleter.error_kind(PermissionError(errno.EACCES, "x")) == "denied"
    assert deleter.error_kind(OSError(errno.EBUSY, "x")) == "locked"
    assert deleter.error_kind(FileNotFoundError(errno.ENOENT, "x")) == "missing"
    assert deleter.error_kind(OSError(errno.EIO, "x")) == "other"
