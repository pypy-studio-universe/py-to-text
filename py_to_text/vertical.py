"""Vertical Chinese, Japanese and Korean, which Vision often misses.

Finds the columns, cuts them into characters and lays those out as ordinary horizontal lines, one line per
column, right to left. Vision reads that reliably.
"""
from __future__ import annotations

from statistics import median

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPainter

LANGUAGES = ("ja", "zh", "yue", "ko")
MAX_SIDE = 2400


def _runs(filled: list[bool]) -> list[tuple[int, int]]:
    """(start, end) of every stretch of True."""
    out, start = [], None
    for i, on in enumerate([*filled, False]):
        if on and start is None:
            start = i
        elif not on and start is not None:
            out.append((start, i))
            start = None
    return out


def _ink(img: QImage) -> tuple[bytes, int, int]:
    """One byte per pixel: 1 where the pixel differs from the background."""
    gray = img.convertToFormat(QImage.Format_Grayscale8)
    w, h, stride = gray.width(), gray.height(), gray.bytesPerLine()
    data = bytes(gray.constBits())
    corners = sorted(gray.pixelColor(x, y).lightness() for x in (0, w - 1) for y in (0, h - 1))
    back = corners[1]
    table = bytes(int(abs(v - back) > 70) for v in range(256))
    return b"".join(data[y * stride:y * stride + w] for y in range(h)).translate(table), w, h


def cells(img: QImage) -> list[list[QRect]]:
    """Character boxes, column by column from the right. Empty if this does not look like vertical text."""
    ink, w, h = _ink(img)
    columns = _runs([1 in ink[x::w] for x in range(w)])
    if not columns:
        return []
    usual = median(b - a for a, b in columns)
    columns = [(a, b) for a, b in columns if b - a >= 0.55 * usual]      # small reading aids beside the text
    out = []
    for a, b in reversed(columns):
        width = b - a
        boxes: list[list[int]] = []
        for top, bottom in _runs([1 in ink[y * w + a:y * w + b] for y in range(h)]):
            if boxes and bottom - boxes[-1][0] <= 1.12 * width:          # parts of one character, such as 二
                boxes[-1][1] = bottom
            else:
                boxes.append([top, bottom])
        if any(bottom - top > 1.8 * width for top, bottom in boxes):     # touching shapes: not separate characters
            return []
        out.append([QRect(a, top, width, bottom - top) for top, bottom in boxes])
    return out if max(map(len, out)) >= 2 else []


def to_horizontal(img: QImage) -> QImage | None:
    """The same characters as horizontal lines, or None if no columns were found."""
    if max(img.width(), img.height()) > MAX_SIDE:
        img = img.scaled(MAX_SIDE, MAX_SIDE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    columns = cells(img)
    if not columns:
        return None
    size = max(max(r.width(), r.height()) for col in columns for r in col)
    step, line = round(size * 1.08), round(size * 1.9)
    out = QImage(step * max(map(len, columns)) + 2 * size, line * len(columns) + size, QImage.Format_RGB32)
    out.fill(img.pixelColor(0, 0))
    p = QPainter(out)
    for row, col in enumerate(columns):
        for i, r in enumerate(col):
            p.drawImage(size + i * step + (step - r.width()) // 2,
                        size // 2 + row * line + (size - r.height()) // 2, img, r.x(), r.y(), r.width(), r.height())
    p.end()
    return out
