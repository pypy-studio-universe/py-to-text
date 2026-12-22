"""Vector icons painted in code (24×24 design grid), so PyToText ships no image assets."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

ACCENT = "#4F7CFF"


def _pen(color, w=1.8):
    pen = QPen(QColor(color), w)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def paint_icon(p: QPainter, name: str, color: str) -> None:  # noqa: C901 - a big switch is clearest
    c = QColor(color)
    p.setPen(_pen(c))
    p.setBrush(Qt.NoBrush)
    if name == "select":
        path = QPainterPath(QPointF(6, 4))
        for x, y in [(6, 19), (10, 15), (13, 21), (15.5, 20), (12.5, 14), (18, 14)]:
            path.lineTo(x, y)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "text":
        f = QFont("Helvetica Neue", 17, QFont.Bold)
        p.setFont(f)
        p.drawText(QRectF(0, 0, 24, 24), Qt.AlignCenter, "A")
    elif name == "undo":
        path = QPainterPath(QPointF(19, 18))
        path.cubicTo(19, 10, 13, 8, 6, 9)
        p.drawPath(path)
        p.drawPolyline(QPolygonF([QPointF(9, 5), QPointF(5.5, 9), QPointF(9, 13)]))
    elif name == "copy":
        p.drawRoundedRect(QRectF(8, 8, 12, 13), 2, 2)
        p.drawPolyline(QPolygonF([QPointF(5, 16), QPointF(4, 16), QPointF(4, 4), QPointF(15, 4), QPointF(15, 5)]))
    elif name == "alert":
        p.drawPolygon(QPolygonF([QPointF(12, 4), QPointF(21, 19.5), QPointF(3, 19.5)]))
        p.drawLine(QPointF(12, 10), QPointF(12, 14))
        p.drawPoint(QPointF(12, 16.8))
    elif name == "close":
        p.drawLine(QPointF(7, 7), QPointF(17, 17))
        p.drawLine(QPointF(17, 7), QPointF(7, 17))
    elif name == "edit":
        p.drawPolygon(QPolygonF([QPointF(15.5, 4.5), QPointF(19.5, 8.5), QPointF(9, 19), QPointF(4.5, 19.5),
                                 QPointF(5, 15)]))
    elif name == "settings":
        for y, x in ((7, 8), (12, 15), (17, 10)):
            p.drawLine(QPointF(4, y), QPointF(20, y))
            p.setBrush(QColor("#2A2A2E"))
            p.drawEllipse(QPointF(x, y), 2.2, 2.2)
            p.setBrush(Qt.NoBrush)
    elif name == "check":
        p.setPen(_pen(c, 2.6))
        p.drawPolyline(QPolygonF([QPointF(5, 12.5), QPointF(10, 17.5), QPointF(19, 7)]))
    elif name == "folder":
        path = QPainterPath(QPointF(3, 7))
        for x, y in [(3, 19), (21, 19), (21, 9), (12, 9), (10, 6), (3, 6)]:
            path.lineTo(x, y)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "stop":
        p.setBrush(c)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(6, 6, 12, 12), 2.5, 2.5)
    elif name == "speaker":
        p.drawPolygon(QPolygonF([QPointF(4, 9.5), QPointF(7.5, 9.5), QPointF(12, 5.5), QPointF(12, 18.5),
                                 QPointF(7.5, 14.5), QPointF(4, 14.5)]))
        p.drawArc(QRectF(11, 8, 7, 8), -60 * 16, 120 * 16)
        p.drawArc(QRectF(11, 5, 11, 14), -60 * 16, 120 * 16)
    elif name == "link":
        p.save()
        p.translate(12, 12)
        p.rotate(-45)
        p.drawRoundedRect(QRectF(-10, -3.5, 11, 7), 3.5, 3.5)
        p.drawRoundedRect(QRectF(-1, -3.5, 11, 7), 3.5, 3.5)
        p.restore()
    elif name == "stack":
        p.drawRoundedRect(QRectF(4, 12, 16, 8), 2, 2)
        p.drawLine(QPointF(6, 8.5), QPointF(18, 8.5))
        p.drawLine(QPointF(8, 5), QPointF(16, 5))
    elif name == "keyboard":
        p.drawRoundedRect(QRectF(3, 6, 18, 12), 2, 2)
        for x in (7, 12, 17):
            p.drawPoint(QPointF(x, 10))
        p.drawLine(QPointF(8, 14), QPointF(16, 14))
    elif name == "info":
        p.drawEllipse(QRectF(4, 4, 16, 16))
        p.drawLine(QPointF(12, 11.5), QPointF(12, 16))
        p.drawPoint(QPointF(12, 8))
    else:
        p.drawEllipse(QRectF(5, 5, 14, 14))


@lru_cache(maxsize=512)
def pixmap(name: str, color: str = "#ECECEF", size: int = 20, dpr: float = 2.0) -> QPixmap:
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.scale(size * dpr / 24.0, size * dpr / 24.0)
    paint_icon(p, name, color)
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name: str, color: str = "#ECECEF", size: int = 20) -> QIcon:
    return QIcon(pixmap(name, color, size))


def tray_icon() -> QIcon:
    """Menu-bar icon: the PyToText mark as a template image (follows the light/dark menu bar)."""
    from . import logo
    ic = QIcon(logo.mark_pixmap(18, "#000000", 2.0))
    ic.addPixmap(logo.mark_pixmap(18, "#000000", 1.0))
    ic.setIsMask(True)
    return ic


def app_icon_pixmap(size: int = 512) -> QPixmap:
    """PyToText's app icon: the line mark (vignette corners around a T) on a white squircle."""
    from . import logo
    return QPixmap.fromImage(logo.app_icon_image(size))
