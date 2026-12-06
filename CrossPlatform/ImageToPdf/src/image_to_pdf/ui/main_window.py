"""Ana pencere: görsel ekleme, sıralama, döndürme, sayfa ayarları ve PDF oluşturma."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QSettings, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QImage, QKeySequence, QPalette
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QSplitter,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import APP_DISPLAY_NAME, __version__
from ..core.files import natural_key, probe_all
from ..core.images import HEIF_SUPPORTED, SUPPORTED_EXTENSIONS
from ..core.layout import (
    ORIENTATION_AUTO,
    ORIENTATION_LANDSCAPE,
    ORIENTATION_PORTRAIT,
    PAGE_IMAGE,
    QUALITY_HIGH,
    QUALITY_ORIGINAL,
    QUALITY_SMALL,
    PdfOptions,
)
from .icons import app_icon, tool_icon
from .image_list import ImageListWidget, PageEntry
from .page_preview import PagePreview
from .thumbnails import ThumbnailLoader
from .worker import ConvertWorker

PAGE_SIZE_CHOICES = [
    ("A4", "A4 (210 × 297 mm)"),
    ("A3", "A3 (297 × 420 mm)"),
    ("A5", "A5 (148 × 210 mm)"),
    ("Letter", "Letter (8,5 × 11 inç)"),
    ("Legal", "Legal (8,5 × 14 inç)"),
    (PAGE_IMAGE, "Görselin kendi boyutu"),
]
ORIENTATION_CHOICES = [
    (ORIENTATION_AUTO, "Otomatik (görsele göre)"),
    (ORIENTATION_PORTRAIT, "Dikey"),
    (ORIENTATION_LANDSCAPE, "Yatay"),
]
MARGIN_CHOICES = [(0.0, "Yok"), (5.0, "Dar (5 mm)"), (10.0, "Normal (10 mm)"), (20.0, "Geniş (20 mm)")]
QUALITY_CHOICES = [
    (QUALITY_ORIGINAL, "Orijinal (kayıpsız)"),
    (QUALITY_HIGH, "Yüksek (en çok 3000 px)"),
    (QUALITY_SMALL, "Küçük dosya (en çok 1600 px)"),
]

PRIMARY_STYLE = """
QPushButton#primary {
    background: #2563EB; color: white; border: none; border-radius: 7px;
    padding: 10px 18px; font-weight: 600;
}
QPushButton#primary:hover { background: #1D4ED8; }
QPushButton#primary:pressed { background: #1E40AF; }
QPushButton#primary:disabled { background: rgba(127, 127, 127, 0.35); color: rgba(255, 255, 255, 0.8); }
"""


def image_dialog_filter() -> str:
    patterns = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_EXTENSIONS))
    return f"Görseller ({patterns});;Tüm dosyalar (*)"


def reveal_in_file_manager(path: Path) -> None:
    if sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", str(path)])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


class MainWindow(QMainWindow):
    pdf_created = Signal(str)
    conversion_failed = Signal(str)

    def __init__(self, settings: QSettings | None = None, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings or QSettings()
        self.worker: ConvertWorker | None = None
        self._progress: QProgressDialog | None = None
        self.interactive = True  # testlerde ve duman testinde iletişim kutuları gösterilmez

        self.setWindowTitle(APP_DISPLAY_NAME)
        self.setWindowIcon(app_icon())
        self.setAcceptDrops(True)
        self.setUnifiedTitleAndToolBarOnMac(True)

        self.thumbnails = ThumbnailLoader(self)
        self.thumbnails.loaded.connect(self._on_thumbnail)

        self.list = ImageListWidget()
        self.list.files_dropped.connect(lambda paths, row: self.add_paths(paths, row))
        self.list.order_changed.connect(self._update_state)
        self.list.itemSelectionChanged.connect(self._update_state)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_context_menu)

        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_central()
        self._load_settings()
        self._update_state()

    # ------------------------------------------------------------------ kurulum

    def _action(self, text: str, icon: str | None, slot, shortcuts=(), tip: str | None = None) -> QAction:
        action = QAction(text, self)
        action.setData(icon)
        if shortcuts:
            action.setShortcuts([QKeySequence(s) for s in shortcuts])
            action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        hint = tip or text.replace("…", "")
        if shortcuts:
            hint += f" ({QKeySequence(shortcuts[0]).toString(QKeySequence.SequenceFormat.NativeText)})"
        action.setToolTip(hint)
        action.triggered.connect(slot)
        return action

    def _build_actions(self) -> None:
        self.act_add = self._action("Görsel ekle…", "add", self.choose_files, [QKeySequence.StandardKey.Open],
                                    "Görsel ekle")
        self.act_remove = self._action("Kaldır", "remove", self.remove_selected,
                                       [QKeySequence.StandardKey.Delete, Qt.Key.Key_Backspace],
                                       "Seçili sayfaları kaldır")
        self.act_clear = self._action("Tümünü temizle", "clear", self.clear_all, tip="Listeyi temizle")
        self.act_rotate_left = self._action("Sola döndür", "rotate_left", lambda: self.rotate_selected(-90),
                                            ["Ctrl+L"])
        self.act_rotate_right = self._action("Sağa döndür", "rotate_right", lambda: self.rotate_selected(90),
                                             ["Ctrl+R"])
        self.act_move_up = self._action("Öne al", "move_up", lambda: self.move_selected(-1), ["Ctrl+Up"],
                                        "Seçili sayfaları bir öne al")
        self.act_move_down = self._action("Arkaya al", "move_down", lambda: self.move_selected(1), ["Ctrl+Down"],
                                          "Seçili sayfaları bir arkaya al")
        self.act_move_first = self._action("En başa taşı", None, lambda: self.move_selected_to(0),
                                           ["Ctrl+Shift+Up"])
        self.act_move_last = self._action("En sona taşı", None, lambda: self.move_selected_to(None),
                                          ["Ctrl+Shift+Down"])
        self.act_sort_name = self._action("Ada göre (A → Z)", None, lambda: self.sort_pages("name"))
        self.act_sort_name_desc = self._action("Ada göre (Z → A)", None, lambda: self.sort_pages("name_desc"))
        self.act_sort_date = self._action("Değiştirilme tarihine göre (eskiden yeniye)", None,
                                          lambda: self.sort_pages("date"))
        self.act_reverse = self._action("Sırayı ters çevir", None, lambda: self.sort_pages("reverse"))
        self.act_create = self._action("PDF oluştur…", "pdf", self.choose_output, [QKeySequence.StandardKey.Save],
                                       "PDF oluştur")
        self.act_select_all = self._action("Tümünü seç", None, self.list.selectAll,
                                           [QKeySequence.StandardKey.SelectAll])
        self.act_quit = self._action("Çık", None, self.close, [QKeySequence.StandardKey.Quit])
        self.act_quit.setMenuRole(QAction.MenuRole.QuitRole)
        self.act_about = self._action(f"{APP_DISPLAY_NAME} hakkında", None, self.show_about)
        self.act_about.setMenuRole(QAction.MenuRole.AboutRole)
        self.addActions([self.act_add, self.act_remove, self.act_rotate_left, self.act_rotate_right,
                         self.act_move_up, self.act_move_down, self.act_move_first, self.act_move_last,
                         self.act_create, self.act_select_all])

    def _build_menus(self) -> None:
        bar = self.menuBar()
        file_menu = bar.addMenu("&Dosya")
        file_menu.addAction(self.act_add)
        file_menu.addAction(self.act_create)
        file_menu.addSeparator()
        file_menu.addAction(self.act_quit)

        edit_menu = bar.addMenu("Dü&zen")
        edit_menu.addAction(self.act_select_all)
        edit_menu.addAction(self.act_remove)
        edit_menu.addAction(self.act_clear)
        edit_menu.addSeparator()
        edit_menu.addAction(self.act_rotate_left)
        edit_menu.addAction(self.act_rotate_right)

        order_menu = bar.addMenu("&Sıra")
        for action in (self.act_move_up, self.act_move_down, self.act_move_first, self.act_move_last):
            order_menu.addAction(action)
        order_menu.addSeparator()
        self.sort_menu = order_menu.addMenu("Sırala")
        for action in (self.act_sort_name, self.act_sort_name_desc, self.act_sort_date, self.act_reverse):
            self.sort_menu.addAction(action)

        self.help_menu = bar.addMenu("&Yardım")
        self.help_menu.addAction(self.act_about)

    def _build_toolbar(self) -> None:
        toolbar = QToolBar("Araçlar")
        toolbar.setObjectName("main_toolbar")
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(20, 20))
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toolbar.addAction(self.act_add)
        toolbar.addAction(self.act_remove)
        toolbar.addAction(self.act_clear)
        toolbar.addSeparator()
        toolbar.addAction(self.act_rotate_left)
        toolbar.addAction(self.act_rotate_right)
        toolbar.addSeparator()
        toolbar.addAction(self.act_move_up)
        toolbar.addAction(self.act_move_down)
        self.sort_button = QToolButton()
        self.sort_button.setText("Sırala")
        self.sort_button.setToolTip("Sayfaları sırala")
        self.sort_button.setMenu(self.sort_menu)
        self.sort_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.sort_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toolbar.addWidget(self.sort_button)
        self.addToolBar(toolbar)
        self.toolbar = toolbar
        self._refresh_icons()

    def _combo(self, choices) -> QComboBox:
        combo = QComboBox()
        for value, label in choices:
            combo.addItem(label, value)
        combo.currentIndexChanged.connect(self._options_changed)
        return combo

    def _build_central(self) -> None:
        panel = QWidget()
        panel.setMinimumWidth(270)
        panel.setMaximumWidth(380)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(10)

        heading = QLabel("Sayfa önizlemesi")
        font = heading.font()
        font.setBold(True)
        heading.setFont(font)
        layout.addWidget(heading)
        self.preview = PagePreview()
        layout.addWidget(self.preview, 1)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(line)

        settings_heading = QLabel("PDF ayarları")
        settings_heading.setFont(font)
        layout.addWidget(settings_heading)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        self.page_size_combo = self._combo(PAGE_SIZE_CHOICES)
        self.orientation_combo = self._combo(ORIENTATION_CHOICES)
        self.margin_combo = self._combo(MARGIN_CHOICES)
        self.quality_combo = self._combo(QUALITY_CHOICES)
        self.quality_combo.setToolTip(
            "Orijinal: JPEG'ler hiç değiştirilmeden, diğerleri kayıpsız eklenir.\n"
            "Yüksek / Küçük dosya: Görseller küçültülüp JPEG olarak sıkıştırılır; dosya boyutu azalır.")
        form.addRow("Sayfa boyutu", self.page_size_combo)
        form.addRow("Yön", self.orientation_combo)
        form.addRow("Kenar boşluğu", self.margin_combo)
        form.addRow("Kalite", self.quality_combo)
        layout.addLayout(form)

        self.open_after_check = QCheckBox("Oluşturduktan sonra PDF'i aç")
        layout.addWidget(self.open_after_check)

        self.create_button = QPushButton("PDF oluştur")
        self.create_button.setObjectName("primary")
        self.create_button.setStyleSheet(PRIMARY_STYLE)
        self.create_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.create_button.clicked.connect(self.choose_output)
        layout.addWidget(self.create_button)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setObjectName("main_splitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self.list)
        splitter.addWidget(panel)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([640, 300])
        self.splitter = splitter
        self.setCentralWidget(splitter)

        self.count_label = QLabel()
        self.statusBar().addPermanentWidget(self.count_label)
        self.resize(980, 640)

    # ------------------------------------------------------------------ ayarlar

    @staticmethod
    def _select(combo: QComboBox, value) -> None:
        index = combo.findData(value)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _load_settings(self) -> None:
        s = self.settings
        for combo in (self.page_size_combo, self.orientation_combo, self.margin_combo, self.quality_combo):
            combo.blockSignals(True)
        self._select(self.page_size_combo, s.value("pdf/page_size", "A4"))
        self._select(self.orientation_combo, s.value("pdf/orientation", ORIENTATION_AUTO))
        try:
            self._select(self.margin_combo, float(s.value("pdf/margin_mm", 0.0)))
        except (TypeError, ValueError):
            pass
        self._select(self.quality_combo, s.value("pdf/quality", QUALITY_ORIGINAL))
        for combo in (self.page_size_combo, self.orientation_combo, self.margin_combo, self.quality_combo):
            combo.blockSignals(False)
        self.open_after_check.setChecked(str(s.value("pdf/open_after", "true")).lower() == "true")
        geometry = s.value("window/geometry")
        if isinstance(geometry, QByteArray) and not geometry.isEmpty():
            self.restoreGeometry(geometry)
        state = s.value("window/splitter")
        if isinstance(state, QByteArray) and not state.isEmpty():
            self.splitter.restoreState(state)
        self._options_changed()

    def _save_settings(self) -> None:
        s = self.settings
        options = self.options()
        s.setValue("pdf/page_size", options.page_size)
        s.setValue("pdf/orientation", options.orientation)
        s.setValue("pdf/margin_mm", options.margin_mm)
        s.setValue("pdf/quality", options.quality)
        s.setValue("pdf/open_after", "true" if self.open_after_check.isChecked() else "false")
        s.setValue("window/geometry", self.saveGeometry())
        s.setValue("window/splitter", self.splitter.saveState())
        s.sync()

    def options(self, title: str | None = None) -> PdfOptions:
        return PdfOptions(
            page_size=self.page_size_combo.currentData(),
            orientation=self.orientation_combo.currentData(),
            margin_mm=float(self.margin_combo.currentData()),
            quality=self.quality_combo.currentData(),
            title=title,
        )

    def _options_changed(self, *_args) -> None:
        self.orientation_combo.setEnabled(self.page_size_combo.currentData() != PAGE_IMAGE)
        self.preview.set_options(self.options())

    # ------------------------------------------------------------------ sayfa listesi

    def add_paths(self, paths, row: int | None = None) -> list[PageEntry]:
        """Dosya/klasörleri ekler. Aynı anda eklenen dosyalar ada göre (doğal) sıralanır."""
        paths = sorted((Path(p) for p in paths), key=lambda p: natural_key(p.name))
        result = probe_all(paths)
        entries = [PageEntry(info) for info in result.pages]
        if entries:
            self.list.insert_entries(entries, row)
            first = self.list.find_row(entries[0].key)
            self.list.select_rows(range(first, first + len(entries)))
            for entry in entries:
                self.thumbnails.request(entry.key, entry.path, entry.info.frame)
            if not self.settings.value("dirs/save"):
                self.settings.setValue("dirs/save", str(entries[0].path.parent))
        if result.failed:
            self._warn_unreadable(result.failed)
        self._update_state()
        return entries

    def _warn_unreadable(self, paths: list[Path]) -> None:
        names = "\n".join(f"• {p.name}" for p in paths[:12])
        if len(paths) > 12:
            names += f"\n… ve {len(paths) - 12} dosya daha"
        formats = "JPEG, PNG, HEIC, WebP, TIFF, BMP, GIF" if HEIF_SUPPORTED else "JPEG, PNG, WebP, TIFF, BMP, GIF"
        message = f"Şu dosyalar görsel olarak açılamadı ve eklenmedi:\n\n{names}\n\nDesteklenen biçimler: {formats}."
        self.statusBar().showMessage(f"{len(paths)} dosya eklenemedi", 6000)
        if self.interactive:
            QMessageBox.warning(self, "Bazı dosyalar eklenemedi", message)

    def _on_thumbnail(self, key: int, image: QImage) -> None:
        row = self.list.find_row(key)
        if row < 0:
            return
        entry = self.list.entry(row)
        entry.thumbnail = None if image.isNull() else image
        entry.failed = image.isNull()
        self.list.refresh_row(row)
        if row in self.list.selected_rows() or self.list.currentRow() == row:
            self._update_preview()

    def choose_files(self) -> None:
        start = self.settings.value("dirs/open") or str(Path.home())
        files, _ = QFileDialog.getOpenFileNames(self, "Görsel ekle", start, image_dialog_filter())
        if files:
            self.settings.setValue("dirs/open", str(Path(files[0]).parent))
            self.add_paths(files)

    def remove_selected(self) -> None:
        rows = self.list.selected_rows()
        if not rows:
            return
        self.list.remove_rows(rows)
        if self.list.count():
            self.list.select_rows([min(rows[0], self.list.count() - 1)])
        self._update_state()

    def clear_all(self) -> None:
        if not self.list.count():
            return
        if self.interactive:
            answer = QMessageBox.question(self, "Listeyi temizle",
                                          f"{self.list.count()} sayfanın tümü listeden kaldırılsın mı?\n"
                                          "(Dosyalarınız silinmez.)")
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.thumbnails.clear()
        self.list.clear()
        self._update_state()

    def rotate_selected(self, degrees: int) -> None:
        rows = self.list.selected_rows()
        for row in rows:
            entry = self.list.entry(row)
            entry.rotation = (entry.rotation + degrees) % 360
            self.list.refresh_row(row)
        if rows:
            self._update_preview()

    def move_selected(self, step: int) -> None:
        rows = self.list.selected_rows()
        if not rows:
            return
        if step < 0:
            target = max(0, rows[0] - 1)
        else:
            target = min(self.list.count(), rows[-1] + 2)
        self.list.move_rows(rows, target)

    def move_selected_to(self, target: int | None) -> None:
        rows = self.list.selected_rows()
        if rows:
            self.list.move_rows(rows, self.list.count() if target is None else target)

    def sort_pages(self, mode: str) -> None:
        entries = self.list.entries()
        if len(entries) < 2:
            return

        def mtime(entry: PageEntry) -> float:
            try:
                return entry.path.stat().st_mtime
            except OSError:
                return 0.0

        if mode == "name":
            entries.sort(key=lambda e: (natural_key(e.path.name), e.info.frame))
        elif mode == "name_desc":
            entries.sort(key=lambda e: (natural_key(e.path.name), e.info.frame), reverse=True)
        elif mode == "date":
            entries.sort(key=lambda e: (mtime(e), natural_key(e.path.name), e.info.frame))
        elif mode == "reverse":
            entries.reverse()
        else:
            raise ValueError(mode)
        self.list.reorder(entries)

    def _show_context_menu(self, pos) -> None:
        item = self.list.itemAt(pos)
        if item is not None and not item.isSelected():
            self.list.select_rows([self.list.row(item)])
        menu = QMenu(self)
        if self.list.selected_rows():
            for action in (self.act_rotate_left, self.act_rotate_right, None, self.act_move_up, self.act_move_down,
                           self.act_move_first, self.act_move_last, None, self.act_remove):
                menu.addSeparator() if action is None else menu.addAction(action)
            if len(self.list.selected_rows()) == 1:
                entry = self.list.entry(self.list.selected_rows()[0])
                menu.addSeparator()
                menu.addAction("Dosyayı klasörde göster", lambda: reveal_in_file_manager(entry.path))
        else:
            menu.addAction(self.act_add)
        menu.exec(self.list.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------ durum

    def _update_state(self) -> None:
        count = self.list.count()
        selected = len(self.list.selected_rows())
        has_selection = selected > 0
        for action in (self.act_remove, self.act_rotate_left, self.act_rotate_right, self.act_move_up,
                       self.act_move_down, self.act_move_first, self.act_move_last):
            action.setEnabled(has_selection)
        self.act_clear.setEnabled(count > 0)
        self.sort_button.setEnabled(count > 1)
        self.sort_menu.setEnabled(count > 1)
        busy = self.worker is not None
        self.act_create.setEnabled(count > 0 and not busy)
        self.create_button.setEnabled(count > 0 and not busy)
        if count == 0:
            self.count_label.setText("Sayfa yok")
        elif selected > 1:
            self.count_label.setText(f"{count} sayfa · {selected} seçili")
        else:
            self.count_label.setText(f"{count} sayfa")
        self._update_preview()

    def _update_preview(self) -> None:
        rows = self.list.selected_rows()
        row = self.list.currentRow() if self.list.currentRow() in rows else (rows[0] if rows else -1)
        if row < 0 and self.list.count():
            row = 0
        if row < 0:
            self.preview.set_image(None, None, None)
            return
        entry = self.list.entry(row)
        self.preview.set_image(entry.shown_pixmap(), entry.shown_size(), entry.info.dpi)

    def _refresh_icons(self) -> None:
        color = self.palette().color(QPalette.ColorRole.WindowText)
        for action in self.findChildren(QAction):
            name = action.data()
            if isinstance(name, str):
                action.setIcon(tool_icon(name, color))
        self.sort_button.setIcon(tool_icon("sort", color))

    def changeEvent(self, event) -> None:
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange, QEvent.Type.StyleChange):
            if hasattr(self, "sort_button"):
                self._refresh_icons()
        super().changeEvent(event)

    # ------------------------------------------------------------------ PDF

    def suggested_output(self) -> Path:
        entries = self.list.entries()
        folder = Path(self.settings.value("dirs/save") or (entries[0].path.parent if entries else Path.home()))
        if len(entries) == 1 or (entries and all(e.path == entries[0].path for e in entries)):
            name = entries[0].path.stem
        elif entries:
            name = entries[0].path.parent.name or "Görseller"
        else:
            name = "Görseller"
        return folder / f"{name}.pdf"

    def choose_output(self) -> None:
        if not self.list.count() or self.worker is not None:
            return
        target, _ = QFileDialog.getSaveFileName(self, "PDF'i kaydet", str(self.suggested_output()),
                                                "PDF belgesi (*.pdf)")
        if not target:
            return
        path = Path(target)
        if path.suffix.lower() != ".pdf":
            path = path.with_name(path.name + ".pdf")
        self.settings.setValue("dirs/save", str(path.parent))
        self.create_pdf(path)

    def create_pdf(self, output: Path) -> None:
        """PDF'i arka planda oluşturmaya başlar; bitince ``pdf_created`` ya da ``conversion_failed`` yayılır."""
        pages = [entry.source() for entry in self.list.entries()]
        if not pages or self.worker is not None:
            return
        self.worker = ConvertWorker(pages, Path(output), self.options(title=Path(output).stem), self)
        self.worker.progressed.connect(self._on_progress)
        self.worker.succeeded.connect(self._on_succeeded)
        self.worker.failed.connect(self._on_failed)
        self.worker.cancelled.connect(self._on_cancelled)
        self.worker.finished.connect(self._on_worker_finished)
        if self.interactive:
            self._progress = QProgressDialog("PDF oluşturuluyor…", "İptal", 0, len(pages), self)
            self._progress.setWindowTitle(APP_DISPLAY_NAME)
            self._progress.setWindowModality(Qt.WindowModality.WindowModal)
            self._progress.setMinimumDuration(400)
            self._progress.setAutoClose(False)
            self._progress.setAutoReset(False)
            self._progress.canceled.connect(self.worker.cancel)
        self._update_state()
        self.statusBar().showMessage("PDF oluşturuluyor…")
        self.worker.start()

    def _on_progress(self, done: int, total: int) -> None:
        if self._progress is not None:
            self._progress.setValue(done)
            self._progress.setLabelText(f"PDF oluşturuluyor… ({done}/{total})")
        self.statusBar().showMessage(f"PDF oluşturuluyor… {done}/{total}")

    def _close_progress(self) -> None:
        if self._progress is not None:
            self._progress.canceled.disconnect()
            self._progress.close()
            self._progress.deleteLater()
            self._progress = None

    def _on_succeeded(self, path: str) -> None:
        self._close_progress()
        self.statusBar().showMessage(f"PDF kaydedildi: {path}", 10000)
        self.pdf_created.emit(path)
        if self.interactive:
            if self.open_after_check.isChecked():
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))
            else:
                self._show_success(Path(path))

    def _show_success(self, path: Path) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(APP_DISPLAY_NAME)
        box.setText(f"PDF oluşturuldu ({self.list.count()} sayfa).")
        box.setInformativeText(str(path))
        open_button = box.addButton("Aç", QMessageBox.ButtonRole.AcceptRole)
        reveal_button = box.addButton("Klasörde göster", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Kapat", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is open_button:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        elif box.clickedButton() is reveal_button:
            reveal_in_file_manager(path)

    def _on_failed(self, message: str) -> None:
        self._close_progress()
        self.statusBar().showMessage("PDF oluşturulamadı", 8000)
        self.conversion_failed.emit(message)
        if self.interactive:
            QMessageBox.critical(self, "PDF oluşturulamadı", message)

    def _on_cancelled(self) -> None:
        self._close_progress()
        self.statusBar().showMessage("PDF oluşturma iptal edildi", 5000)
        self.conversion_failed.emit("İptal edildi")

    def _on_worker_finished(self) -> None:
        if self.worker is not None:
            self.worker.deleteLater()
        self.worker = None
        self._update_state()

    def show_about(self) -> None:
        QMessageBox.about(
            self, f"{APP_DISPLAY_NAME} hakkında",
            f"<b>{APP_DISPLAY_NAME}</b> {__version__}<br><br>"
            "Görselleri istediğiniz sırayla tek bir PDF dosyasında birleştirir.<br>"
            "Tüm işlemler bilgisayarınızda yapılır; hiçbir dosya internete gönderilmez.<br><br>"
            "MIT Lisansı · UsefulDesktopApps")

    # ------------------------------------------------------------------ pencere olayları

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self.add_paths(paths)

    def closeEvent(self, event) -> None:
        if self.worker is not None:
            self.worker.cancel()
            self.worker.wait(10000)
        self.thumbnails.clear()
        self.thumbnails.wait(5000)
        self._save_settings()
        super().closeEvent(event)

