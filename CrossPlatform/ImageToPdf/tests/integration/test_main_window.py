import pytest
from PIL import Image
from PySide6.QtCore import QMimeData, QPoint, QPointF, QSettings, Qt, QUrl
from PySide6.QtGui import QColor, QDropEvent

from image_to_pdf.ui.icons import ICON_NAMES, app_icon, tool_icon
from image_to_pdf.ui.image_list import INTERNAL_MIME
from image_to_pdf.ui.main_window import MainWindow

from ..helpers import BLUE, GREEN, RED, YELLOW, close, page_sizes, render_pages

COLORS = {"a1": RED, "a2": GREEN, "a10": BLUE, "b": YELLOW}


@pytest.fixture
def files(tmp_path):
    folder = tmp_path / "Belgeler"
    folder.mkdir()
    paths = {}
    for name, color in COLORS.items():
        path = folder / f"{name}.png"
        Image.new("RGB", (120, 80), color).save(path)
        paths[name] = path
    return paths


@pytest.fixture
def window(qtbot, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    win = MainWindow(settings)
    win.interactive = False
    qtbot.addWidget(win)
    win.resize(900, 600)
    win.show()
    qtbot.waitExposed(win)
    yield win
    win.thumbnails.wait(5000)


def names(window) -> list[str]:
    return [entry.path.stem for entry in window.list.entries()]


def test_batch_is_added_in_natural_name_order(window, files):
    window.add_paths([files["b"], files["a10"], files["a2"], files["a1"]])
    assert names(window) == ["a1", "a2", "a10", "b"]
    assert window.list.selected_rows() == [0, 1, 2, 3]
    assert window.count_label.text() == "4 sayfa · 4 seçili"


def test_later_batches_are_appended_or_inserted(window, files):
    window.add_paths([files["b"]])
    window.add_paths([files["a1"]])
    window.add_paths([files["a10"]], row=1)
    assert names(window) == ["b", "a10", "a1"]


def test_folder_is_expanded(window, files):
    window.add_paths([files["a1"].parent])
    assert names(window) == ["a1", "a2", "a10", "b"]


def test_unreadable_files_are_skipped(window, files, tmp_path):
    bad = tmp_path / "bozuk.png"
    bad.write_bytes(b"not an image")
    window.add_paths([bad, files["a1"]])
    assert names(window) == ["a1"]
    assert "eklenemedi" in window.statusBar().currentMessage()


def test_thumbnails_load_in_background(window, files, qtbot):
    window.add_paths(list(files.values()))
    qtbot.waitUntil(lambda: all(e.thumbnail is not None for e in window.list.entries()), timeout=5000)
    assert window.list.entry(0).shown_pixmap().width() > 0


def test_move_selected_up_down_first_last(window, files):
    window.add_paths(list(files.values()))  # a1 a2 a10 b
    window.list.select_rows([2])
    window.act_move_up.trigger()
    assert names(window) == ["a1", "a10", "a2", "b"]
    window.act_move_down.trigger()
    window.act_move_down.trigger()
    assert names(window) == ["a1", "a2", "b", "a10"]
    window.act_move_down.trigger()  # zaten sonda
    assert names(window) == ["a1", "a2", "b", "a10"]
    window.act_move_first.trigger()
    assert names(window) == ["a10", "a1", "a2", "b"]
    window.list.select_rows([0, 2])
    window.act_move_last.trigger()
    assert names(window) == ["a1", "b", "a10", "a2"]
    assert window.list.selected_rows() == [2, 3]


def test_move_rows_keeps_relative_order(window, files):
    window.add_paths(list(files.values()))  # a1 a2 a10 b
    window.list.move_rows([0, 2], 4)
    assert names(window) == ["a2", "b", "a1", "a10"]
    window.list.move_rows([3], 0)
    assert names(window) == ["a10", "a2", "b", "a1"]


def _drop_event(window, pos: QPoint, mime: QMimeData, source):
    class FakeDrop(QDropEvent):
        def source(self):
            return source

    return FakeDrop(QPointF(pos), Qt.DropAction.MoveAction | Qt.DropAction.CopyAction, mime,
                    Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)


def test_drop_position_maps_to_insert_row(window, files):
    window.add_paths(list(files.values()))
    lst = window.list
    first = lst.visualItemRect(lst.item(0))
    second = lst.visualItemRect(lst.item(1))
    assert lst.drop_row_at(QPoint(first.left() + 5, first.center().y())) == 0
    assert lst.drop_row_at(QPoint(first.right() - 5, first.center().y())) == 1
    assert lst.drop_row_at(QPoint(second.right() - 5, second.center().y())) == 2
    assert lst.drop_row_at(QPoint(lst.viewport().width() - 2, lst.viewport().height() - 2)) == 4


def test_dragging_inside_list_reorders(window, files):
    window.add_paths(list(files.values()))  # a1 a2 a10 b
    lst = window.list
    lst.select_rows([0])
    target = lst.visualItemRect(lst.item(2))
    mime = QMimeData()
    mime.setData(INTERNAL_MIME, b"0")
    event = _drop_event(window, QPoint(target.right() - 4, target.center().y()), mime, lst)
    lst.dropEvent(event)
    assert names(window) == ["a2", "a10", "a1", "b"]
    assert event.dropAction() == Qt.DropAction.IgnoreAction  # Qt kaynağı silmemeli
    assert lst.count() == 4


def test_dropping_files_from_outside_inserts_at_position(window, files, tmp_path):
    window.add_paths([files["a1"], files["b"]])
    lst = window.list
    target = lst.visualItemRect(lst.item(1))
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(files["a10"])), QUrl.fromLocalFile(str(files["a2"]))])
    lst.dropEvent(_drop_event(window, QPoint(target.left() + 4, target.center().y()), mime, None))
    assert names(window) == ["a1", "a2", "a10", "b"]


def test_remove_and_clear(window, files):
    window.add_paths(list(files.values()))
    window.list.select_rows([1, 2])
    window.act_remove.trigger()
    assert names(window) == ["a1", "b"]
    assert window.list.selected_rows() == [1]
    window.clear_all()
    assert window.list.count() == 0
    assert not window.act_create.isEnabled()
    assert not window.act_remove.isEnabled()


def test_rotation_updates_entry_and_preview(window, files):
    window.add_paths([files["a1"]])
    window.act_rotate_right.trigger()
    entry = window.list.entry(0)
    assert entry.rotation == 90
    assert entry.shown_size() == (80, 120)
    assert window.preview._image_size == (80, 120)
    window.act_rotate_left.trigger()
    window.act_rotate_left.trigger()
    assert entry.rotation == 270


def test_sorting(window, files):
    import os

    window.add_paths([files["b"]])
    window.add_paths([files["a10"], files["a2"], files["a1"]])  # b a1 a2 a10
    window.sort_pages("name_desc")
    assert names(window) == ["b", "a10", "a2", "a1"]
    window.sort_pages("name")
    assert names(window) == ["a1", "a2", "a10", "b"]
    window.sort_pages("reverse")
    assert names(window) == ["b", "a10", "a2", "a1"]
    for i, key in enumerate(("a10", "b", "a1", "a2")):
        os.utime(files[key], (1_700_000_000 + i, 1_700_000_000 + i))
    window.sort_pages("date")
    assert names(window) == ["a10", "b", "a1", "a2"]


def test_page_size_image_disables_orientation(window):
    window._select(window.page_size_combo, "image")
    assert not window.orientation_combo.isEnabled()
    assert window.options().page_size == "image"
    window._select(window.page_size_combo, "A5")
    assert window.orientation_combo.isEnabled()
    assert window.preview.caption.startswith("A5")


def test_create_pdf_end_to_end(window, files, qtbot, tmp_path):
    window.add_paths(list(files.values()))  # a1 a2 a10 b
    window.list.select_rows([0])
    window.act_move_last.trigger()  # a2 a10 b a1
    window.list.select_rows([1])
    window.act_rotate_right.trigger()
    window._select(window.page_size_combo, "A4")
    window._select(window.margin_combo, 10.0)
    output = tmp_path / "çıktı.pdf"
    with qtbot.waitSignal(window.pdf_created, timeout=20000) as blocker:
        window.create_pdf(output)
        assert not window.create_button.isEnabled()  # çalışırken ikinci kez başlatılamaz
    assert blocker.args == [str(output)]
    qtbot.waitUntil(lambda: window.worker is None)
    assert window.create_button.isEnabled()

    pages = render_pages(output, scale=0.3)
    centers = [p.getpixel((p.width // 2, p.height // 2)) for p in pages]
    assert [close(c, e) for c, e in zip(centers, (GREEN, BLUE, YELLOW, RED))] == [True] * 4
    sizes = page_sizes(output)
    assert sizes[0][0] > sizes[0][1]       # yatay görsel → yatay sayfa
    assert sizes[1][0] < sizes[1][1]       # 90° döndürülmüş → dikey sayfa


def test_failed_conversion_reports_file(window, files, qtbot, tmp_path):
    window.add_paths([files["a1"], files["a2"]])
    files["a2"].write_bytes(b"artik gorsel degil")
    with qtbot.waitSignal(window.conversion_failed, timeout=20000) as blocker:
        window.create_pdf(tmp_path / "o.pdf")
    assert "a2.png" in blocker.args[0]
    assert not (tmp_path / "o.pdf").exists()


def test_settings_are_remembered(qtbot, tmp_path):
    path = str(tmp_path / "s.ini")
    first = MainWindow(QSettings(path, QSettings.Format.IniFormat))
    qtbot.addWidget(first)
    first._select(first.page_size_combo, "Letter")
    first._select(first.orientation_combo, "landscape")
    first._select(first.margin_combo, 20.0)
    first._select(first.quality_combo, "small")
    first.open_after_check.setChecked(False)
    first.close()

    second = MainWindow(QSettings(path, QSettings.Format.IniFormat))
    qtbot.addWidget(second)
    options = second.options()
    assert (options.page_size, options.orientation, options.margin_mm, options.quality) == (
        "Letter", "landscape", 20.0, "small")
    assert not second.open_after_check.isChecked()


def test_suggested_output_name(window, files):
    window.add_paths([files["a1"]])
    assert window.suggested_output() == files["a1"].with_suffix(".pdf")
    window.add_paths([files["b"]])
    assert window.suggested_output().name == "Belgeler.pdf"


def test_icons_render():
    assert not app_icon().isNull()
    for name in ICON_NAMES:
        assert not tool_icon(name, QColor("black")).pixmap(22, 22).isNull()


def test_preview_paints_without_errors(window, files, qtbot):
    window.add_paths([files["a1"]])
    qtbot.waitUntil(lambda: window.list.entry(0).thumbnail is not None, timeout=5000)
    window._update_preview()
    image = window.preview.grab().toImage()
    # Önizlemenin ortası kırmızı görsel olmalı (A4 sayfaya sığdırılmış)
    center = image.pixelColor(image.width() // 2, image.height() // 2)
    assert close((center.red(), center.green(), center.blue()), RED)


def test_list_accepts_drags_and_drops(window):
    assert window.list.dragEnabled()
    assert window.list.viewport().acceptDrops()
