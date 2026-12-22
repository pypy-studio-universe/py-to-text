"""Render PyToText's demo video (1920×1080, 30 fps, with sound).

    .venv/bin/pip install numpy                     # used only here; ffmpeg is needed too
    python scripts/make_demo.py [out.mp4]           # default: media/py-to-text-demo.mp4
    python scripts/make_demo.py --stills DIR t1 t2  # single frames as PNG, for review

Everything is drawn in code, in the style of PyShot's intro. The selector, the text card and the collected-text
window are the real PyToText widgets, and the text on the cards is what PyToText really recognised in the picture.
The other windows and their content are made up. Nothing goes online.
"""
from __future__ import annotations

import math
import os
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "2")          # widgets render at Retina resolution
os.environ.setdefault("QT_FONT_DPI", "72")             # points are pixels, as on a Mac
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, QRectF, QSettings, Qt  # noqa: E402
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter,  # noqa: E402
                           QPainterPath, QPen, QPolygonF, QRadialGradient, QTransform)
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])
_TMP = tempfile.TemporaryDirectory()
QSettings.setDefaultFormat(QSettings.IniFormat)        # never touch the user's real settings
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, _TMP.name)

import make_logo  # noqa: E402
from py_to_text import logo, macos, ocr  # noqa: E402
from py_to_text.additive import AdditiveClipboard  # noqa: E402
from py_to_text.card import TextCard  # noqa: E402
from py_to_text.selector import SelectionSession, SelectorWindow  # noqa: E402
from py_to_text.text_window import CollectedWindow  # noqa: E402

W, H, FPS = 1920, 1080, 30
UI = 1.5                             # the app's own windows are shown larger than life, to be readable
WORKERS = 6                          # the frames are rendered by this many processes
HINTS = QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform

INK = QColor("#111111")
PAPER = QColor("#FBFBFA")
GRAY = QColor("#6E6E73")


# ---------------------------------------------------------------- helpers

def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def prog(t, a, b):
    return clamp((t - a) / (b - a)) if b > a else float(t >= a)


def ease_out(x):
    return 1 - (1 - x) ** 3


def ease_io(x):
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def ease_back(x, s=1.5):
    return 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2


def lerp(a, b, x):
    return a + (b - a) * x


def lerp_pt(a, b, x):
    return QPointF(lerp(a.x(), b.x(), x), lerp(a.y(), b.y(), x))


def font(px, style="Demi Bold"):
    f = QFont("Avenir Next")
    f.setStyleName(style)
    f.setPixelSize(int(px))
    return f


def text_w(f, s):
    return QFontMetricsF(f).horizontalAdvance(s)


def sf_image(name, px, color=INK):
    png = macos.sf_symbol_png(name, (color.red(), color.green(), color.blue(), 255), px * 0.8, px, 2)
    img = QImage()
    if png:
        img.loadFromData(png)
    return img


def shadow(p: QPainter, rect: QRectF, radius, strength=1.0, dy=10):
    """Soft drop shadow made of stacked translucent rounded rects."""
    p.save()
    p.setPen(Qt.NoPen)
    for i in range(12, 0, -1):
        g = i * 2.2
        p.setBrush(QColor(0, 0, 0, int((2 + 0.9 * (12 - i)) * strength)))
        p.drawRoundedRect(rect.adjusted(-g, -g + dy, g, g + dy), radius + g, radius + g)
    p.restore()


def draw_image(p: QPainter, img: QImage, rect: QRectF, opacity=1.0):
    if opacity <= 0.001 or img.isNull():
        return
    p.save()
    p.setOpacity(p.opacity() * opacity)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.drawImage(rect, img)
    p.restore()


# ---------------------------------------------------------------- logo as polylines (for the draw-on animation)

def svg_polylines(d: str, steps=28):
    """The logo's paths only use M, L, A (circular, no rotation) and Z: turn them into point lists."""
    tok = re.findall(r"[MLAZ]|-?\d+(?:\.\d+)?", d)
    out, cur, start, i = [], [], None, 0
    while i < len(tok):
        c = tok[i]
        if c == "M":
            if cur:
                out.append(cur)
            start = (float(tok[i + 1]), float(tok[i + 2]))
            cur = [start]
            i += 3
        elif c == "L":
            cur.append((float(tok[i + 1]), float(tok[i + 2])))
            i += 3
        elif c == "A":
            r = float(tok[i + 1])
            large, sweep = int(float(tok[i + 4])), int(float(tok[i + 5]))
            x2, y2 = float(tok[i + 6]), float(tok[i + 7])
            x1, y1 = cur[-1]
            dx2, dy2 = (x1 - x2) / 2, (y1 - y2) / 2
            r = max(r, math.hypot(dx2, dy2))
            den = dx2 * dx2 + dy2 * dy2
            sq = max(0.0, (r * r - den) / den) if den else 0.0
            coef = math.sqrt(sq) * (-1 if large == sweep else 1)
            cx, cy = coef * dy2 + (x1 + x2) / 2, -coef * dx2 + (y1 + y2) / 2
            a1 = math.atan2(y1 - cy, x1 - cx)
            da = math.atan2(y2 - cy, x2 - cx) - a1
            if sweep and da < 0:
                da += 2 * math.pi
            if not sweep and da > 0:
                da -= 2 * math.pi
            n = max(4, int(abs(da) / (math.pi / 2) * steps))
            cur += [(cx + r * math.cos(a1 + da * k / n), cy + r * math.sin(a1 + da * k / n)) for k in range(1, n + 1)]
            i += 8
        elif c == "Z":
            cur.append(start)
            i += 1
        else:
            i += 1
    if cur:
        out.append(cur)
    return out


class Stroke:
    def __init__(self, pts):
        self.pts = pts
        self.cum = [0.0]
        for a, b in zip(pts, pts[1:]):
            self.cum.append(self.cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        self.length = self.cum[-1]

    def path(self, frac: float) -> QPainterPath | None:
        if frac <= 0:
            return None
        target = self.length * min(1.0, frac)
        p = QPainterPath(QPointF(*self.pts[0]))
        for k in range(1, len(self.pts)):
            if self.cum[k] >= target:
                a, b = self.pts[k - 1], self.pts[k]
                seg = self.cum[k] - self.cum[k - 1]
                x = (target - self.cum[k - 1]) / seg if seg else 1
                p.lineTo(lerp(a[0], b[0], x), lerp(a[1], b[1], x))
                return p
            p.lineTo(*self.pts[k])
        return p


class Logo:
    def __init__(self):
        g = logo.LEVELS["full"]
        paths, self.width = logo.mark_paths("full")
        n_corner = 4 * g["n"]
        self.corners = [Stroke(pl) for d in paths[:n_corner] for pl in svg_polylines(d)]
        self.corner_line = [k // 4 for k in range(n_corner)]          # which of the 3 parallel lines
        self.letter = [Stroke(pl) for d in paths[n_corner:] for pl in svg_polylines(d)]
        f = make_logo.word_font(60)
        glyphs = [make_logo.glyph(ch, f) for ch in make_logo.WORD]
        gap = 0.34 * f.pixelSize()
        total = sum(a for _, a in glyphs) + gap * (len(glyphs) - 1)
        self.letters = []
        s = -total / 2
        for gl, adv in glyphs:
            theta = (s + adv / 2) / 566
            t = QTransform()
            t.translate(500 + 566 * math.sin(theta), 500 + 566 * math.cos(theta))
            t.rotate(-math.degrees(theta))
            t.translate(-adv / 2, 0)
            self.letters.append((t.map(gl), theta))
            s += adv + gap

    def draw(self, p: QPainter, center: QPointF, scale: float, t: float, color=INK, start=0.0, speed=1.0,
             word=True):
        """Draw the logo `t` seconds into its animation (lines draw on, then the name rises in)."""
        tt = (t - start) * speed
        p.save()
        p.translate(center)
        p.scale(scale, scale)
        p.translate(-500, -500)
        pen = QPen(color, self.width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        for st, k in zip(self.corners, self.corner_line):
            path = st.path(ease_io(prog(tt, 0.25 + 0.14 * k, 1.35 + 0.14 * k)))
            if path is not None:
                p.drawPath(path)
        for i, st in enumerate(self.letter):
            path = st.path(ease_io(prog(tt, 0.55 + 0.16 * i, 1.55 + 0.16 * i)))
            if path is not None:
                p.drawPath(path)
        if word:
            p.setPen(Qt.NoPen)
            for j, (gl, theta) in enumerate(self.letters):
                a = ease_out(prog(tt, 1.85 + 0.08 * j, 2.35 + 0.08 * j))
                if a <= 0:
                    continue
                p.save()
                p.setOpacity(a)
                rise = (1 - a) * 26
                p.translate(math.sin(theta) * rise, math.cos(theta) * rise)   # start further out, settle in
                p.setBrush(color)
                p.drawPath(gl)
                p.restore()
        p.restore()


# ---------------------------------------------------------------- desktop, pointer, captions

def wallpaper(p: QPainter, w, h):
    g = QLinearGradient(0, 0, w, h)
    g.setColorAt(0, QColor("#D9E4FF"))
    g.setColorAt(0.55, QColor("#E8E0FF"))
    g.setColorAt(1, QColor("#FFE2D4"))
    p.fillRect(QRectF(0, 0, w, h), g)
    for cx, cy, r, col in ((0.16, 0.22, 0.48, "#8FB0FF"), (0.88, 0.82, 0.55, "#FFAE96"),
                           (0.72, 0.12, 0.36, "#C6A4FF"), (0.30, 0.95, 0.40, "#A8E0FF")):
        rg = QRadialGradient(QPointF(cx * w, cy * h), r * w)
        c = QColor(col)
        c.setAlpha(170)
        rg.setColorAt(0, c)
        c2 = QColor(col)
        c2.setAlpha(0)
        rg.setColorAt(1, c2)
        p.fillRect(QRectF(0, 0, w, h), rg)


def menubar(p: QPainter, mark: QImage, app="Finder"):
    p.save()
    p.fillRect(QRectF(0, 0, W, 34), QColor(255, 255, 255, 150))
    p.fillRect(QRectF(0, 34, W, 1), QColor(0, 0, 0, 22))
    p.setPen(QColor("#1D1D1F"))
    p.setFont(font(16))
    p.drawText(QPointF(22, 23), app)
    p.setFont(font(16, "Medium"))
    x = 22 + text_w(font(16), app) + 26
    for m in ("File", "Edit", "View", "Window", "Help"):
        p.drawText(QPointF(x, 23), m)
        x += text_w(font(16, "Medium"), m) + 24
    clock = "Tue Dec 22  9:41 AM"
    cw = text_w(font(16, "Medium"), clock)
    p.drawText(QPointF(W - 22 - cw, 23), clock)
    x = W - 22 - cw - 18
    x -= 24
    draw_image(p, mark, QRectF(x, 6, 22, 22))
    p.restore()


def cursor(p: QPainter, pos: QPointF, kind="arrow", press=0.0):
    p.save()
    p.translate(pos)
    p.setRenderHint(QPainter.Antialiasing)
    if kind == "cross":
        for col, w in ((QColor(255, 255, 255, 230), 4.0), (INK, 1.6)):
            p.setPen(QPen(col, w, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(-16, 0), QPointF(-5, 0))
            p.drawLine(QPointF(5, 0), QPointF(16, 0))
            p.drawLine(QPointF(0, -16), QPointF(0, -5))
            p.drawLine(QPointF(0, 5), QPointF(0, 16))
    else:
        s = 1.15 * (1 - 0.12 * press)
        p.scale(s, s)
        poly = QPolygonF([QPointF(*xy) for xy in ((0, 0), (0, 25), (6.2, 19.4), (10.4, 29), (14.6, 27.2),
                                                  (10.6, 18), (18.4, 18))])
        p.setPen(QPen(QColor("white"), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(INK)
        p.drawPolygon(poly)
    p.restore()


def click_ring(p: QPainter, pos: QPointF, x: float, color=INK):
    if not 0 < x < 1:
        return
    p.save()
    p.setPen(QPen(QColor(color.red(), color.green(), color.blue(), int(200 * (1 - x))), 3))
    p.setBrush(Qt.NoBrush)
    r = 10 + 26 * ease_out(x)
    p.drawEllipse(pos, r, r)
    p.restore()


def caption(p: QPainter, t, start, end, text, keys=None, y=1000):
    a = ease_out(prog(t, start, start + 0.35)) * (1 - prog(t, end - 0.25, end))
    if a <= 0:
        return
    f = font(30)
    kf = font(24)
    tw = text_w(f, text)
    kw = (text_w(kf, keys) + 28) if keys else 0
    w = tw + 64 + (kw + 18 if keys else 0)
    r = QRectF(W / 2 - w / 2, y - 34 + (1 - a) * 18, w, 68)
    p.save()
    p.setOpacity(a)
    shadow(p, r, 34, 0.8, 8)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(17, 17, 17, 235))
    p.drawRoundedRect(r, 34, 34)
    p.setPen(QColor("white"))
    p.setFont(f)
    p.drawText(QRectF(r.left() + 32, r.top(), tw + 4, r.height()), Qt.AlignVCenter, text)
    if keys:
        kr = QRectF(r.left() + 32 + tw + 18, r.top() + 15, kw, 38)
        p.setPen(QPen(QColor(255, 255, 255, 90), 1.5))
        p.setBrush(QColor(255, 255, 255, 30))
        p.drawRoundedRect(kr, 10, 10)
        p.setPen(QColor("white"))
        p.setFont(kf)
        p.drawText(kr, Qt.AlignCenter, keys)
    p.restore()


def keycap(p, r: QRectF, label, down=0.0, px=88):
    depth = 12
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(INK)
    p.drawRoundedRect(r.translated(0, depth), 30, 30)
    top = r.translated(0, depth * down)
    p.setPen(QPen(INK, 3.2))
    p.setBrush(QColor("white"))
    p.drawRoundedRect(top, 30, 30)
    p.setPen(QPen(QColor(17, 17, 17, 50), 1.4))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(top.adjusted(12, 12, -12, -12), 20, 20)
    p.setPen(INK)
    p.setFont(font(px))
    p.drawText(top, Qt.AlignCenter, label)
    p.restore()


def path_point(keys, s) -> QPointF:
    """Eased position on [(time, x, y)]."""
    for (t0, x0, y0), (t1, x1, y1) in zip(keys, keys[1:]):
        if s < t1:
            return lerp_pt(QPointF(x0, y0), QPointF(x1, y1), ease_io(prog(s, t0, t1)))
    return QPointF(*keys[-1][1:])


def window(p: QPainter, r: QRectF, title: str, body="#FFFFFF", bar="#F6F6F8", ink="#3A3A3C") -> QRectF:
    """A made-up app window. Returns the area below its title bar."""
    shadow(p, r, 14, 1.4, 18)
    path = QPainterPath()
    path.addRoundedRect(r, 14, 14)
    p.fillPath(path, QColor(body))
    p.save()
    p.setClipPath(path)
    p.fillRect(QRectF(r.x(), r.y(), r.width(), 48), QColor(bar))
    p.restore()
    p.setPen(Qt.NoPen)
    for i, col in enumerate(("#FF5F57", "#FEBC2E", "#28C840")):
        p.setBrush(QColor(col))
        p.drawEllipse(QPointF(r.x() + 24 + 22 * i, r.y() + 24), 7, 7)
    p.setPen(QColor(ink))
    p.setFont(font(16))
    p.drawText(QRectF(r.x(), r.y(), r.width(), 48), Qt.AlignCenter, title)
    return r.adjusted(0, 48, 0, 0)


def text(p, x, y, s, px, color=INK, style="Medium"):
    p.setPen(QColor(color))
    p.setFont(font(px, style))
    p.drawText(QPointF(x, y), s)


# ---------------------------------------------------------------- what is on the screen in each scene

def desk_video(p):
    r = window(p, QRectF(410, 120, 1100, 720), "Team update.mp4", "#15161B", "#24252B", "#C9CAD3")
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0, QColor("#23264A"))
    g.setColorAt(1, QColor("#3B2C5E"))
    p.fillRect(QRectF(r.x(), r.y(), r.width(), 590), g)
    text(p, 530, 290, "Launch day checklist", 58, "#FFFFFF", "Demi Bold")
    for i, s in enumerate(("Freeze the code on Monday", "Test on every device", "Tell the whole team")):
        text(p, 530, 400 + 82 * i, f"{i + 1}. {s}", 42, "#E6E4FF")
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 60))
    p.drawRoundedRect(QRectF(500, 794, 850, 8), 4, 4)
    p.setBrush(QColor("#FFFFFF"))
    p.drawRoundedRect(QRectF(500, 794, 380, 8), 4, 4)
    p.drawEllipse(QPointF(880, 798), 9, 9)
    p.drawPolygon(QPolygonF([QPointF(448, 784), QPointF(448, 812), QPointF(472, 798)]))
    text(p, 1374, 805, "12:04 / 26:31", 19, "#C9CAD3")


PDF_LINES = ["A good tool stays out of the way. You", "press one key, select what you see, and",
             "carry on with your work. Nothing is up-", "loaded, and nothing is left to tidy up."]


def desk_pdf(p):
    r = window(p, QRectF(460, 100, 1000, 780), "Scanned article.pdf", "#D9DADF")
    page = QRectF(r.x() + 70, r.y() + 36, r.width() - 140, r.height() - 36)
    p.fillRect(page, QColor("#FFFEFA"))
    f = QFont("Georgia")
    f.setPixelSize(52)
    p.setFont(f)
    p.setPen(INK)
    p.drawText(QPointF(600, 286), "On quiet software")
    f.setPixelSize(37)
    p.setFont(f)
    for i, s in enumerate(PDF_LINES):
        p.drawText(QPointF(600, 390 + 62 * i), s)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#E7E5DE"))
    for i, w in enumerate((700, 720, 690, 420)):
        p.drawRoundedRect(QRectF(600, 670 + 48 * i, w, 14), 7, 7)


LINK = "https://example.com/menu"


def qr_image(payload: str) -> QImage:
    import Quartz
    from AppKit import NSBitmapImageRep
    from Foundation import NSData
    raw = payload.encode()
    gen = Quartz.CIFilter.filterWithName_("CIQRCodeGenerator")
    gen.setDefaults()
    gen.setValue_forKey_(NSData.dataWithBytes_length_(raw, len(raw)), "inputMessage")
    big = gen.valueForKey_("outputImage").imageByApplyingTransform_(Quartz.CGAffineTransformMakeScale(20, 20))
    cg = Quartz.CIContext.context().createCGImage_fromRect_(big, big.extent())
    png = NSBitmapImageRep.alloc().initWithCGImage_(cg).representationUsingType_properties_(4, None)
    return QImage.fromData(bytes(png))


def desk_qr(p):
    r = window(p, QRectF(560, 110, 800, 760), "Café poster.png", "#F4EDE2")
    text(p, r.center().x() - text_w(font(60), "Café Mùa Xuân") / 2, 262, "Café Mùa Xuân", 60, "#3B2A1E", "Demi Bold")
    p.fillRect(QRectF(765, 330, 390, 390), QColor("white"))
    p.drawImage(QRectF(775, 340, 370, 370), qr_image(LINK))
    text(p, r.center().x() - text_w(font(32), "Scan for today's menu") / 2, 795, "Scan for today's menu", 32, "#6B4F3A")


SIGNS = [("Vietnamese", "Cà phê sữa đá, ít đường", "#0F766E"), ("Japanese", "本日のおすすめ料理", "#B4232C"),
         ("German", "Frische Brötchen täglich", "#1D4ED8")]


def sign_rect(i):
    return QRectF(610, 130 + 250 * i, 700, 200)


def desk_signs(p):
    for i, (_lang, s, col) in enumerate(SIGNS):
        r = sign_rect(i)
        shadow(p, r, 22, 1.2, 14)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(col))
        p.drawRoundedRect(r, 22, 22)
        f = font(50) if i != 1 else QFont("Hiragino Sans")
        f.setPixelSize(50)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(r, Qt.AlignCenter, s)


NOTES = [("Recipe.png", "500 g flour", "#FFF7E0"), ("Chat", "250 g butter", "#E8F1FF"),
         ("Cooking video", "4 fresh eggs", "#EAF8EC")]


def note_rect(i):
    return QRectF(150 + 560 * i, 190, 500, 300)


def desk_notes(p):
    for i, (title, s, col) in enumerate(NOTES):
        r = window(p, note_rect(i), title, col)
        p.setPen(INK)
        p.setFont(font(52))
        p.drawText(r, Qt.AlignCenter, s)


class Desk:
    """One desktop: its picture, and the real selector on top of a frozen copy of it."""

    def __init__(self, draw, mark: QImage, app: str, **options):
        self.options = {"line_breaks": True, "additive": False, "speak": False, **options}
        self.big = QImage(W * 2, H * 2, QImage.Format_RGB32)
        p = QPainter(self.big)
        p.setRenderHints(HINTS)
        p.scale(2, 2)
        wallpaper(p, W, H)
        draw(p)
        menubar(p, mark, app)
        p.end()
        self.img = self.big.scaled(W, H, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        self.session = SelectionSession(self.options, None)
        self.selector = SelectorWindow(self.session, APP.primaryScreen(), self.img)
        self.selector._pix.setDevicePixelRatio(UI)
        self.selector.resize(round(W / UI), round(H / UI))
        self.selector.underMouse = lambda: True
        self.selector.magnifier = False              # it would cover the text being captured

    def read(self, sel: QRectF, expect: str) -> ocr.Result:
        """Really recognise the selected part; stop if the video would show something else."""
        r = ocr.recognize(self.big.copy(QRectF(sel.x() * 2, sel.y() * 2, sel.width() * 2, sel.height() * 2).toRect()))
        got = r.text(self.options["line_breaks"])
        if got.replace(" ", "") != expect.replace(" ", ""):
            raise SystemExit(f"expected {expect!r}, recognised {got!r}")
        return r

    def draw_selecting(self, p, sel: QRectF | None, mouse: QPointF):
        w = self.selector

        def pt(q):
            return QPoint(round(q.x() / UI), round(q.y() / UI))
        w.origin, w.current = (pt(sel.topLeft()), pt(sel.bottomRight())) if sel is not None else (None, None)
        w.mouse = pt(mouse)
        p.save()
        p.scale(UI, UI)
        w.render(p, QPoint(0, 0))
        p.restore()


class Card:
    """A picture of the real text card, and where its buttons are."""

    def __init__(self, body: str, title="Copied", link=None):
        c = TextCard()
        c.present(body, title, link)
        c._anim.stop()
        c._timer.stop()
        APP.processEvents()
        self.img = c.grab().toImage()
        self.rect = QRectF(34, H - 34 - c.height() * UI, c.width() * UI, c.height() * UI)
        self.spots = {n: self.rect.topLeft() + QPointF(b.mapTo(c, b.rect().center())) * UI
                      for n, b in (("speak", c.speak_btn), ("link", c.link_btn), ("copy", c.copy_btn))}
        c.hide()

    def draw(self, p, a):
        if a <= 0:
            return
        r = self.rect.translated(-90 * (1 - ease_out(a)), 0)
        p.save()
        p.setOpacity(min(1.0, a * 1.6))
        shadow(p, r, 27, 1.0, 10)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        self.img.setDevicePixelRatio(1)
        p.drawImage(r, self.img)
        p.restore()


class Film:
    """Scenes on one timeline. Each scene gets the seconds since it started."""

    def __init__(self):
        mark = logo.render_svg(logo.mark_svg("#111111", "simple"), 88)
        self.logo = Logo()
        self.video = Desk(desk_video, mark, "Player")
        self.pdf = Desk(desk_pdf, mark, "Preview", line_breaks=False)
        self.qr = Desk(desk_qr, mark, "Preview")
        self.signs = Desk(desk_signs, mark, "Photos")
        self.notes = Desk(desk_notes, mark, "Kitchen", additive=True)

        self.video_sel = QRectF(505, 220, 760, 390)
        self.video_text = ("Launch day checklist\n1. Freeze the code on Monday\n2. Test on every device\n"
                           "3. Tell the whole team")
        self.video_card = Card(self.video.read(self.video_sel, self.video_text).text())
        self.pdf_sel = QRectF(585, 340, 760, 260)
        joined = " ".join(PDF_LINES).replace("up- loaded", "uploaded")
        self.pdf_card = Card(self.pdf.read(self.pdf_sel, joined).text(False))
        self.qr_sel = QRectF(740, 305, 440, 440)
        r = self.qr.read(self.qr_sel, LINK)
        self.qr_card = Card(r.text(), link=r.link)
        self.sign_sels = [sign_rect(i).adjusted(22, 45, -22, -45) for i in range(3)]
        self.sign_cards = [Card(self.signs.read(sel, s[1]).text()) for sel, s in zip(self.sign_sels, SIGNS)]
        self.note_sels = [note_rect(i).adjusted(60, 110, -60, -70) for i in range(3)]
        store = AdditiveClipboard(Path(_TMP.name) / "collected.json")
        self.note_cards = []
        for i, (sel, n) in enumerate(zip(self.note_sels, NOTES)):
            got = self.notes.read(sel, n[1]).text()
            store.add(got)
            self.note_cards.append(Card(got, f"Copied · {i + 1} collected"))
        win = CollectedWindow(store)
        win.resize(520, 250)
        win.show()
        APP.processEvents()
        self.collected = win.grab(win.rect()).toImage()
        self.collected.setDevicePixelRatio(1)
        win.hide()

        self.scenes = [(4.0, self.logo_scene), (12.0, self.video_scene), (8.5, self.pdf_scene), (7.5, self.qr_scene),
                       (11.5, self.signs_scene), (11.0, self.notes_scene), (5.5, self.features_scene),
                       (7.5, self.start_scene), (6.0, self.shortcuts_scene), (4.5, self.outro_scene)]
        self.starts = [sum(d for d, _f in self.scenes[:i]) for i in range(len(self.scenes))]

    # ------------------------------------------------ captures
    def captures(self, p, s, desk: Desk, shots, keys, cards_off=99.0):
        """Desktop, selector and cards. shots: [(on, drag from, drag to, selection, card)]"""
        mouse = path_point(keys, s)
        live = next((sh for sh in shots if sh[0] <= s < sh[2] + 0.12), None)
        if live:
            _on, d0, d1, sel, _card = live
            x = ease_io(prog(s, d0, d1))
            part = QRectF(sel.topLeft(), lerp_pt(sel.topLeft(), sel.bottomRight(), x)) if s >= d0 else None
            desk.draw_selecting(p, part, part.bottomRight() if part is not None else mouse)
            return mouse, True
        p.drawImage(0, 0, desk.img)
        done = [sh for sh in shots if s >= sh[2] + 0.12]
        if done:
            _on, _d0, d1, _sel, card = done[-1]
            flash = 1 - prog(s, d1 + 0.12, d1 + 0.4)
            if flash > 0:
                p.fillRect(_sel, QColor(255, 255, 255, int(150 * flash)))
            card.draw(p, prog(s, d1 + 0.4, d1 + 0.7) * (1 - prog(s, cards_off, cards_off + 0.25)))
        return mouse, False

    def drag_keys(self, start, sel, on, d0, d1):
        return [(0, *start), (on - 0.3, *start), (d0 - 0.1, sel.x(), sel.y()), (d0, sel.x(), sel.y()),
                (d1, sel.right(), sel.bottom())]

    def video_scene(self, p, s):
        sel = self.video_sel
        keys = self.drag_keys((1240, 900), sel, 2.8, 4.3, 5.5) + [(6.4, sel.right(), sel.bottom()), (7.4, 1500, 860)]
        mouse, busy = self.captures(p, s, self.video, [(2.8, 4.3, 5.5, sel, self.video_card)], keys)
        note = ease_out(prog(s, 8.2, 8.7))
        if note > 0:
            r = QRectF(1010, 250 + 40 * (1 - note), 760, 470)
            p.save()
            p.setOpacity(note)
            body = window(p, r, "Notes", "#FFFEF7")
            if s >= 9.5:
                for i, line in enumerate(self.video_text.split("\n")):
                    text(p, body.x() + 44, body.y() + 76 + 62 * i, line, 34, INK, "Demi Bold" if i == 0 else "Medium")
            if s < 9.5 and int(s * 2) % 2 == 0:
                p.fillRect(QRectF(body.x() + 44, body.y() + 44, 3, 40), QColor("#4F7CFF"))
            p.restore()
        if not busy:
            cursor(p, mouse)
        caption(p, s, 0.4, 2.7, "Text you can see, but can't select?")
        if s >= 4.2:
            caption(p, s, 4.2, 6.2, "Drag over it")
        else:
            caption(p, s, 2.8, 4.2, "Press the shortcut", "⌃⇧2")
        caption(p, s, 6.3, 8.3, "It's on your clipboard")
        caption(p, s, 8.6, 11.8, "Paste it anywhere", "⌘V")

    def pdf_scene(self, p, s):
        sel = self.pdf_sel
        keys = self.drag_keys((1500, 860), sel, 1.6, 2.9, 4.0) + [(5.0, sel.right(), sel.bottom()), (6.0, 1520, 800)]
        mouse, busy = self.captures(p, s, self.pdf, [(1.6, 2.9, 4.0, sel, self.pdf_card)], keys)
        if not busy:
            cursor(p, mouse)
        if s < 4.7:
            caption(p, s, 0.4, 4.6, "Capture without line breaks", "⌃⇧1")
        else:
            caption(p, s, 4.7, 8.3, "One clean paragraph, split words repaired")

    def qr_scene(self, p, s):
        sel, link = self.qr_sel, self.qr_card.spots["link"]
        keys = self.drag_keys((1450, 800), sel, 0.9, 1.9, 2.8) + [(3.8, sel.right(), sel.bottom()),
                                                                  (4.9, link.x(), link.y())]
        mouse, busy = self.captures(p, s, self.qr, [(0.9, 1.9, 2.8, sel, self.qr_card)], keys)
        if not busy:
            page = ease_out(prog(s, 5.45, 5.9))
            if page > 0:
                r = QRectF(700, 190 + 40 * (1 - page), 1000, 620)
                p.save()
                p.setOpacity(page)
                b = window(p, r, "example.com/menu")
                text(p, b.x() + 70, b.y() + 110, "Today's menu", 56, "#3B2A1E", "Demi Bold")
                for i, (dish, cost) in enumerate((("Cà phê sữa đá", "35k"), ("Bánh mì trứng", "30k"),
                                                  ("Trà sen vàng", "45k"))):
                    text(p, b.x() + 70, b.y() + 220 + 90 * i, dish, 38)
                    text(p, b.right() - 150, b.y() + 220 + 90 * i, cost, 38, GRAY)
                p.restore()
            cursor(p, mouse, press=1.0 if 5.1 < s < 5.25 else 0.0)
            click_ring(p, link, prog(s, 5.1, 5.6), QColor("white"))
        if s < 3.2:
            caption(p, s, 0.3, 3.1, "QR codes and barcodes work too")
        else:
            caption(p, s, 3.2, 7.3, "Open the link with one click")

    def signs_scene(self, p, s):
        shots = [(0.7 + 2.3 * i, 1.2 + 2.3 * i, 1.9 + 2.3 * i, sel, c)
                 for i, (sel, c) in enumerate(zip(self.sign_sels, self.sign_cards))]
        # Japanese is captured last, so that its card is the one that is read aloud
        order = [0, 2, 1]
        shots = [(*shots[k][:3], self.sign_sels[i], self.sign_cards[i]) for k, i in enumerate(order)]
        speak = self.sign_cards[1].spots["speak"]
        keys = [(0, 1450, 300)]
        for on, d0, d1, sel, _c in shots:
            keys += [(on, *keys[-1][1:]), (d0 - 0.05, sel.x(), sel.y()), (d0, sel.x(), sel.y()),
                     (d1, sel.right(), sel.bottom()), (d1 + 0.12, sel.right(), sel.bottom())]
        keys += [(7.4, *keys[-1][1:]), (8.4, speak.x(), speak.y())]
        mouse, busy = self.captures(p, s, self.signs, shots, keys)
        if not busy:
            on = prog(s, 8.75, 9.0) * (1 - prog(s, 10.9, 11.2))
            if on > 0:                       # sound waves next to the card while it reads
                card = self.sign_cards[1].rect
                p.save()
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(79, 124, 255, int(255 * on)))
                for k in range(9):
                    h = 14 + 52 * abs(math.sin(s * 7.5 + k * 0.9)) * (1 - abs(k - 4) / 6)
                    p.drawRoundedRect(QRectF(card.right() + 26 + 16 * k, card.center().y() - h / 2, 8, h), 4, 4)
                p.restore()
            cursor(p, mouse, press=1.0 if 8.6 < s < 8.75 else 0.0)
            click_ring(p, speak, prog(s, 8.6, 9.1), QColor("white"))
        if s < 7.4:
            caption(p, s, 0.2, 7.3, "33 languages, detected automatically")
        else:
            caption(p, s, 7.4, 11.3, "Hear it in a voice that matches")

    def notes_scene(self, p, s):
        shots = [(1.5 + 1.7 * i, 2.0 + 1.7 * i, 2.5 + 1.7 * i, sel, c)
                 for i, (sel, c) in enumerate(zip(self.note_sels, self.note_cards))]
        keys = [(0, 300, 640)]
        for on, d0, d1, sel, _c in shots:
            keys += [(on - 0.1, *keys[-1][1:]), (d0 - 0.05, sel.x(), sel.y()), (d0, sel.x(), sel.y()),
                     (d1, sel.right(), sel.bottom()), (d1 + 0.2, sel.right(), sel.bottom())]
        keys += [(7.4, 1660, 760)]
        mouse, busy = self.captures(p, s, self.notes, shots, keys)
        x = ease_out(prog(s, 7.2, 7.7))
        if x > 0:
            r = QRectF(620, 515 + 40 * (1 - x), 780, 375 + 48)
            p.save()
            p.setOpacity(x)
            body = window(p, r, "Additive Clipboard", "#EFEFEF")
            p.drawImage(body, self.collected)
            p.restore()
        if not busy:
            cursor(p, mouse)
        if s < 6.9:
            caption(p, s, 0.2, 6.8, "Additive clipboard: collect as you go")
        else:
            caption(p, s, 6.9, 10.8, "Then paste everything at once", "⌘V")

    # ------------------------------------------------ titles
    def tagline(self, p, s, y, a, px=34, color=None, style="Medium"):
        if a <= 0:
            return
        p.save()
        p.setOpacity(a)
        p.setPen(color or QColor("#3A3A3C"))
        p.setFont(font(px, style))
        p.drawText(QRectF(0, y - 40 + (1 - a) * 16, W, 80), Qt.AlignCenter, s)
        p.restore()

    def logo_scene(self, p, s):
        p.fillRect(QRectF(0, 0, W, H), PAPER)
        self.logo.draw(p, QPointF(W / 2, 440), lerp(0.54, 0.58, ease_out(prog(s, 0, 4.2))), s)
        self.tagline(p, "Copy text from anything on your screen", 900, ease_out(prog(s, 2.5, 3.1)))

    def features_scene(self, p, s):
        p.fillRect(QRectF(0, 0, W, H), PAPER)
        self.tagline(p, "And everything else you need", 190, ease_out(prog(s, 0.1, 0.6)), 58, INK, "Demi Bold")
        items = [("iphone", "iPhone camera", "Take a photo or scan a page"), ("doc.richtext", "Images and PDFs",
                 "Every page, in one go"), ("character.book.closed", "Custom words", "Names and technical terms"),
                 ("arrow.clockwise", "Capture again", "Repeat the previous area"),
                 ("character.cursor.ibeam", "Vertical text", "Chinese and Japanese"),
                 ("lock", "Private", "Text is read on your Mac")]
        for i, (sym, title, sub) in enumerate(items):
            a = ease_out(prog(s, 0.5 + 0.13 * i, 1.0 + 0.13 * i))
            r = QRectF(285 + 460 * (i % 3), 310 + 270 * (i // 3) + 24 * (1 - a), 430, 235)
            p.save()
            p.setOpacity(a)
            p.setPen(QPen(INK, 2.4))
            p.setBrush(QColor("white"))
            p.drawRoundedRect(r, 26, 26)
            draw_image(p, sf_image(sym, 56), QRectF(r.x() + 36, r.y() + 32, 56, 56))
            text(p, r.x() + 36, r.y() + 146, title, 33, INK, "Demi Bold")
            text(p, r.x() + 36, r.y() + 188, sub, 24, GRAY)
            p.restore()

    def start_scene(self, p, s):
        p.fillRect(QRectF(0, 0, W, H), PAPER)
        self.tagline(p, "Get started in three steps", 170, ease_out(prog(s, 0.1, 0.6)), 58, INK, "Demi Bold")
        steps = [("Build and open the app", "Follow the install steps on GitHub, then:",
                  "./scripts/make_app.sh  &&  open dist/PyToText.app"),
                 ("Allow screen recording", "System Settings → Privacy & Security → Screen & System Audio Recording",
                  "Turn on PyToText, then quit it and open it again"),
                 ("Press ⌃⇧2 and drag over any text", "PyToText waits in your menu bar", None)]
        y = 270
        for i, (title, sub, extra) in enumerate(steps):
            a = ease_out(prog(s, 0.6 + 1.5 * i, 1.1 + 1.5 * i))
            h = 210 if extra else 160
            p.save()
            p.setOpacity(a)
            p.translate(0, 24 * (1 - a))
            p.setPen(Qt.NoPen)
            p.setBrush(INK)
            p.drawEllipse(QPointF(400, y + 46), 40, 40)
            p.setPen(QColor("white"))
            p.setFont(font(40))
            p.drawText(QRectF(360, y + 6, 80, 80), Qt.AlignCenter, str(i + 1))
            text(p, 480, y + 44, title, 42, INK, "Demi Bold")
            text(p, 480, y + 90, sub, 28, GRAY)
            if extra:
                f = font(27)
                if i == 0:
                    f = QFont("Menlo")
                    f.setPixelSize(25)
                box = QRectF(480, y + 112, text_w(f, extra) + 48, 54)
                p.setPen(Qt.NoPen)
                p.setBrush(INK if i == 0 else QColor("#E3E8FF"))
                p.drawRoundedRect(box, 12, 12)
                p.setPen(QColor("white") if i == 0 else QColor("#2B4BC4"))
                p.setFont(f)
                p.drawText(box, Qt.AlignCenter, extra)
            p.restore()
            y += h + 20

    def shortcuts_scene(self, p, s):
        p.fillRect(QRectF(0, 0, W, H), PAPER)
        self.tagline(p, "Always one shortcut away", 190, ease_out(prog(s, 0.1, 0.6)), 58, INK, "Demi Bold")
        size, gap = 190, 34
        x0 = W / 2 - (3 * size + 2 * gap) / 2
        for i, k in enumerate(("⌃", "⇧", "2")):
            t0 = 1.0 + 0.16 * i
            down = ease_out(prog(s, t0, t0 + 0.08)) * (1 - ease_out(prog(s, 1.8, 1.95)))
            p.save()
            p.setOpacity(ease_out(prog(s, 0.3 + 0.08 * i, 0.7 + 0.08 * i)))
            keycap(p, QRectF(x0 + i * (size + gap), 320, size, size), k, down)
            p.restore()
        self.tagline(p, "Capture text", 620, ease_out(prog(s, 1.5, 1.95)), 44, INK, "Demi Bold")
        rows = (("⌃⇧1", "No line breaks"), ("⌃⇧`", "Previous area"), ("⌃⇧-", "Read aloud"), ("⌃⇧=", "Stop reading"))
        f_k, f_l = font(26), font(26, "Medium")
        widths = [text_w(f_k, k) + 44 + text_w(f_l, lab) for k, lab in rows]
        x = W / 2 - (sum(widths) + 52 * (len(rows) - 1)) / 2
        for i, ((k, lab), w) in enumerate(zip(rows, widths)):
            a = ease_out(prog(s, 2.2 + 0.14 * i, 2.65 + 0.14 * i))
            p.save()
            p.setOpacity(a)
            kr = QRectF(x, 740 + (1 - a) * 14, text_w(f_k, k) + 30, 46)
            p.setPen(QPen(INK, 2))
            p.setBrush(QColor("white"))
            p.drawRoundedRect(kr, 11, 11)
            p.setPen(INK)
            p.setFont(f_k)
            p.drawText(kr, Qt.AlignCenter, k)
            p.setPen(QColor("#3A3A3C"))
            p.setFont(f_l)
            p.drawText(QRectF(kr.right() + 14, kr.top(), 320, kr.height()), Qt.AlignVCenter, lab)
            p.restore()
            x += w + 52
        self.tagline(p, "Change them in Preferences, or right-click the menu bar icon", 880,
                     ease_out(prog(s, 3.0, 3.5)), 30, GRAY)

    def outro_scene(self, p, s):
        p.fillRect(QRectF(0, 0, W, H), PAPER)
        self.logo.draw(p, QPointF(W / 2, 430), 0.56, s * 1.25)
        self.tagline(p, "Free, open source and made with Python", 870, ease_out(prog(s, 1.9, 2.4)))
        self.tagline(p, "github.com/pypy-studio-universe/py-to-text", 930, ease_out(prog(s, 2.2, 2.7)), 28, GRAY)

    # ------------------------------------------------ the timeline
    def frame(self, t) -> QImage:
        i = max(k for k, st in enumerate(self.starts) if t >= st)
        img = self._scene(i, t - self.starts[i])
        x = prog(t - self.starts[i], 0, 0.35)
        if i and x < 1:                      # cross-fade from the scene before
            before = self._scene(i - 1, t - self.starts[i - 1])
            p = QPainter(img)
            p.setOpacity(1 - ease_io(x))
            p.drawImage(0, 0, before)
            p.end()
        return img

    def _scene(self, i, s) -> QImage:
        img = QImage(W, H, QImage.Format_RGB32)
        p = QPainter(img)
        p.setRenderHints(HINTS)
        self.scenes[i][1](p, s)
        p.end()
        return img


STARTS = {"logo": 0.0, "video": 4.0, "pdf": 16.0, "qr": 24.5, "signs": 32.0, "notes": 43.5, "features": 54.5,
          "start": 60.0, "shortcuts": 67.5, "outro": 73.5}
DUR = 78.0


# ---------------------------------------------------------------- sound

SR = 48000


def note_hz(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


class Sound:
    """A soft pad with small interface sounds on top, all synthesized."""

    def __init__(self, dur: float):
        self.dur, self.n = dur, int(dur * SR)
        self.t = np.arange(self.n) / SR
        self.out = np.zeros(self.n)
        self.rng = np.random.default_rng(7)

    def pad(self, chords):
        """[(start, midi notes)]: long chords that cross-fade into each other."""
        t = self.t
        for i, (start, notes) in enumerate(chords):
            end = chords[i + 1][0] if i + 1 < len(chords) else self.dur
            env = np.clip((t - start + 0.6) / 1.2, 0, 1) * np.clip((end + 0.6 - t) / 1.2, 0, 1)
            env = np.sin(env * np.pi / 2) ** 2
            for m in notes:
                f = note_hz(m)
                for det in (-0.0025, 0.0025):
                    self.out += env * 0.017 * np.sin(2 * np.pi * f * (1 + det) * t + self.rng.uniform(0, 6))
                self.out += env * 0.006 * np.sin(2 * np.pi * 2 * f * t)
        self.out *= 1 + 0.08 * np.sin(2 * np.pi * 0.18 * t)

    def place(self, start, sig):
        i = int(start * SR)
        j = min(self.n, i + len(sig))
        self.out[i:j] += sig[: j - i]

    def chime(self, start, f, amp=0.13, tau=0.9):
        tt = np.arange(int(2.5 * SR)) / SR
        s = (np.sin(2 * np.pi * f * tt) + 0.28 * np.sin(2 * np.pi * 2 * f * tt)
             + 0.1 * np.sin(2 * np.pi * 3.01 * f * tt))
        self.place(start, amp * s * np.exp(-tt / tau) * np.clip(tt / 0.004, 0, 1))

    def pop(self, start, amp=0.10):
        tt = np.arange(int(0.12 * SR)) / SR
        f = 820 * np.exp(-tt * 9)
        self.place(start, amp * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt / 0.035))

    def tick(self, start, amp=0.06, f=2100):
        tt = np.arange(int(0.05 * SR)) / SR
        self.place(start, amp * np.sin(2 * np.pi * f * tt) * np.exp(-tt / 0.008))

    def shutter(self, start):
        for k, d in enumerate((0.0, 0.07)):
            tt = np.arange(int(0.06 * SR)) / SR
            noise = np.convolve(self.rng.standard_normal(len(tt)), np.ones(6) / 6, mode="same")
            self.place(start + d, (0.32 - 0.1 * k) * noise * np.exp(-tt / 0.006))
            self.place(start + d, 0.18 * np.sin(2 * np.pi * 140 * tt) * np.exp(-tt / 0.025))

    def key(self, start, amp=1.0):
        tt = np.arange(int(0.04 * SR)) / SR
        noise = np.convolve(self.rng.standard_normal(len(tt)), np.ones(4) / 4, mode="same")
        self.place(start, amp * (0.16 * noise * np.exp(-tt / 0.004)
                                 + 0.05 * np.sin(2 * np.pi * 3200 * tt) * np.exp(-tt / 0.01)))

    def whoosh(self, start, dur=0.6, amp=0.05):
        m = int(dur * SR)
        spec = np.fft.rfft(self.rng.standard_normal(m))
        spec *= np.exp(-((np.fft.rfftfreq(m, 1 / SR) - 900) / 700) ** 2)
        s = np.fft.irfft(spec, m)
        s /= np.abs(s).max() + 1e-9
        self.place(start, amp * s * np.sin(np.linspace(0, np.pi, m)) ** 2)

    def save(self, path: Path):
        out = self.out * np.clip(self.t / 0.6, 0, 1) * np.clip((self.dur - self.t) / 1.4, 0, 1)
        out *= 0.89 / (np.abs(out).max() + 1e-9)
        pcm = (np.clip(np.stack([out, out], axis=1), -1, 1) * 32767).astype("<i2")
        with wave.open(str(path), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(pcm.tobytes())


def synth_audio(path: Path):
    snd, at = Sound(DUR), STARTS
    snd.pad([(0.0, (48, 55, 59, 62, 64)), (at["video"] + 4, (45, 52, 55, 59, 60)), (at["pdf"], (41, 48, 52, 55, 57)),
             (at["qr"], (43, 50, 55, 59, 62)), (at["signs"], (45, 52, 55, 59, 64)),
             (at["signs"] + 6, (41, 48, 52, 55, 57)),
             (at["notes"], (48, 55, 59, 62, 64)), (at["features"], (41, 48, 52, 55, 57)),
             (at["start"], (43, 50, 55, 59, 62)), (at["shortcuts"], (45, 52, 55, 59, 60)),
             (at["outro"], (36, 48, 55, 59, 64))])
    snd.chime(1.95, note_hz(79))
    snd.chime(2.12, note_hz(83), 0.09)
    captured = [at["video"] + 5.5, at["pdf"] + 4.0, at["qr"] + 2.8]
    captured += [at["signs"] + 1.9 + 2.3 * i for i in range(3)] + [at["notes"] + 2.5 + 1.7 * i for i in range(3)]
    for t in captured:
        snd.shutter(t + 0.12)
        snd.pop(t + 0.5, 0.07)
    for t in (at["video"] + 2.75, at["pdf"] + 1.55, at["video"] + 9.4):       # shortcuts
        snd.key(t)
        snd.key(t + 0.1)
    for t in (at["qr"] + 5.1, at["signs"] + 8.6):                             # clicks
        snd.tick(t)
    for i, m in enumerate((72, 76, 74, 79, 76, 81, 79)):                      # stands in for the voice
        snd.chime(at["signs"] + 8.9 + 0.27 * i, note_hz(m), 0.05, 0.25)
    for t in (at["video"] + 8.1, at["qr"] + 5.4, at["notes"] + 7.1, at["features"], at["start"], at["shortcuts"]):
        snd.whoosh(t, 0.6, 0.035)
    for i in range(6):
        snd.tick(at["features"] + 0.55 + 0.13 * i, 0.025, 1600)
    for i in range(3):
        snd.pop(at["start"] + 0.65 + 1.5 * i, 0.06)
        snd.key(at["shortcuts"] + 1.0 + 0.16 * i)
    for i, m in enumerate((72, 76, 79, 84)):
        snd.chime(at["outro"] + 0.3 + 0.12 * i, note_hz(m), 0.08, 1.4)
    snd.save(path)


# ---------------------------------------------------------------- main

def render_part(first: int, last: int, out: Path):
    film = Film()
    proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra",
                             "-s", f"{W}x{H}", "-framerate", str(FPS), "-i", "-", "-c:v", "libx264", "-threads", "2",
                             "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-profile:v", "high",
                             str(out)], stdin=subprocess.PIPE)
    for i in range(first, last):
        img = film.frame(i / FPS)        # keep it: constBits() doesn't, and the pixels would be freed mid-copy
        proc.stdin.write(bytes(img.constBits()))
    proc.stdin.close()
    if proc.wait() != 0:
        raise SystemExit("ffmpeg failed")


def render_video(out: Path):
    tmp = Path(_TMP.name)
    frames = round(DUR * FPS)
    cuts = [round(frames * k / WORKERS) for k in range(WORKERS + 1)]
    parts = [tmp / f"part{k}.mp4" for k in range(WORKERS)]
    jobs = [subprocess.Popen([sys.executable, __file__, "--part", str(a), str(b), str(part)])
            for a, b, part in zip(cuts, cuts[1:], parts)]
    synth_audio(tmp / "demo.wav")
    if any([job.wait() for job in jobs]):
        raise SystemExit("a part could not be rendered")
    (tmp / "parts.txt").write_text("".join(f"file '{part}'\n" for part in parts))
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(tmp / "parts.txt"),
                    "-i", str(tmp / "demo.wav"), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a",
                    "192k", "-movflags", "+faststart", "-shortest", str(out)], check=True)
    print("wrote", out)


def render_stills(out_dir: Path, times):
    film = Film()
    assert film.starts == list(STARTS.values()) and film.starts[-1] + film.scenes[-1][0] == DUR
    out_dir.mkdir(parents=True, exist_ok=True)
    for t in times:
        film.frame(t).save(str(out_dir / f"t{t:05.2f}.png"))
    print("wrote", len(times), "stills")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--stills":
        render_stills(Path(args[1]), [float(x) for x in args[2:]])
    elif args and args[0] == "--part":
        render_part(int(args[1]), int(args[2]), Path(args[3]))
    else:
        render_video(Path(args[0]) if args else ROOT / "media" / "py-to-text-demo.mp4")
