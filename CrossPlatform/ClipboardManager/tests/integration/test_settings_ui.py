"""Ayarlar penceresi ve kısayol kaydedici."""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent

from clipboard_manager.core.osinfo import MACOS, WINDOWS
from clipboard_manager.core.settings import Settings
from clipboard_manager.ui.hotkey_edit import hotkey_from_event, modifiers_from_qt
from clipboard_manager.ui.settings_dialog import SettingsDialog

M = Qt.KeyboardModifier


def key_event(key, mods, native=0):
    return QKeyEvent(QEvent.Type.KeyPress, key, mods, 0, native, 0, "")


def test_modifier_mapping_swaps_ctrl_and_cmd_on_macos():
    mods = M.ControlModifier | M.ShiftModifier
    assert modifiers_from_qt(WINDOWS, mods) == {"ctrl", "shift"}
    assert modifiers_from_qt(MACOS, mods) == {"super", "shift"}
    assert modifiers_from_qt(MACOS, M.MetaModifier | M.ControlModifier) == {"ctrl", "super"}


def test_hotkey_from_event_uses_native_key_codes():
    # Windows'ta VK_V = 0x56; Türkçe F klavyede Qt tuşu farklı olsa da fiziksel tuş korunur.
    hk = hotkey_from_event(WINDOWS, key_event(Qt.Key.Key_Odiaeresis, M.ControlModifier | M.AltModifier, native=0x56))
    assert hk.to_string() == "ctrl+alt+v"
    hk = hotkey_from_event(MACOS, key_event(Qt.Key.Key_V, M.MetaModifier | M.ControlModifier, native=0x09))
    assert hk.to_string() == "ctrl+super+v"


def test_hotkey_from_event_falls_back_to_qt_key():
    hk = hotkey_from_event("other", key_event(Qt.Key.Key_F5, M.ShiftModifier))
    assert hk.to_string() == "shift+f5"
    assert hotkey_from_event("other", key_event(Qt.Key.Key_Exclam, M.NoModifier)) is None


def make_dialog(qtbot, on_apply, settings=None, os_name=WINDOWS):
    settings = settings or Settings.defaults(os_name)
    d = SettingsDialog(settings, os_name, on_apply, known_sources=[])
    qtbot.addWidget(d)
    return d


def test_collect_reflects_widgets(qtbot):
    applied = []
    d = make_dialog(qtbot, lambda s: applied.append(s))
    d.max_spin.setValue(20)
    d.retention_combo.setCurrentIndex(d.retention_combo.findData(0))
    d.theme_combo.setCurrentIndex(d.theme_combo.findData("dark"))
    d.login_check.setChecked(True)
    d.app_input.setEditText("Slack.exe")
    d._add_app()
    d._add_app()  # boş giriş yok sayılır
    assert d._apply()
    s = applied[-1]
    assert (s.max_entries, s.retention_days, s.theme, s.launch_at_login) == (20, 0, "dark", True)
    assert s.excluded_apps[-1] == "Slack.exe"


def test_apply_error_is_shown_and_dialog_stays_open(qtbot):
    d = make_dialog(qtbot, lambda s: "Kısayol kullanımda")
    d.show()
    d._save_and_close()
    assert d.isVisible()
    assert d.error_label.text() == "Kısayol kullanımda"


def test_reserved_hotkey_blocks_apply(qtbot):
    calls = []
    d = make_dialog(qtbot, lambda s: calls.append(s))
    d.hotkey_edit.setFocus()
    d.hotkey_edit.keyPressEvent(key_event(Qt.Key.Key_C, M.ControlModifier, native=0x43))
    assert d.hotkey_edit.hotkey().to_string() == "ctrl+c"
    assert not d.hotkey_issue.isHidden()
    assert not d._apply()
    assert calls == []
    d._reset_hotkey()
    assert d._apply()
    assert calls[-1].hotkey == "ctrl+shift+v"


def test_custom_retention_value_is_preserved(qtbot):
    s = Settings.defaults(WINDOWS)
    s.retention_days = 45
    d = make_dialog(qtbot, lambda _: None, s)
    assert d.collect().retention_days == 45


def test_max_entries_spin_is_capped_at_25(qtbot):
    d = make_dialog(qtbot, lambda _: None)
    assert d.max_spin.value() == 25
    d.max_spin.setValue(100)
    assert d.max_spin.value() == 25


def test_clear_buttons_emit_after_confirmation(qtbot, monkeypatch):
    import clipboard_manager.ui.settings_dialog as sd

    asked = []
    monkeypatch.setattr(sd, "confirm_clear_history", lambda parent, include_pinned, count=None: asked.append(include_pinned) or True)
    d = make_dialog(qtbot, lambda _: None)
    with qtbot.waitSignal(d.clearRequested) as blocker:
        d._clear_history(include_pinned=False)
    assert blocker.args == [False]
    with qtbot.waitSignal(d.clearRequested) as blocker:
        d._clear_history(include_pinned=True)
    assert blocker.args == [True] and asked == [False, True]

    monkeypatch.setattr(sd, "confirm_clear_history", lambda *a, **k: False)
    with qtbot.assertNotEmitted(d.clearRequested):
        d._clear_history(include_pinned=False)
