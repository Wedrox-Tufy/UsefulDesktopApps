"""Seçili görselin, seçili sayfa ayarlarıyla PDF sayfasında nasıl duracağını gösterir."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..core.layout import MM, PAGE_IMAGE, PAGE_SIZES_MM, PdfOptions, layout_page, paper_size


class PagePreview(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(QSize(200, 220))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._options = PdfOptions()
        self._pixmap: QPixmap | None = None
        self._image_size: tuple[int, int] | None = None
        self._dpi: float | None = None
        self.caption = ""
        self.setAccessibleName("Sayfa önizlemesi")

    def set_options(self, options: PdfOptions) -> None:
        self._options = options
        self._update_caption()
        self.update()

    def set_image(self, pixmap: QPixmap | None, size: tuple[int, int] | None, dpi: float | None) -> None:
        self._pixmap = pixmap
        self._image_size = size
        self._dpi = dpi
        self._update_caption()
        self.update()

    def page_size_points(self) -> tuple[float, float]:
        if self._options.page_size == PAGE_IMAGE:
            if self._image_size is None:
                return 210 * MM, 297 * MM  # görsel yokken yer tutucu
            placement = layout_page(*self._image_size, self._dpi, self._options)
            return placement.page_width, placement.page_height
        if self._image_size is None:
            return tuple(v * MM for v in PAGE_SIZES_MM[self._options.page_size])  # dikey
        return paper_size(self._options, *self._image_size)

    def _update_caption(self) -> None:
        if self._options.page_size == PAGE_IMAGE and self._image_size is None:
            self.caption = "Görsel boyutunda"
        else:
            w, h = self.page_size_points()
            name = "Görsel boyutunda" if self._options.page_size == PAGE_IMAGE else self._options.page_size
            self.caption = f"{name} · {w / MM:.0f} × {h / MM:.0f} mm"
        self.setToolTip(self.caption)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        palette = self.palette()

        caption_height = self.fontMetrics().height() + 8
        area = QRectF(self.rect()).adjusted(10, 10, -10, -10 - caption_height)
        page_w, page_h = self.page_size_points()
        scale = min(area.width() / page_w, area.height() / page_h)
        page = QRectF(0, 0, page_w * scale, page_h * scale)
        page.moveCenter(area.center())

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 45))
        painter.drawRect(page.translated(0, 2))
        painter.setBrush(QColor("white"))
        painter.setPen(QPen(QColor(0, 0, 0, 60), 1))
        painter.drawRect(page)

        if self._image_size:
            placement = layout_page(self._image_size[0], self._image_size[1], self._dpi, self._options)
            # PDF'te y yukarı doğru artar; ekranda aşağı doğru.
            target = QRectF(page.left() + placement.x * scale,
                            page.top() + (placement.page_height - placement.y - placement.height) * scale,
                            placement.width * scale, placement.height * scale)
            if self._pixmap is not None and not self._pixmap.isNull():
                painter.drawPixmap(target, self._pixmap, QRectF(self._pixmap.rect()))
            else:
                painter.setBrush(QColor("#E9ECEF"))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRect(target)
            if self._options.margin_mm > 0:
                margin = self._options.margin_mm * MM * scale
                painter.setPen(QPen(QColor(37, 99, 235, 90), 1, Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(page.adjusted(margin, margin, -margin, -margin))
        else:
            painter.setPen(QColor("#ADB5BD"))
            painter.drawText(page, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, "Önizleme için\nbir görsel seçin")

        painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
        painter.drawText(QRectF(0, self.height() - caption_height, self.width(), caption_height),
                         Qt.AlignmentFlag.AlignCenter, self.caption)
        painter.end()
