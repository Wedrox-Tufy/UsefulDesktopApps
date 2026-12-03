"""Geçmiş listesi için Qt modeli ve satır çizici (delegate)."""

from __future__ import annotations

import time
from typing import Callable, Optional

from PySide6.QtCore import QAbstractListModel, QEvent, QModelIndex, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from ..core.models import ClipEntry
from .formatting import entry_meta
from .icons import draw_cross, draw_pin
from .theme import Palette

ENTRY_ROLE = Qt.ItemDataRole.UserRole + 1
PREVIEW_CHARS = 160
TOOLTIP_CHARS = 600


class HistoryListModel(QAbstractListModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._entries: list[ClipEntry] = []
        self._previews: list[str] = []

    def set_entries(self, entries: list[ClipEntry]) -> None:
        self.beginResetModel()
        self._entries = list(entries)
        self._previews = [e.content.preview(PREVIEW_CHARS) for e in self._entries]
        self.endResetModel()

    def entry_at(self, row: int) -> Optional[ClipEntry]:
        return self._entries[row] if 0 <= row < len(self._entries) else None

    def row_of(self, entry_id: int) -> int:
        return next((i for i, e in enumerate(self._entries) if e.id == entry_id), -1)

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802 (Qt API)
        return 0 if parent.isValid() else len(self._entries)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._entries):
            return None
        entry = self._entries[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return self._previews[index.row()]
        if role == ENTRY_ROLE:
            return entry
        if role == Qt.ItemDataRole.ToolTipRole:
            text = entry.content.search_text()
            return text[:TOOLTIP_CHARS] + ("…" if len(text) > TOOLTIP_CHARS else "")
        return None


class EntryDelegate(QStyledItemDelegate):
    pinClicked = Signal(int)  # kayıt kimliği
    deleteClicked = Signal(int)

    ROW_HEIGHT = 50
    BUTTON = 22
    PAD = 10

    def __init__(self, palette: Callable[[], Palette], parent=None):
        super().__init__(parent)
        self._palette = palette
        self._title_font: Optional[QFont] = None
        self._meta_font: Optional[QFont] = None
        self.now: Callable[[], float] = time.time

    def _fonts(self, base: QFont) -> tuple[QFont, QFont]:
        if self._title_font is None:
            self._title_font = QFont(base)
            self._title_font.setPointSizeF(max(base.pointSizeF(), 10.0) + 0.5)
            self._meta_font = QFont(base)
            self._meta_font.setPointSizeF(max(base.pointSizeF() - 1.5, 8.0))
        return self._title_font, self._meta_font

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(option.rect.width(), self.ROW_HEIGHT)

    def button_rects(self, row_rect) -> tuple[QRectF, QRectF]:
        size = self.BUTTON
        y = row_rect.center().y() - size / 2 + 1
        delete = QRectF(row_rect.right() - self.PAD - size, y, size, size)
        pin = QRectF(delete.left() - 4 - size, y, size, size)
        return pin, delete

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        entry: ClipEntry = index.data(ENTRY_ROLE)
        if entry is None:
            return
        p = self._palette()
        title_font, meta_font = self._fonts(option.font)
        rect = QRectF(option.rect).adjusted(4, 1, -4, -1)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if selected or hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(p.selection if selected else p.hover))
            painter.drawRoundedRect(rect, 6, 6)

        pin_rect, delete_rect = self.button_rects(option.rect)
        show_buttons = selected or hovered
        text_right = (pin_rect.left() - 6) if (show_buttons or entry.pinned) else rect.right() - self.PAD
        text_left = rect.left() + self.PAD
        width = max(10, int(text_right - text_left))

        painter.setFont(title_font)
        painter.setPen(QColor(p.text))
        fm = QFontMetrics(title_font)
        title = fm.elidedText(index.data(Qt.ItemDataRole.DisplayRole) or "", Qt.TextElideMode.ElideRight, width)
        painter.drawText(QRectF(text_left, rect.top() + 6, width, fm.height()), Qt.AlignmentFlag.AlignLeft, title)

        painter.setFont(meta_font)
        painter.setPen(QColor(p.muted))
        mfm = QFontMetrics(meta_font)
        meta = mfm.elidedText(entry_meta(entry, self.now()), Qt.TextElideMode.ElideRight, width)
        painter.drawText(
            QRectF(text_left, rect.bottom() - 6 - mfm.height(), width, mfm.height()), Qt.AlignmentFlag.AlignLeft, meta
        )

        if show_buttons:
            draw_pin(painter, pin_rect.adjusted(3, 3, -3, -3), QColor(p.accent if entry.pinned else p.muted), entry.pinned)
            draw_cross(painter, delete_rect, QColor(p.muted))
        elif entry.pinned:
            draw_pin(painter, pin_rect.adjusted(3, 3, -3, -3), QColor(p.accent), True)
        painter.restore()

    def editorEvent(self, event, model, option, index) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            entry: ClipEntry = index.data(ENTRY_ROLE)
            pin_rect, delete_rect = self.button_rects(option.rect)
            pos = event.position()
            if entry is not None and pin_rect.contains(pos):
                self.pinClicked.emit(entry.id)
                return True
            if entry is not None and delete_rect.contains(pos):
                self.deleteClicked.emit(entry.id)
                return True
        return super().editorEvent(event, model, option, index)

    def hits_button(self, row_rect, pos) -> bool:
        pin_rect, delete_rect = self.button_rects(row_rect)
        return pin_rect.contains(pos) or delete_rect.contains(pos)
