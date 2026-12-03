"""Sürükle-bırak ile sıralanabilen küçük resim ızgarası."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QMimeData, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QImage, QPainter, QPalette, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (
    QAbstractItemView,
    QListView,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
)

from ..core.converter import PageSource
from ..core.images import PageInfo
from ..core.orientation import display_size, transform_for

INTERNAL_MIME = "application/x-imagetopdf-rows"
ENTRY_ROLE = Qt.ItemDataRole.UserRole + 1

THUMB_BOX = 136
CELL = QSize(164, 196)

_keys = itertools.count(1)


@dataclass(eq=False)
class PageEntry:
    """Listedeki bir sayfa. ``thumbnail`` EXIF yönü uygulanmış, kullanıcı döndürmesi uygulanmamış haldedir."""

    info: PageInfo
    rotation: int = 0
    thumbnail: QImage | None = None
    failed: bool = False
    key: int = field(default_factory=lambda: next(_keys))

    @property
    def path(self) -> Path:
        return self.info.path

    @property
    def label(self) -> str:
        name = self.info.path.name
        if self.info.frame_count > 1:
            return f"{name} · s.{self.info.frame + 1}"
        return name

    def shown_size(self) -> tuple[int, int]:
        """Döndürmeler uygulandıktan sonra görünen piksel boyutu."""
        transform = transform_for(self.info.exif_orientation, self.rotation)
        w, h = display_size(self.info.width, self.info.height, transform)
        return int(w), int(h)

    def shown_pixmap(self) -> QPixmap | None:
        if self.thumbnail is None or self.thumbnail.isNull():
            return None
        pixmap = QPixmap.fromImage(self.thumbnail)
        if self.rotation:
            pixmap = pixmap.transformed(QTransform().rotate(self.rotation), Qt.TransformationMode.SmoothTransformation)
        return pixmap

    def source(self) -> PageSource:
        return PageSource(self.info.path, self.info.frame, self.rotation)


class _Delegate(QStyledItemDelegate):
    def sizeHint(self, option, index) -> QSize:
        return CELL

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        entry: PageEntry = index.data(ENTRY_ROLE)
        if entry is None:
            return
        palette = option.palette
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        cell = QRectF(option.rect).adjusted(4, 4, -4, -4)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if selected or hovered:
            color = QColor(palette.color(QPalette.ColorRole.Highlight))
            color.setAlphaF(0.22 if selected else 0.08)
            painter.setPen(QPen(palette.color(QPalette.ColorRole.Highlight), 1.5) if selected else Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawRoundedRect(cell, 8, 8)

        box = QRectF(cell.center().x() - THUMB_BOX / 2, cell.top() + 8, THUMB_BOX, THUMB_BOX)
        pixmap = entry.shown_pixmap()
        if pixmap is not None:
            scaled = QSize(pixmap.width(), pixmap.height()).scaled(box.size().toSize(),
                                                                    Qt.AspectRatioMode.KeepAspectRatio)
            target = QRectF(0, 0, scaled.width(), scaled.height())
            target.moveCenter(box.center())
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 40))
            painter.drawRoundedRect(target.translated(0, 1.5), 2, 2)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(target.toRect(), pixmap)
            painter.setPen(QPen(QColor(0, 0, 0, 50), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(target)
        else:
            painter.setPen(QPen(palette.color(QPalette.ColorRole.Mid), 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            placeholder = box.adjusted(18, 10, -18, -10)
            painter.drawRoundedRect(placeholder, 4, 4)
            painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
            painter.drawText(placeholder, Qt.AlignmentFlag.AlignCenter,
                             "Okunamadı" if entry.failed else "Yükleniyor…")

        # Sayfa numarası rozeti
        number = str(index.row() + 1)
        font = QFont(option.font)
        font.setBold(True)
        font.setPointSizeF(max(7.0, option.font.pointSizeF() * 0.85))
        painter.setFont(font)
        metrics = painter.fontMetrics()
        badge = QRectF(box.left() - 2, box.top() - 4, max(22, metrics.horizontalAdvance(number) + 12), 20)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(palette.color(QPalette.ColorRole.Highlight))
        painter.drawRoundedRect(badge, 10, 10)
        painter.setPen(palette.color(QPalette.ColorRole.HighlightedText))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, number)

        # Dosya adı
        painter.setFont(option.font)
        text_rect = QRectF(cell.left() + 6, box.bottom() + 8, cell.width() - 12, cell.bottom() - box.bottom() - 10)
        painter.setPen(palette.color(QPalette.ColorRole.Text))
        elided = painter.fontMetrics().elidedText(entry.label, Qt.TextElideMode.ElideMiddle, int(text_rect.width()))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, elided)
        painter.restore()


class ImageListWidget(QListWidget):
    """Sayfaların sırasını tutan görünüm.

    Sürükle-bırak tamamen burada ele alınır: içeriden sürükleme seçili sayfaları bırakılan yere taşır,
    dışarıdan (Finder/Gezgin) bırakılan dosyalar ``files_dropped`` ile bırakılan konuma eklenmek üzere bildirilir.
    """

    files_dropped = Signal(list, int)
    order_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setGridSize(CELL)
        self.setSpacing(0)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setItemDelegate(_Delegate(self))
        self.setAccessibleName("Sayfalar")
        self._drop_row: int | None = None
        self.empty_hint = ("Görselleri buraya sürükleyip bırakın",
                           "ya da “Görsel ekle” düğmesini kullanın. Sırayı sürükleyerek değiştirebilirsiniz.")

    # --- Veri ---

    def entries(self) -> list[PageEntry]:
        return [self.item(row).data(ENTRY_ROLE) for row in range(self.count())]

    def entry(self, row: int) -> PageEntry:
        return self.item(row).data(ENTRY_ROLE)

    def selected_rows(self) -> list[int]:
        return sorted(index.row() for index in self.selectedIndexes())

    def insert_entries(self, entries: list[PageEntry], row: int | None = None) -> None:
        row = self.count() if row is None else max(0, min(row, self.count()))
        for offset, entry in enumerate(entries):
            item = QListWidgetItem()
            item.setData(ENTRY_ROLE, entry)
            item.setText(entry.label)
            item.setToolTip(str(entry.path))
            item.setSizeHint(CELL)
            self.insertItem(row + offset, item)
        if entries:
            self.order_changed.emit()

    def find_row(self, key: int) -> int:
        for row in range(self.count()):
            if self.entry(row).key == key:
                return row
        return -1

    def refresh_row(self, row: int) -> None:
        self.update(self.indexFromItem(self.item(row)))

    def select_rows(self, rows) -> None:
        self.clearSelection()
        rows = sorted(rows)
        for row in rows:
            self.item(row).setSelected(True)
        if rows:
            self.setCurrentRow(rows[0], self.selectionModel().SelectionFlag.NoUpdate)
            self.scrollToItem(self.item(rows[0]))

    def move_rows(self, rows, target: int) -> list[int]:
        """``rows`` satırlarını kendi aralarındaki sırayı koruyarak ``target`` konumunun önüne taşır."""
        rows = sorted({r for r in rows if 0 <= r < self.count()})
        if not rows:
            return []
        target = max(0, min(target, self.count()))
        insert_at = target - sum(1 for r in rows if r < target)
        taken = [self.takeItem(r) for r in reversed(rows)][::-1]
        for offset, item in enumerate(taken):
            self.insertItem(insert_at + offset, item)
        new_rows = list(range(insert_at, insert_at + len(taken)))
        self.select_rows(new_rows)
        if new_rows != rows:
            self.order_changed.emit()
        return new_rows

    def remove_rows(self, rows) -> None:
        for row in sorted(set(rows), reverse=True):
            self.takeItem(row)
        self.order_changed.emit()

    def reorder(self, entries: list[PageEntry]) -> None:
        """Listeyi verilen sıraya göre yeniden dizer (sıralama komutları için)."""
        by_key = {self.entry(r).key: r for r in range(self.count())}
        items = [self.item(by_key[e.key]) for e in entries]
        while self.count():
            self.takeItem(0)
        for item in items:
            self.addItem(item)
        self.order_changed.emit()

    # --- Sürükle-bırak ---

    def drop_row_at(self, pos: QPoint) -> int:
        """Bırakma noktasına göre ekleme konumu (0..count)."""
        for row in range(self.count()):
            rect = self.visualItemRect(self.item(row))
            if pos.y() < rect.top():
                return row
            if rect.top() <= pos.y() <= rect.bottom() and pos.x() < rect.center().x():
                return row
        return self.count()

    def startDrag(self, actions) -> None:
        rows = self.selected_rows()
        if not rows:
            return
        mime = QMimeData()
        mime.setData(INTERNAL_MIME, ",".join(map(str, rows)).encode("ascii"))
        drag = QDrag(self)
        drag.setMimeData(mime)
        pixmap = self.entry(rows[0]).shown_pixmap()
        if pixmap is not None:
            drag.setPixmap(pixmap.scaled(72, 72, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation))
        # Taşıma işini dropEvent yapar; Qt'nin kaynağı silmemesi için dönen eylem önemsizdir.
        drag.exec(Qt.DropAction.MoveAction)
        self._set_drop_row(None)

    def _accepts(self, event) -> bool:
        mime = event.mimeData()
        if mime.hasFormat(INTERNAL_MIME):
            return event.source() is self
        return mime.hasUrls() and any(url.isLocalFile() for url in mime.urls())

    def _set_drop_row(self, row: int | None) -> None:
        if row != self._drop_row:
            self._drop_row = row
            self.viewport().update()

    def dragEnterEvent(self, event) -> None:
        if self._accepts(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if not self._accepts(event):
            event.ignore()
            return
        pos = event.position().toPoint()
        self._set_drop_row(self.drop_row_at(pos))
        self._autoscroll(pos)
        if event.mimeData().hasFormat(INTERNAL_MIME):
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:
        self._set_drop_row(None)
        event.accept()

    def dropEvent(self, event) -> None:
        target = self.drop_row_at(event.position().toPoint())
        self._set_drop_row(None)
        mime = event.mimeData()
        if mime.hasFormat(INTERNAL_MIME) and event.source() is self:
            self.move_rows(self.selected_rows(), target)
            # IgnoreAction: QAbstractItemView sürüklenen öğeleri kaynaktan silmeye kalkmasın.
            event.setDropAction(Qt.DropAction.IgnoreAction)
            event.accept()
            return
        paths = [url.toLocalFile() for url in mime.urls() if url.isLocalFile()]
        if paths:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.files_dropped.emit(paths, target)
        else:
            event.ignore()

    def _autoscroll(self, pos: QPoint) -> None:
        bar = self.verticalScrollBar()
        margin = 40
        if pos.y() < margin:
            bar.setValue(bar.value() - 12)
        elif pos.y() > self.viewport().height() - margin:
            bar.setValue(bar.value() + 12)

    # --- Çizim ---

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.count() == 0:
            self._paint_empty(painter)
        elif self._drop_row is not None:
            self._paint_drop_indicator(painter)
        painter.end()

    def _paint_drop_indicator(self, painter: QPainter) -> None:
        row = self._drop_row
        if row < self.count():
            rect = self.visualItemRect(self.item(row))
            x = rect.left() + 1
        else:
            rect = self.visualItemRect(self.item(self.count() - 1))
            x = rect.right() - 1
        color = self.palette().color(QPalette.ColorRole.Highlight)
        painter.setPen(QPen(color, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(x, rect.top() + 8, x, rect.bottom() - 8)
        painter.setBrush(color)
        painter.drawEllipse(QRectF(x - 4, rect.top() + 4, 8, 8))

    def _paint_empty(self, painter: QPainter) -> None:
        palette = self.palette()
        area = QRectF(self.viewport().rect()).adjusted(24, 24, -24, -24)
        dashed = QPen(palette.color(QPalette.ColorRole.Highlight) if self._drop_row is not None
                      else palette.color(QPalette.ColorRole.Mid), 2, Qt.PenStyle.DashLine)
        painter.setPen(dashed)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(area, 14, 14)

        title_font = QFont(self.font())
        title_font.setPointSizeF(self.font().pointSizeF() * 1.35)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(palette.color(QPalette.ColorRole.Text))
        center = area.center()
        painter.drawText(QRect(int(area.left()), int(center.y() - 30), int(area.width()), 30),
                         Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, self.empty_hint[0])
        painter.setFont(self.font())
        painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
        painter.drawText(QRect(int(area.left() + 16), int(center.y() + 6), int(area.width() - 32), 48),
                         Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                         self.empty_hint[1])
