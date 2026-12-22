"""PyToText's logo, drawn from geometry so every size stays crisp.

The mark shares PyShot's line style: parallel monoline strokes with round caps. The same four
"vignette" corners frame the selection, here around a T built from lines of text.
Smaller sizes use fewer, bolder lines.
"""
from __future__ import annotations

INK = "#111111"
VIEW = 1000           # the mark is designed on a 1000 × 1000 grid, centred at (500, 500)

LEVELS = {
    #          corner lines, spacing, corner radius, arm end, lines in the T, their spacing, stroke
    "full":   dict(n=3, sp=38, r=120, arm=170, t=3, tsp=42, w=16),
    "medium": dict(n=2, sp=58, r=126, arm=168, t=2, tsp=62, w=27),
    "simple": dict(n=1, sp=0, r=136, arm=150, t=1, tsp=0, w=50),
}


def level_for(px: float) -> str:
    """Detail level for a mark drawn `px` device pixels wide."""
    return "full" if px >= 220 else "medium" if px >= 72 else "simple"


def _n(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def letter_t(cx: float, cy: float, half: float, n: int, sp: float) -> list[str]:
    """A T whose bar and stem are each `n` parallel lines, nested so the strokes never cross."""
    top, bottom, mid = cy - half, cy + half, (n - 1) / 2
    out = []
    for k in range(n - 1):                   # full-width lines of the bar
        y = top + k * sp
        out.append(f"M{_n(cx - half)},{_n(y)}L{_n(cx + half)},{_n(y)}")
    y = top + (n - 1) * sp                   # the last line of the bar turns down into the stem
    x0, x1 = cx - mid * sp, cx + mid * sp
    if n == 1:
        return [f"M{_n(cx - half)},{_n(y)}L{_n(cx + half)},{_n(y)}", f"M{_n(cx)},{_n(y)}L{_n(cx)},{_n(bottom)}"]
    r = sp / 2
    out.append(f"M{_n(cx - half)},{_n(y)}L{_n(x0 - r)},{_n(y)}A{_n(r)},{_n(r)} 0 0 1 {_n(x0)},{_n(y + r)}"
               f"L{_n(x0)},{_n(bottom)}")
    out.append(f"M{_n(cx + half)},{_n(y)}L{_n(x1 + r)},{_n(y)}A{_n(r)},{_n(r)} 0 0 0 {_n(x1)},{_n(y + r)}"
               f"L{_n(x1)},{_n(bottom)}")
    for k in range(1, n - 1):
        x = x0 + k * sp
        out.append(f"M{_n(x)},{_n(y + r)}L{_n(x)},{_n(bottom)}")
    return out


def vignette_corners(cx, cy, half, r, n, sp, arm):
    """Four corners; every line runs along the sides and scoops inward at the corner."""
    out = []
    for k in range(n):
        h, rk = half - k * sp, r - k * sp
        c = half - r
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            p0 = (cx + sx * arm, cy + sy * h)
            p1 = (cx + sx * c, cy + sy * h)
            p2 = (cx + sx * h, cy + sy * c)
            p3 = (cx + sx * h, cy + sy * arm)
            sweep = 1 if sx * sy > 0 else 0
            out.append(f"M{_n(p0[0])},{_n(p0[1])}L{_n(p1[0])},{_n(p1[1])}"
                       f"A{_n(rk)},{_n(rk)} 0 0 {sweep} {_n(p2[0])},{_n(p2[1])}L{_n(p3[0])},{_n(p3[1])}")
    return out


def mark_paths(level: str = "full") -> tuple[list[str], float]:
    g = LEVELS[level]
    paths = vignette_corners(500, 500, 380, g["r"], g["n"], g["sp"], g["arm"])
    paths += letter_t(500, 500, 190, g["t"], g["tsp"])
    return paths, g["w"]


def stroke_group(paths, width, color=INK) -> str:
    return (f'<g fill="none" stroke="{color}" stroke-width="{_n(width)}" stroke-linecap="round" '
            f'stroke-linejoin="round">' + "".join(f'<path d="{d}"/>' for d in paths) + "</g>")


def mark_svg(color: str = INK, level: str = "full", background: str | None = None) -> str:
    paths, width = mark_paths(level)
    bg = f'<rect width="{VIEW}" height="{VIEW}" fill="{background}"/>' if background else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {VIEW} {VIEW}" width="{VIEW}" height="{VIEW}">'
            f'{bg}{stroke_group(paths, width, color)}</svg>')


# ---------------------------------------------------------------- rendering (Qt)

def render_svg(svg: str, width: int, height: int | None = None):
    """Rasterise an SVG string into a transparent QImage."""
    from PySide6.QtCore import QByteArray, QRectF
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    height = height or width
    img = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, width, height))
    p.end()
    return img


def mark_pixmap(size: int, color: str = INK, dpr: float = 2.0):
    """The mark as a QPixmap of `size` points, sharp at the given device pixel ratio."""
    from PySide6.QtGui import QPixmap
    px = int(round(size * dpr))
    pm = QPixmap.fromImage(render_svg(mark_svg(color, level_for(px)), px))
    pm.setDevicePixelRatio(dpr)
    return pm


def app_icon_image(size: int = 1024):
    """macOS app icon: white squircle with a soft shadow and the black mark."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen

    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 1024.0
    body = QRectF(100 * s, 100 * s, 824 * s, 824 * s)
    radius = 185 * s
    if size >= 64:                       # soft drop shadow, as on every macOS app icon
        p.setPen(Qt.NoPen)
        steps = 14
        for i in range(steps, 0, -1):
            grow = i * 2.0 * s
            p.setBrush(QColor(0, 0, 0, int(3 + 0.8 * (steps - i))))
            p.drawRoundedRect(body.adjusted(-grow, -grow + 12 * s, grow, grow + 12 * s), radius + grow, radius + grow)
    path = QPainterPath()
    path.addRoundedRect(body, radius, radius)
    grad = QLinearGradient(QPointF(0, body.top()), QPointF(0, body.bottom()))
    grad.setColorAt(0, QColor("#FFFFFF"))
    grad.setColorAt(1, QColor("#F2F2F4"))
    p.fillPath(path, grad)
    p.setPen(QPen(QColor(0, 0, 0, 36), max(1.0, 2 * s)))
    p.drawPath(path)
    inner = int(round(824 * s * 0.80))
    mark = render_svg(mark_svg(INK, level_for(inner)), inner)
    off = (size - inner) / 2
    p.drawImage(QPointF(off, off), mark)
    p.end()
    return img
