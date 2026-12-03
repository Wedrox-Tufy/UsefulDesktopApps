import plistlib
from datetime import datetime

from clipboard_manager.core.models import ClipEntry, SourceApp, TextContent
from clipboard_manager.platform.autostart_files import LaunchAgentAutostart, XdgAutostart
from clipboard_manager.ui.formatting import entry_meta, human_size, relative_time

NOW = datetime(2026, 6, 15, 12, 0).timestamp()


def test_relative_time():
    assert relative_time(NOW - 10, NOW) == "az önce"
    assert relative_time(NOW - 5 * 60, NOW) == "5 dk önce"
    assert relative_time(NOW - 3 * 3600, NOW) == "3 sa önce"
    assert relative_time(NOW - 30 * 3600, NOW) == "dün"
    assert relative_time(NOW - 3 * 86400, NOW) == "3 gün önce"
    assert relative_time(datetime(2026, 2, 1).timestamp(), NOW) == "1 Şub"
    assert relative_time(datetime(2024, 8, 9).timestamp(), NOW) == "9 Ağu 2024"
    assert relative_time(NOW + 100, NOW) == "az önce"


def test_entry_meta():
    e = ClipEntry(TextContent("a\nb"), b"", NOW, NOW - 120, source=SourceApp("chrome.exe", "Chrome"))
    assert entry_meta(e, NOW) == "Chrome · 2 dk önce · 2 satır"
    long = ClipEntry(TextContent("x" * 250), b"", NOW, NOW)
    assert entry_meta(long, NOW) == "az önce · 250 karakter"


def test_human_size():
    assert human_size(10) == "10 B"
    assert human_size(2048) == "2.0 KB"
    assert human_size(3 * 1024 * 1024) == "3.0 MB"


def test_launch_agent(tmp_path):
    agent = LaunchAgentAutostart("com.example.app", ["/Applications/App.app/Contents/MacOS/App"], home=tmp_path)
    assert not agent.is_enabled()
    agent.set_enabled(True)
    assert agent.is_enabled()
    data = plistlib.loads(agent.path.read_bytes())
    assert data["Label"] == "com.example.app" and data["RunAtLoad"] is True
    # Uygulama başka bir yere taşınırsa kayıt eski sayılır (yeniden yazılması gerekir).
    moved = LaunchAgentAutostart("com.example.app", ["/elsewhere/App"], home=tmp_path)
    assert not moved.is_enabled()
    agent.set_enabled(False)
    assert not agent.path.exists()
    agent.set_enabled(False)  # tekrar kapatmak hata vermez


def test_xdg_autostart(tmp_path):
    xdg = XdgAutostart("ClipboardManager", ["/usr/bin/python3", "-c", "print('hi there')"], config_home=tmp_path)
    xdg.set_enabled(True)
    assert xdg.is_enabled()
    assert "Exec=/usr/bin/python3 -c 'print('\"'\"'hi there'\"'\"')'" in xdg.path.read_text()
    xdg.set_enabled(False)
    assert not xdg.is_enabled()
