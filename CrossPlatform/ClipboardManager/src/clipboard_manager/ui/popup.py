"""Kısayolla açılan, klavye odaklı geçmiş seçim penceresi."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, QItemSelectionModel, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QMenu,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.models import ClipEntry
from ..core.osinfo import MACOS
from ..core.search import filter_entries
from .history_view import ENTRY_ROLE, EntryDelegate, HistoryListModel
from .theme import LIGHT_PALETTE, Palette, popup_stylesheet

WIDTH = 460
HEIGHT = 500
MARGIN = 8  # gölgesiz yuvarlak köşeler için şeffaf kenar
CLEAR_CONFIRM_MS = 4000  # "Temizle" ikinci basışla onaylanmalı
_MODIFIER_KEYS = {Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Meta, Qt.Key.Key_Alt, Qt.Key.Key_AltGr}


class HistoryPopup(QWidget):
    CLEAR_LABEL = "Temizle"

    pasteRequested = Signal(int)
    pinToggled = Signal(int)
    deleteRequested = Signal(int)
    settingsRequested = Signal()
    clearUnpinnedRequested = Signal()  # sabitlenenler hariç tüm geçmişi sil (onaylandı)
    dismissed = Signal(bool)  # True: önceki uygulamanın odağı geri yüklensin

    def __init__(self, os_name: str, parent: Optional[QWidget] = None):
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        super().__init__(parent, flags)
        self.os_name = os_name
        self._palette = LIGHT_PALETTE
        self._entries: list[ClipEntry] = []
        self._closing_silently = False
        self._clear_armed = False
        self._disarm_timer = QTimer(self)
        self._disarm_timer.setSingleShot(True)
        self._disarm_timer.timeout.connect(self._disarm_clear)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Clipboard Manager")
        self.resize(WIDTH, HEIGHT)
        self._build()
        self.apply_palette(self._palette)

    # -- Kurulum ---------------------------------------------------------- #
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
        card = QFrame(self)
        card.setObjectName("card")
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 10, 10, 8)
        layout.setSpacing(6)

        header = QHBoxLayout()
        self.search = QLineEdit(card)
        self.search.setObjectName("search")
        self.search.setPlaceholderText("Geçmişte ara…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        self.search.installEventFilter(self)
        header.addWidget(self.search, 1)

        self.filter_button = QPushButton("Sabitlenenler", card)
        self.filter_button.setObjectName("filter")
        self.filter_button.setCheckable(True)
        self.filter_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.filter_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.filter_button.toggled.connect(self._apply_filter)
        header.addWidget(self.filter_button)

        self.clear_button = QPushButton(self.CLEAR_LABEL, card)
        self.clear_button.setObjectName("clear")
        self.clear_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        shortcut = "⌘⇧⌫" if self.os_name == MACOS else "Ctrl+Shift+Del"
        self.clear_button.setToolTip(f"Sabitlenenler hariç tüm geçmişi sil ({shortcut})")
        self.clear_button.clicked.connect(self.request_clear_unpinned)
        header.addWidget(self.clear_button)
        layout.addLayout(header)

        self.model = HistoryListModel(self)
        self.delegate = EntryDelegate(lambda: self._palette, self)
        self.delegate.pinClicked.connect(self._toggle_pin_id)
        self.delegate.deleteClicked.connect(self.deleteRequested.emit)

        self.list = QListView(card)
        self.list.setObjectName("list")
        self.list.setModel(self.model)
        self.list.setItemDelegate(self.delegate)
        self.list.setUniformItemSizes(True)
        self.list.setMouseTracking(True)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # klavye odağı arama kutusunda kalır
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.clicked.connect(lambda idx: self._paste_row(idx.row()))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._context_menu)

        self.empty = QLabel(card)
        self.empty.setObjectName("empty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)

        self.stack = QStackedWidget(card)
        self.stack.addWidget(self.list)
        self.stack.addWidget(self.empty)
        layout.addWidget(self.stack, 1)

        self.status = QLabel(card)
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        self.status.hide()
        layout.addWidget(self.status)

        self.hint = QLabel(self._hint_text(), card)
        self.hint.setObjectName("hint")
        layout.addWidget(self.hint)

    def _hint_text(self) -> str:
        if self.os_name == MACOS:
            return "↩ yapıştır    ⌘P sabitle    ⌘⌫ sil    ⇥ sabitlenenler    esc kapat"
        return "Enter yapıştır    Ctrl+P sabitle    Del sil    Tab sabitlenenler    Esc kapat"

    def apply_palette(self, palette: Palette) -> None:
        self._palette = palette
        self.setStyleSheet(popup_stylesheet(palette))
        self.list.viewport().update()

    # -- Veri ------------------------------------------------------------- #
    def set_entries(self, entries: list[ClipEntry]) -> None:
        """Kayıtları günceller; seçili kaydı mümkünse korur."""
        self._entries = list(entries)
        self._apply_filter(keep_selection=True)

    def selected_entry(self) -> Optional[ClipEntry]:
        index = self.list.currentIndex()
        return index.data(ENTRY_ROLE) if index.isValid() else None

    def _apply_filter(self, *_args, keep_selection: bool = False) -> None:
        previous = self.selected_entry() if keep_selection else None
        visible = filter_entries(self._entries, self.search.text(), self.filter_button.isChecked())
        self.model.set_entries(visible)
        row = self.model.row_of(previous.id) if previous is not None else -1
        self._select_row(row if row >= 0 else 0)
        if visible:
            self.stack.setCurrentWidget(self.list)
        else:
            self.empty.setText(self._empty_text())
            self.stack.setCurrentWidget(self.empty)

    def _empty_text(self) -> str:
        if self.search.text().strip():
            return "Eşleşen kayıt yok."
        if self.filter_button.isChecked():
            return "Sabitlenmiş kayıt yok.\nBir kaydı sabitlemek için seçip Ctrl+P (⌘P) tuşlarına basın."
        return "Geçmiş boş.\nKopyaladığınız metinler burada görünecek."

    def _select_row(self, row: int) -> None:
        count = self.model.rowCount()
        if count == 0:
            return
        row = max(0, min(count - 1, row))
        index = self.model.index(row, 0)
        self.list.selectionModel().setCurrentIndex(index, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.list.scrollTo(index)

    def show_status(self, message: str) -> None:
        self.status.setText(message)
        self.status.setVisible(bool(message))

    # -- Gösterme / gizleme ---------------------------------------------- #
    def present(self, entries: list[ClipEntry], anchor: QPoint) -> None:
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.filter_button.blockSignals(True)
        self.filter_button.setChecked(False)
        self.filter_button.blockSignals(False)
        self._disarm_clear()
        self.show_status("")
        self._entries = list(entries)
        self._apply_filter()
        self._select_row(0)
        self.move(self._position_near(anchor))
        self._closing_silently = False
        self.show()
        self.raise_()
        self.activateWindow()
        self.search.setFocus(Qt.FocusReason.ActiveWindowFocusReason)

    def _position_near(self, anchor: QPoint) -> QPoint:
        screen = QGuiApplication.screenAt(anchor) or QGuiApplication.primaryScreen()
        area: QRect = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        x = min(max(anchor.x() - MARGIN, area.left()), area.right() - self.width())
        y = min(max(anchor.y() - MARGIN, area.top()), area.bottom() - self.height())
        return QPoint(x, y)

    def dismiss(self, restore_focus: bool = True) -> None:
        if not self.isVisible():
            return
        self._closing_silently = True
        self.hide()
        self.dismissed.emit(restore_focus)

    def hide_for_paste(self) -> None:
        """Seçim yapıldı; kapatma bildirimi (``dismissed``) gönderilmez."""
        self._closing_silently = True
        self.hide()

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.WindowDeactivate and self.isVisible() and not self._closing_silently:
            # Kullanıcı başka bir yere tıkladı: kapat, odağı geri alma (kullanıcı zaten taşıdı).
            if QApplication.activePopupWidget() is None:
                self.dismiss(restore_focus=False)
        return super().event(event)

    # -- Klavye ----------------------------------------------------------- #
    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.search and event.type() == QEvent.Type.KeyPress:
            return self.handle_key(event)
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if not self.handle_key(event):
            super().keyPressEvent(event)

    def handle_key(self, event: QKeyEvent) -> bool:
        key = event.key()
        mods = event.modifiers()
        # Qt, macOS'ta Command tuşunu ControlModifier olarak bildirir; böylece aynı kod her iki
        # platformda Ctrl+P / ⌘P olarak çalışır.
        primary = bool(mods & Qt.KeyboardModifier.ControlModifier)
        row = self.list.currentIndex().row()
        page = max(1, self.list.viewport().height() // EntryDelegate.ROW_HEIGHT - 1)

        if self._is_clear_shortcut(event):
            self.request_clear_unpinned()
            return True
        if self._clear_armed and key not in _MODIFIER_KEYS:
            self._disarm_clear()  # başka bir tuşa basıldı: bekleyen temizleme onayı iptal

        if key == Qt.Key.Key_Escape:
            self.dismiss(restore_focus=True)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._paste_row(row)
        elif key == Qt.Key.Key_Down:
            self._select_row(row + 1)
        elif key == Qt.Key.Key_Up:
            self._select_row(row - 1)
        elif key == Qt.Key.Key_PageDown:
            self._select_row(row + page)
        elif key == Qt.Key.Key_PageUp:
            self._select_row(row - page)
        elif key == Qt.Key.Key_Tab or key == Qt.Key.Key_Backtab:
            self.filter_button.toggle()
        elif primary and key == Qt.Key.Key_P:
            self._toggle_pin_row(row)
        elif primary and key == Qt.Key.Key_Comma:
            self.dismiss(restore_focus=False)
            self.settingsRequested.emit()
        elif primary and Qt.Key.Key_1 <= key <= Qt.Key.Key_9:
            self._paste_row(key - Qt.Key.Key_1)
        elif self._is_delete_shortcut(event):
            self._delete_row(row)
        else:
            return False
        return True

    def _is_clear_shortcut(self, event: QKeyEvent) -> bool:
        mods = event.modifiers()
        if not (mods & Qt.KeyboardModifier.ControlModifier and mods & Qt.KeyboardModifier.ShiftModifier):
            return False
        keys = (Qt.Key.Key_Backspace, Qt.Key.Key_Delete) if self.os_name == MACOS else (Qt.Key.Key_Delete,)
        return event.key() in keys

    def _is_delete_shortcut(self, event: QKeyEvent) -> bool:
        key = event.key()
        primary = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if self.os_name == MACOS and primary and key == Qt.Key.Key_Backspace:
            return True
        if key == Qt.Key.Key_Delete:
            # Arama kutusunda imleç sonda değilse Delete normal metin silme işidir.
            return primary or self.search.cursorPosition() >= len(self.search.text())
        return False

    # -- Eylemler --------------------------------------------------------- #
    def _paste_row(self, row: int) -> None:
        entry = self.model.entry_at(row)
        if entry is not None:
            self.pasteRequested.emit(entry.id)

    def _toggle_pin_row(self, row: int) -> None:
        entry = self.model.entry_at(row)
        if entry is not None:
            self.pinToggled.emit(entry.id)

    def _toggle_pin_id(self, entry_id: int) -> None:
        self.pinToggled.emit(entry_id)

    def _delete_row(self, row: int) -> None:
        entry = self.model.entry_at(row)
        if entry is None:
            return
        # Silinen satırın yerine bir sonraki (yoksa bir önceki) seçili kalsın.
        neighbour = self.model.entry_at(row + 1) or self.model.entry_at(row - 1)
        self.deleteRequested.emit(entry.id)
        if neighbour is not None:
            self._select_row(self.model.row_of(neighbour.id))

    def request_clear_unpinned(self) -> None:
        """İlk çağrı onay ister, onay süresi içindeki ikinci çağrı temizler."""
        count = sum(1 for e in self._entries if not e.pinned)
        if count == 0:
            self._disarm_clear()
            self.show_status("Silinecek sabitlenmemiş kayıt yok.")
            return
        if not self._clear_armed:
            self._clear_armed = True
            self._set_clear_button(f"Onayla ({count})", armed=True)
            self.show_status(
                f"Sabitlenmemiş {count} kayıt silinecek; sabitlenenler korunur. Onaylamak için tekrar basın."
            )
            self._disarm_timer.start(CLEAR_CONFIRM_MS)
            return
        self._disarm_clear()
        self.clearUnpinnedRequested.emit()

    def _disarm_clear(self) -> None:
        if not self._clear_armed:
            return
        self._clear_armed = False
        self._disarm_timer.stop()
        self._set_clear_button(self.CLEAR_LABEL, armed=False)
        self.show_status("")

    def _set_clear_button(self, text: str, armed: bool) -> None:
        self.clear_button.setText(text)
        self.clear_button.setProperty("armed", armed)
        self.clear_button.style().unpolish(self.clear_button)
        self.clear_button.style().polish(self.clear_button)

    def _context_menu(self, pos: QPoint) -> None:
        index = self.list.indexAt(pos)
        if not index.isValid():
            return
        entry: ClipEntry = index.data(ENTRY_ROLE)
        menu = QMenu(self)
        menu.addAction("Yapıştır", lambda: self.pasteRequested.emit(entry.id))
        menu.addAction("Sabitlemeyi kaldır" if entry.pinned else "Sabitle", lambda: self.pinToggled.emit(entry.id))
        menu.addSeparator()
        menu.addAction("Sil", lambda: self.deleteRequested.emit(entry.id))
        menu.addAction("Sabitlenenler hariç temizle…", self.request_clear_unpinned)
        menu.exec(self.list.viewport().mapToGlobal(pos))
