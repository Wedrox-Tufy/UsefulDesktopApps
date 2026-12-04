"""Geçmiş penceresinin klavye ve fare davranışı (Qt, pytest-qt)."""

import pytest
from PySide6.QtCore import QPoint, Qt

from clipboard_manager.core.models import ClipEntry, TextContent
from clipboard_manager.core.osinfo import MACOS, WINDOWS
from clipboard_manager.ui.popup import HistoryPopup

CTRL = Qt.KeyboardModifier.ControlModifier  # macOS'ta ⌘


def make_entries():
    data = [("kırmızı elma", False), ("yeşil elma", True), ("İstanbul", False), ("araba", True)]
    return [
        ClipEntry(TextContent(t), bytes([i]), 0, 100 - i, id=i + 1, pinned=p) for i, (t, p) in enumerate(data)
    ]


@pytest.fixture
def popup(qtbot):
    w = HistoryPopup(WINDOWS)
    qtbot.addWidget(w)
    w.present(make_entries(), QPoint(100, 100))
    return w


def visible_texts(popup):
    return [popup.model.entry_at(i).content.text for i in range(popup.model.rowCount())]


def key(qtbot, popup, k, mods=Qt.KeyboardModifier.NoModifier):
    qtbot.keyClick(popup.search, k, mods)


def test_shows_all_entries_with_first_selected(popup):
    assert popup.isVisible()
    assert visible_texts(popup) == ["kırmızı elma", "yeşil elma", "İstanbul", "araba"]
    assert popup.selected_entry().id == 1


def test_search_filters(qtbot, popup):
    qtbot.keyClicks(popup.search, "istanbul")
    assert visible_texts(popup) == ["İstanbul"]
    popup.search.clear()
    qtbot.keyClicks(popup.search, "zzz")
    assert popup.model.rowCount() == 0
    assert popup.stack.currentWidget() is popup.empty


def test_arrow_navigation_and_enter_pastes(qtbot, popup):
    key(qtbot, popup, Qt.Key.Key_Down)
    key(qtbot, popup, Qt.Key.Key_Down)
    key(qtbot, popup, Qt.Key.Key_Up)
    with qtbot.waitSignal(popup.pasteRequested) as blocker:
        key(qtbot, popup, Qt.Key.Key_Return)
    assert blocker.args == [2]


def test_navigation_is_clamped(qtbot, popup):
    key(qtbot, popup, Qt.Key.Key_Up)
    assert popup.selected_entry().id == 1
    for _ in range(10):
        key(qtbot, popup, Qt.Key.Key_Down)
    assert popup.selected_entry().id == 4


def test_number_shortcut_pastes_nth(qtbot, popup):
    with qtbot.waitSignal(popup.pasteRequested) as blocker:
        key(qtbot, popup, Qt.Key.Key_3, CTRL)
    assert blocker.args == [3]


def test_escape_dismisses_and_restores_focus(qtbot, popup):
    with qtbot.waitSignal(popup.dismissed) as blocker:
        key(qtbot, popup, Qt.Key.Key_Escape)
    assert blocker.args == [True]
    assert not popup.isVisible()


def test_pin_shortcut(qtbot, popup):
    key(qtbot, popup, Qt.Key.Key_Down)
    with qtbot.waitSignal(popup.pinToggled) as blocker:
        key(qtbot, popup, Qt.Key.Key_P, CTRL)
    assert blocker.args == [2]


def test_tab_toggles_pinned_filter(qtbot, popup):
    key(qtbot, popup, Qt.Key.Key_Tab)
    assert popup.filter_button.isChecked()
    assert visible_texts(popup) == ["yeşil elma", "araba"]
    assert popup.search.hasFocus() or not popup.isActiveWindow()
    key(qtbot, popup, Qt.Key.Key_Tab)
    assert len(visible_texts(popup)) == 4


def test_delete_key_deletes_when_cursor_at_end(qtbot, popup):
    with qtbot.waitSignal(popup.deleteRequested) as blocker:
        key(qtbot, popup, Qt.Key.Key_Delete)
    assert blocker.args == [1]
    # Arama metninin ortasında Delete normal metin düzenlemesidir.
    popup.search.setText("elma")
    popup.search.setCursorPosition(1)
    with qtbot.assertNotEmitted(popup.deleteRequested):
        key(qtbot, popup, Qt.Key.Key_Delete)
    assert popup.search.text() == "ema"


def test_macos_cmd_backspace_deletes(qtbot):
    w = HistoryPopup(MACOS)
    qtbot.addWidget(w)
    w.present(make_entries(), QPoint(0, 0))
    with qtbot.waitSignal(w.deleteRequested):
        qtbot.keyClick(w.search, Qt.Key.Key_Backspace, CTRL)


def test_set_entries_keeps_selection(qtbot, popup):
    key(qtbot, popup, Qt.Key.Key_Down)
    key(qtbot, popup, Qt.Key.Key_Down)  # İstanbul
    entries = make_entries()
    new = ClipEntry(TextContent("yeni"), b"\xff", 0, 200, id=99)
    popup.set_entries([new, *entries])
    assert popup.selected_entry().id == 3


def test_click_pastes(qtbot, popup):
    rect = popup.list.visualRect(popup.model.index(1, 0))
    with qtbot.waitSignal(popup.pasteRequested) as blocker:
        qtbot.mouseClick(popup.list.viewport(), Qt.MouseButton.LeftButton, pos=rect.center() - QPoint(100, 0))
    assert blocker.args == [2]


def test_click_on_row_buttons(qtbot, popup):
    rect = popup.list.visualRect(popup.model.index(0, 0))
    pin_rect, delete_rect = popup.delegate.button_rects(rect)
    with qtbot.waitSignal(popup.pinToggled) as blocker:
        qtbot.mouseClick(popup.list.viewport(), Qt.MouseButton.LeftButton, pos=pin_rect.center().toPoint())
    assert blocker.args == [1]
    with qtbot.waitSignal(popup.deleteRequested) as blocker:
        qtbot.mouseClick(popup.list.viewport(), Qt.MouseButton.LeftButton, pos=delete_rect.center().toPoint())
    assert blocker.args == [1]


def test_present_resets_state(qtbot, popup):
    qtbot.keyClicks(popup.search, "elma")
    key(qtbot, popup, Qt.Key.Key_Tab)
    popup.dismiss()
    popup.present(make_entries(), QPoint(0, 0))
    assert popup.search.text() == "" and not popup.filter_button.isChecked()
    assert popup.model.rowCount() == 4


def test_clear_unpinned_requires_second_press(qtbot, popup):
    popup.clear_button.click()
    assert popup.clear_button.text() == "Onayla (2)"
    assert "2 kayıt" in popup.status.text()
    with qtbot.waitSignal(popup.clearUnpinnedRequested):
        popup.clear_button.click()
    assert popup.clear_button.text() == "Temizle"
    assert popup.status.isHidden()


def test_clear_unpinned_shortcut_and_cancel(qtbot, popup):
    shift_ctrl = CTRL | Qt.KeyboardModifier.ShiftModifier
    with qtbot.assertNotEmitted(popup.clearUnpinnedRequested):
        key(qtbot, popup, Qt.Key.Key_Delete, shift_ctrl)  # ilk basış: onay ister
        key(qtbot, popup, Qt.Key.Key_Down)  # başka tuş: onay iptal
    assert popup.clear_button.text() == "Temizle"
    with qtbot.assertNotEmitted(popup.deleteRequested):
        with qtbot.waitSignal(popup.clearUnpinnedRequested):
            key(qtbot, popup, Qt.Key.Key_Delete, shift_ctrl)
            key(qtbot, popup, Qt.Key.Key_Delete, shift_ctrl)


def test_clear_unpinned_confirmation_expires(qtbot, popup, monkeypatch):
    import clipboard_manager.ui.popup as popup_module

    popup.request_clear_unpinned()
    popup._disarm_timer.start(10)
    qtbot.waitUntil(lambda: popup.clear_button.text() == "Temizle", timeout=1000)
    with qtbot.assertNotEmitted(popup.clearUnpinnedRequested):
        popup.request_clear_unpinned()  # süre doldu: yeniden onay ister
    assert popup_module.CLEAR_CONFIRM_MS >= 1000


def test_clear_unpinned_with_only_pinned_entries(qtbot):
    w = HistoryPopup(WINDOWS)
    qtbot.addWidget(w)
    w.present([e for e in make_entries() if e.pinned], QPoint(0, 0))
    with qtbot.assertNotEmitted(w.clearUnpinnedRequested):
        w.request_clear_unpinned()
        w.request_clear_unpinned()
    assert "sabitlenmemiş kayıt yok" in w.status.text()


def test_macos_clear_shortcut(qtbot):
    w = HistoryPopup(MACOS)
    qtbot.addWidget(w)
    w.present(make_entries(), QPoint(0, 0))
    mods = CTRL | Qt.KeyboardModifier.ShiftModifier
    with qtbot.assertNotEmitted(w.deleteRequested):
        with qtbot.waitSignal(w.clearUnpinnedRequested):
            qtbot.keyClick(w.search, Qt.Key.Key_Backspace, mods)
            qtbot.keyClick(w.search, Qt.Key.Key_Backspace, mods)
