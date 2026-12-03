"""Uygulama simgeleri kodla çizilir; ikili görsel dosyası gerekmez."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

ACCENT = "#2563EB"
PAUSED = "#8E8E93"


def _clipboard_pixmap(size: int, body: QColor, detail: QColor, paused: bool, mask: bool) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size / 32.0
    board = QRectF(6 * s, 5 * s, 20 * s, 25 * s)
    clip = QRectF(11 * s, 2.5 * s, 10 * s, 5.5 * s)

    if mask:
        # macOS menü çubuğu "template" simgesi: tek renk, sistem rengi uygular.
        p.setPen(QPen(body, 2.2 * s))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(board, 3 * s, 3 * s)
        p.setBrush(body)
        p.drawRoundedRect(clip, 2 * s, 2 * s)
    else:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(body)
        p.drawRoundedRect(board, 3.5 * s, 3.5 * s)
        p.setBrush(detail)
        p.drawRoundedRect(clip, 2 * s, 2 * s)

    line_color = body if mask else detail
    if paused:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(line_color)
        p.drawRoundedRect(QRectF(11.5 * s, 13 * s, 3.2 * s, 11 * s), 1 * s, 1 * s)
        p.drawRoundedRect(QRectF(17.3 * s, 13 * s, 3.2 * s, 11 * s), 1 * s, 1 * s)
    else:
        pen = QPen(line_color, 2 * s)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        for i, width in enumerate((12, 9, 11)):
            y = (14 + i * 4.5) * s
            p.drawLine(QPointF(10 * s, y), QPointF((10 + width) * s, y))
    p.end()
    return pm


def app_icon(paused: bool = False, template: bool = False) -> QIcon:
    icon = QIcon()
    body = QColor("black") if template else QColor(PAUSED if paused else ACCENT)
    for size in (16, 20, 24, 32, 44, 64, 128, 256):
        icon.addPixmap(_clipboard_pixmap(size, body, QColor("white"), paused, template))
    if template:
        icon.setIsMask(True)
    return icon


def pin_path(rect: QRectF) -> QPainterPath:
    """Raptiye şekli (rect içine ortalanmış)."""
    s = min(rect.width(), rect.height()) / 16.0
    ox = rect.center().x() - 8 * s
    oy = rect.center().y() - 8 * s
    path = QPainterPath()
    path.moveTo(ox + 5 * s, oy + 1.5 * s)
    path.lineTo(ox + 11 * s, oy + 1.5 * s)
    path.lineTo(ox + 10 * s, oy + 3 * s)
    path.lineTo(ox + 10 * s, oy + 7 * s)
    path.lineTo(ox + 12.5 * s, oy + 9.5 * s)
    path.lineTo(ox + 3.5 * s, oy + 9.5 * s)
    path.lineTo(ox + 6 * s, oy + 7 * s)
    path.lineTo(ox + 6 * s, oy + 3 * s)
    path.closeSubpath()
    path.moveTo(ox + 7.4 * s, oy + 9.5 * s)
    path.addRect(QRectF(ox + 7.4 * s, oy + 9.5 * s, 1.2 * s, 5 * s))
    return path


def draw_pin(painter: QPainter, rect: QRectF, color: QColor, filled: bool) -> None:
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(color, 1.2))
    painter.setBrush(color if filled else Qt.BrushStyle.NoBrush)
    painter.drawPath(pin_path(rect))
    painter.restore()


def draw_cross(painter: QPainter, rect: QRectF, color: QColor) -> None:
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color, 1.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    r = rect.adjusted(rect.width() * 0.3, rect.height() * 0.3, -rect.width() * 0.3, -rect.height() * 0.3)
    painter.drawLine(r.topLeft(), r.bottomRight())
    painter.drawLine(r.topRight(), r.bottomLeft())
    painter.restore()
