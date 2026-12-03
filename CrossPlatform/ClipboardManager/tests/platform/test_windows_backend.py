"""Gerçek Win32 API'leriyle Windows arka uç testleri (yalnızca Windows'ta çalışır)."""

import ctypes
import sys
import time
import uuid

import pytest

from clipboard_manager.core.hotkey import Hotkey
from clipboard_manager.core.models import TextContent
from clipboard_manager.platform.base import HotkeyConflictError

pytestmark = [pytest.mark.windows, pytest.mark.skipif(sys.platform != "win32", reason="Windows'a özgü")]


@pytest.fixture
def clipboard():
    from clipboard_manager.platform.windows.clipboard import WindowsClipboardBackend

    backend = WindowsClipboardBackend()
    yield backend
    backend.close()


def add_marker(backend, name, dword=None):
    """Panodaki mevcut içeriğe bir işaret biçimi ekler (şifre yöneticilerinin yaptığı gibi)."""
    from clipboard_manager.platform.windows import win32 as w

    assert w.OpenClipboard(backend._hwnd)
    try:
        fmt = w.RegisterClipboardFormatW(name)
        handle = w.GlobalAlloc(w.GMEM_MOVEABLE, 4)
        ptr = w.GlobalLock(handle)
        ctypes.c_uint32.from_address(ptr).value = 0 if dword is None else dword
        w.GlobalUnlock(handle)
        assert w.SetClipboardData(fmt, handle)
    finally:
        w.CloseClipboard()


def test_write_then_read_roundtrip(clipboard):
    before = clipboard.change_count()
    text = "Merhaba ✓ çğışöü İ\nikinci satır"
    after = clipboard.write(TextContent(text))
    assert after != before
    snapshot = clipboard.read()
    assert snapshot.primary() == TextContent(text)
    assert not snapshot.sensitive


def test_exclude_from_monitor_marker_is_sensitive(clipboard):
    clipboard.write(TextContent("parola"))
    add_marker(clipboard, "ExcludeClipboardContentFromMonitorProcessing")
    snapshot = clipboard.read()
    assert snapshot.sensitive
    assert snapshot.primary() is None  # hassas içerik hiç okunmaz


def test_can_include_in_history_zero_is_sensitive(clipboard):
    clipboard.write(TextContent("gizli"))
    add_marker(clipboard, "CanIncludeInClipboardHistory", dword=0)
    assert clipboard.read().sensitive

    clipboard.write(TextContent("normal"))
    add_marker(clipboard, "CanIncludeInClipboardHistory", dword=1)
    assert not clipboard.read().sensitive


def test_source_detection_does_not_crash(clipboard):
    clipboard.write(TextContent("x"))
    snapshot = clipboard.read()
    assert snapshot.source is None or snapshot.source.identifier


def test_hotkey_register_conflict_and_restore():
    from clipboard_manager.platform.windows.hotkey import WindowsHotkeyBackend

    a, b = WindowsHotkeyBackend(), WindowsHotkeyBackend()
    first = Hotkey.parse("ctrl+alt+shift+f19")
    second = Hotkey.parse("ctrl+alt+shift+f20")
    try:
        a.register(first, lambda: None)
        assert a.current == first
        b.register(second, lambda: None)
        with pytest.raises(HotkeyConflictError):
            b.register(first, lambda: None)
        assert b.current == second  # başarısız denemeden sonra eski kısayol korunur
        a.unregister()
        b.register(first, lambda: None)
        assert b.current == first
    finally:
        a.close()
        b.close()


def test_hotkey_fires_on_keypress():
    from clipboard_manager.platform.windows import win32 as w
    from clipboard_manager.platform.windows.hotkey import WindowsHotkeyBackend
    from clipboard_manager.platform.windows.input import _key
    from clipboard_manager.platform.windows.keymap import VK_CODES

    fired = []
    backend = WindowsHotkeyBackend()
    try:
        backend.register(Hotkey.parse("ctrl+alt+shift+f18"), lambda: fired.append(True))
        events = [_key(0x11), _key(0x12), _key(0x10), _key(VK_CODES["f18"]),
                  _key(VK_CODES["f18"], True), _key(0x10, True), _key(0x12, True), _key(0x11, True)]
        array = (w.INPUT * len(events))(*events)
        sent = w.SendInput(len(events), array, ctypes.sizeof(w.INPUT))
        if sent != len(events):
            pytest.skip("Bu oturumda klavye girdisi gönderilemiyor (etkileşimsiz masaüstü)")
        deadline = time.time() + 3
        while not fired and time.time() < deadline:
            time.sleep(0.05)
        assert fired
    finally:
        backend.close()


def test_autostart_registry_value():
    from clipboard_manager.platform.windows.autostart import WindowsAutostart

    autostart = WindowsAutostart(f"ClipboardManagerTest-{uuid.uuid4().hex[:8]}", [r"C:\Program Files\App\app.exe"])
    try:
        assert not autostart.is_enabled()
        autostart.set_enabled(True)
        assert autostart.is_enabled()
    finally:
        autostart.set_enabled(False)
    assert not autostart.is_enabled()


def test_focus_capture_and_restore():
    from clipboard_manager.platform.windows.input import WindowsFocusBackend

    focus = WindowsFocusBackend()
    target = focus.capture()
    if target is not None:
        focus.restore(target)
    assert focus.restore(0) is False


def test_paste_into_qt_line_edit(qtbot, clipboard):
    """Uçtan uca: panoya yaz, pencereye odaklan, Ctrl+V gönder, metnin yapıştırıldığını gör."""
    from PySide6.QtWidgets import QLineEdit

    from clipboard_manager.platform.windows.input import WindowsFocusBackend, WindowsPasteBackend

    edit = QLineEdit()
    qtbot.addWidget(edit)
    edit.show()
    qtbot.waitExposed(edit)
    WindowsFocusBackend().activate_self(int(edit.winId()))
    edit.activateWindow()
    edit.setFocus()
    try:
        qtbot.waitUntil(edit.hasFocus, timeout=2000)
    except AssertionError:
        pytest.skip("Pencere odak alamadı (etkileşimsiz masaüstü)")
    clipboard.write(TextContent("yapıştırıldı ✓"))
    WindowsPasteBackend().send_paste()
    qtbot.waitUntil(lambda: edit.text() == "yapıştırıldı ✓", timeout=3000)


def test_factory_creates_windows_services():
    from clipboard_manager.platform import create_platform_services

    services = create_platform_services(["app.exe"])
    try:
        assert services.os_name == "windows"
        assert services.clipboard.change_count() >= 0
        assert services.permissions.can_paste()
    finally:
        services.close()
