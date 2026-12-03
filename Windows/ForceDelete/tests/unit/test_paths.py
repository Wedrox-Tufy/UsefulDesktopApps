import pytest

from force_delete.core import paths

WIN_ENV = {
    "SystemRoot": r"C:\Windows",
    "SystemDrive": "C:",
    "ProgramFiles": r"C:\Program Files",
    "ProgramFiles(x86)": r"C:\Program Files (x86)",
    "ProgramData": r"C:\ProgramData",
    "USERPROFILE": r"C:\Users\Ayse",
    "APPDATA": r"C:\Users\Ayse\AppData\Roaming",
    "LOCALAPPDATA": r"C:\Users\Ayse\AppData\Local",
    "PUBLIC": r"C:\Users\Public",
}


@pytest.mark.parametrize("given, expected", [
    (r"C:\foo\bar", r"\\?\C:\foo\bar"),
    (r"C:\foo\bar.", r"\\?\C:\foo\bar."),          # sondaki nokta korunur
    (r"C:\foo\bar ", r"\\?\C:\foo\bar "),          # sondaki boşluk korunur
    ("C:/a//b/./c/../d", r"\\?\C:\a\b\d"),
    (r"C:\foo\\", r"\\?\C:\foo"),
    (r"\\server\share\dir\f.txt", r"\\?\UNC\server\share\dir\f.txt"),
    (r"\\?\C:\already", r"\\?\C:\already"),
])
def test_to_extended(given, expected):
    assert paths.to_extended(given) == expected


@pytest.mark.parametrize("path", [r"C:\foo\bar", r"\\server\share\x"])
def test_from_extended_roundtrip(path):
    assert paths.from_extended(paths.to_extended(path)) == path


@pytest.mark.parametrize("path, problem", [
    (r"C:\normal\file.txt", False),
    (r"C:\dir\console.txt", False),
    (r"C:\dir\name.", True),
    (r"C:\dir\name \file.txt", True),
    (r"C:\dir\CON", True),
    (r"C:\dir\nul.txt", True),
    (r"C:\dir\com1.log", True),
    (r"C:\dir\LPT9", True),
    ("C:\\" + "a" * 300, True),
    (r"\\?\C:\dir\aux", True),
])
def test_needs_extended_path(path, problem):
    assert (paths.needs_extended_path(path) is not None) == problem


@pytest.mark.parametrize("path, protected", [
    ("C:\\", True),
    (r"D:\pagefile.sys", True),
    (r"C:\System Volume Information\x", True),
    (r"D:\data\pagefile.sys", False),
    (r"C:\Windows", True),
    (r"c:\windows\system32\drivers\etc\hosts", True),
    (r"\\?\C:\Windows\Temp\x.tmp", True),
    (r"C:\WindowsApps-old", False),
    (r"C:\Program Files", True),
    ("C:\\Program Files\\", True),
    (r"C:\Program Files\Eski Uygulama", False),
    (r"C:\ProgramData", True),
    (r"C:\ProgramData\Cache", False),
    (r"C:\Users", True),
    (r"C:\Users\Ayse", True),
    (r"C:\Users\Mehmet", True),
    (r"C:\Users\Ayse\Desktop", True),
    (r"C:\Users\Ayse\Desktop\rapor.docx", False),
    (r"C:\Users\Ayse\AppData\Local", True),
    (r"C:\Users\Ayse\AppData\Local\Temp", False),
    (r"E:\Yedek", False),
])
def test_protection_reason(path, protected):
    assert (paths.protection_reason(path, WIN_ENV, windows=True) is not None) == protected


def test_extra_protected_includes_children():
    extra = (r"C:\Users\Ayse\AppData\Local\Programs\ForceDelete",)
    assert paths.protection_reason(extra[0] + r"\_internal\x.dll", WIN_ENV, True, extra) is not None
    assert paths.protection_reason(r"C:\Users\Ayse\AppData\Local\Programs\Other", WIN_ENV, True, extra) is None


def test_posix_rules():
    env = {"HOME": "/home/ayse"}
    assert paths.protection_reason("/", env, windows=False)
    assert paths.protection_reason("/home/ayse/", env, windows=False)
    assert paths.protection_reason("/home/ayse/x", env, windows=False) is None
