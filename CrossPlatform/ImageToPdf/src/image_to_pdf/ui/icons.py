"""Uygulama ve araç çubuğu simgeleri kodla çizilir; ikili görsel dosyası gerekmez."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

ACCENT = "#2563EB"
PDF_RED = "#E5322D"


def _canvas(size: int) -> tuple[QPixmap, QPainter]:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    return pm, p


def _app_pixmap(size: int) -> QPixmap:
    pm, p = _canvas(size)
    s = size / 32.0
    # Kağıt ve kıvrık köşe
    page = QPainterPath()
    page.moveTo(6 * s, 2 * s)
    page.lineTo(20 * s, 2 * s)
    page.lineTo(27 * s, 9 * s)
    page.lineTo(27 * s, 28 * s)
    page.quadTo(27 * s, 30 * s, 25 * s, 30 * s)
    page.lineTo(8 * s, 30 * s)
    page.quadTo(6 * s, 30 * s, 6 * s, 28 * s)
    page.closeSubpath()
    p.setPen(QPen(QColor("#C9CDD4"), max(1.0, 0.8 * s)))
    p.setBrush(QColor("white"))
    p.drawPath(page)
    fold = QPolygonF([QPointF(20 * s, 2 * s), QPointF(20 * s, 9 * s), QPointF(27 * s, 9 * s)])
    p.setBrush(QColor("#DDE1E7"))
    p.drawPolygon(fold)

    # Fotoğraf: gökyüzü, güneş, dağlar
    photo = QRectF(9 * s, 10 * s, 15 * s, 10 * s)
    clip = QPainterPath()
    clip.addRoundedRect(photo, 1.5 * s, 1.5 * s)
    p.save()
    p.setClipPath(clip)
    p.fillRect(photo, QColor("#7CC4FA"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#FFD43B"))
    p.drawEllipse(QPointF(20.5 * s, 13 * s), 1.8 * s, 1.8 * s)
    p.setBrush(QColor("#2F9E44"))
    p.drawPolygon(QPolygonF([QPointF(8 * s, 21 * s), QPointF(14 * s, 13.5 * s), QPointF(20 * s, 21 * s)]))
    p.setBrush(QColor("#37B24D"))
    p.drawPolygon(QPolygonF([QPointF(14 * s, 21 * s), QPointF(19.5 * s, 15.5 * s), QPointF(25 * s, 21 * s)]))
    p.restore()

    # PDF şeridi
    band = QRectF(3 * s, 21.5 * s, 18 * s, 7.5 * s)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(PDF_RED))
    p.drawRoundedRect(band, 1.6 * s, 1.6 * s)
    if size >= 20:
        font = QFont()
        font.setBold(True)
        font.setPixelSize(max(1, round(5.6 * s)))
        p.setFont(font)
        p.setPen(QColor("white"))
        p.drawText(band, Qt.AlignmentFlag.AlignCenter, "PDF")
    p.end()
    return pm


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 20, 24, 32, 48, 64, 128, 256, 512):
        icon.addPixmap(_app_pixmap(size))
    return icon


def app_pixmap(size: int) -> QPixmap:
    return _app_pixmap(size)


# --- Araç çubuğu simgeleri (tek renk, temaya göre yeniden çizilir) ---

def _pen(color: QColor, s: float) -> QPen:
    pen = QPen(color, 1.7 * s)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _draw_add(p: QPainter, s: float, color: QColor) -> None:
    p.setPen(_pen(color, s))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(2.5 * s, 3.5 * s, 13 * s, 11 * s), 2 * s, 2 * s)
    p.drawLine(QPointF(4.5 * s, 12 * s), QPointF(8 * s, 8.5 * s))
    p.drawLine(QPointF(8 * s, 8.5 * s), QPointF(10.5 * s, 11 * s))
    p.setBrush(color)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QPointF(17 * s, 16 * s), 5 * s, 5 * s)
    p.setPen(_pen(QColor("white"), s))
    p.drawLine(QPointF(17 * s, 13.5 * s), QPointF(17 * s, 18.5 * s))
    p.drawLine(QPointF(14.5 * s, 16 * s), QPointF(19.5 * s, 16 * s))


def _draw_remove(p: QPainter, s: float, color: QColor) -> None:
    p.setPen(_pen(color, s))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(QPointF(4 * s, 6 * s), QPointF(18 * s, 6 * s))
    p.drawLine(QPointF(9 * s, 6 * s), QPointF(9.5 * s, 3.5 * s))
    p.drawLine(QPointF(9.5 * s, 3.5 * s), QPointF(12.5 * s, 3.5 * s))
    p.drawLine(QPointF(12.5 * s, 3.5 * s), QPointF(13 * s, 6 * s))
    path = QPainterPath()
    path.moveTo(5.5 * s, 6 * s)
    path.lineTo(6.5 * s, 18.5 * s)
    path.lineTo(15.5 * s, 18.5 * s)
    path.lineTo(16.5 * s, 6 * s)
    p.drawPath(path)
    p.drawLine(QPointF(9.3 * s, 9 * s), QPointF(9.5 * s, 15.5 * s))
    p.drawLine(QPointF(12.7 * s, 9 * s), QPointF(12.5 * s, 15.5 * s))


def _draw_clear(p: QPainter, s: float, color: QColor) -> None:
    p.setPen(_pen(color, s))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for i in range(3):
        y = (5 + i * 5) * s
        p.drawLine(QPointF(3 * s, y), QPointF((11 if i else 13) * s, y))
    p.drawLine(QPointF(14 * s, 11 * s), QPointF(20 * s, 17 * s))
    p.drawLine(QPointF(20 * s, 11 * s), QPointF(14 * s, 17 * s))


def _draw_rotate(p: QPainter, s: float, color: QColor, clockwise: bool) -> None:
    p.save()
    if not clockwise:  # aynala
        p.translate(22 * s, 0)
        p.scale(-1, 1)
    p.setPen(_pen(color, s))
    p.setBrush(Qt.BrushStyle.NoBrush)
    rect = QRectF(4 * s, 4 * s, 14 * s, 14 * s)
    p.drawArc(rect, 100 * 16, 260 * 16)
    # ok ucu, yayın 100° ucunda (sol üst)
    cx, cy, r = 11 * s, 11 * s, 7 * s
    angle = math.radians(100)
    tip = QPointF(cx + r * math.cos(angle), cy - r * math.sin(angle))
    p.setBrush(color)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPolygon(QPolygonF([tip + QPointF(4 * s, 0), tip + QPointF(-0.5 * s, -3.5 * s),
                             tip + QPointF(-0.5 * s, 3.5 * s)]))
    p.restore()


def _draw_arrow(p: QPainter, s: float, color: QColor, up: bool) -> None:
    p.save()
    if not up:
        p.translate(0, 22 * s)
        p.scale(1, -1)
    p.setPen(_pen(color, s))
    p.drawLine(QPointF(11 * s, 4 * s), QPointF(11 * s, 18 * s))
    p.drawLine(QPointF(11 * s, 4 * s), QPointF(5.5 * s, 9.5 * s))
    p.drawLine(QPointF(11 * s, 4 * s), QPointF(16.5 * s, 9.5 * s))
    p.restore()


def _draw_sort(p: QPainter, s: float, color: QColor) -> None:
    p.setPen(_pen(color, s))
    p.drawLine(QPointF(6 * s, 4 * s), QPointF(6 * s, 18 * s))
    p.drawLine(QPointF(6 * s, 18 * s), QPointF(3 * s, 15 * s))
    p.drawLine(QPointF(6 * s, 18 * s), QPointF(9 * s, 15 * s))
    for i, width in enumerate((4, 6, 8)):
        y = (6 + i * 5) * s
        p.drawLine(QPointF(12 * s, y), QPointF((12 + width) * s, y))


def _draw_pdf(p: QPainter, s: float, color: QColor) -> None:
    p.setPen(_pen(color, s))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(13 * s, 2.5 * s)
    path.lineTo(5 * s, 2.5 * s)
    path.lineTo(5 * s, 19.5 * s)
    path.lineTo(17 * s, 19.5 * s)
    path.lineTo(17 * s, 6.5 * s)
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(11 * s, 9 * s), QPointF(11 * s, 15.5 * s))
    p.drawLine(QPointF(11 * s, 15.5 * s), QPointF(8 * s, 12.5 * s))
    p.drawLine(QPointF(11 * s, 15.5 * s), QPointF(14 * s, 12.5 * s))


_DRAWERS = {
    "add": _draw_add,
    "remove": _draw_remove,
    "clear": _draw_clear,
    "rotate_left": lambda p, s, c: _draw_rotate(p, s, c, clockwise=False),
    "rotate_right": lambda p, s, c: _draw_rotate(p, s, c, clockwise=True),
    "move_up": lambda p, s, c: _draw_arrow(p, s, c, up=True),
    "move_down": lambda p, s, c: _draw_arrow(p, s, c, up=False),
    "sort": _draw_sort,
    "pdf": _draw_pdf,
}

ICON_NAMES = tuple(_DRAWERS)


def tool_icon(name: str, color: QColor) -> QIcon:
    icon = QIcon()
    for size in (16, 22, 32, 44, 64):
        pm, p = _canvas(size)
        _DRAWERS[name](p, size / 22.0, color)
        p.end()
        icon.addPixmap(pm)
        disabled = QColor(color)
        disabled.setAlphaF(0.35)
        pm, p = _canvas(size)
        _DRAWERS[name](p, size / 22.0, disabled)
        p.end()
        icon.addPixmap(pm, QIcon.Mode.Disabled)
    return icon
