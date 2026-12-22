"""The text card: what was just captured, on a glass card at the side of the screen."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QTextLayout, QTextOption
from PySide6.QtWidgets import QHBoxLayout, QWidget

from . import icons, macos
from .config import settings
from .widgets import SUBTEXT, TEXT, PillButton, RoundIconButton, active_screen, make_overlay_window, paint_glass

WIDTH, PAD, MAX_LINES = 320, 16, 6


class TextCard(QWidget):
    copy_clicked = Signal(str)
    edit_clicked = Signal(str)
    speak_clicked = Signal(str)
    link_clicked = Signal(str)

    def __init__(self):
        super().__init__(None)
        make_overlay_window(self)
        self.text = self.title = ""
        self.link: str | None = None
        self._anim: QPropertyAnimation | None = None
        self._timer = QTimer(self, singleShot=True, timeout=self.hide)
        self._font = QFont()
        self._font.setPointSize(13)

        self.close_btn = RoundIconButton("close", "Close", self, 22)
        self.close_btn.clicked.connect(self.hide)
        self.row = QWidget(self)
        lay = QHBoxLayout(self.row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.copy_btn = PillButton("Copy")
        self.copy_btn.clicked.connect(lambda: self.copy_clicked.emit(self.text))
        self.link_btn = PillButton("Open Link", primary=True)
        self.link_btn.clicked.connect(lambda: self.link and self.link_clicked.emit(self.link))
        self.speak_btn = RoundIconButton("speaker", "Read aloud", size=28)
        self.speak_btn.clicked.connect(lambda: self.speak_clicked.emit(self.text))
        self.edit_btn = RoundIconButton("edit", "Edit text", size=28)
        self.edit_btn.clicked.connect(lambda: self.edit_clicked.emit(self.text))
        lay.addWidget(self.copy_btn)
        lay.addWidget(self.link_btn)
        lay.addStretch(1)
        lay.addWidget(self.speak_btn)
        lay.addWidget(self.edit_btn)

    # ------------------------------------------------------------ content
    def preview_lines(self) -> list[str]:
        """The first lines of the text, wrapped to the card and shortened with an ellipsis."""
        width = WIDTH - 2 * PAD
        fm = QFontMetrics(self._font)
        out: list[str] = []
        for para in self.text[:2000].split("\n"):
            if not para.strip():
                continue
            layout = QTextLayout(para, self._font)
            opt = QTextOption()
            opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
            layout.setTextOption(opt)
            layout.beginLayout()
            while (line := layout.createLine()).isValid():
                line.setLineWidth(width)
                out.append(para[line.textStart():line.textStart() + line.textLength()].rstrip())
            layout.endLayout()
            if len(out) > MAX_LINES:
                break
        if len(out) > MAX_LINES:
            out = out[:MAX_LINES]
            last = out[-1]
            while last and fm.horizontalAdvance(last + "…") > width:
                last = last[:-1]
            out[-1] = last + "…"
        return out

    def present(self, text: str, title: str, link: str | None = None):
        self.text, self.title, self.link = text, title, link
        self.link_btn.setVisible(bool(link))
        self._lines = self.preview_lines()
        line_h = QFontMetrics(self._font).height()
        self.setFixedSize(WIDTH, 40 + line_h * len(self._lines) + 12 + 32 + PAD)
        self.close_btn.move(WIDTH - 22 - 9, 9)
        self.row.setGeometry(PAD, self.height() - PAD - 32, WIDTH - 2 * PAD, 32)
        self._slide_in()
        self._restart_timer()
        self.update()

    def _slide_in(self):
        scr = active_screen().availableGeometry()
        left = settings().get("general/card_position") != "right"
        end = QPoint(scr.left() + 20 if left else scr.right() - WIDTH - 20, scr.bottom() - self.height() - 20)
        start = end + QPoint(-60 if left else 60, 0)
        self.move(start)
        self.show()
        self.raise_()
        macos.float_window(self, "popup", exclude_from_capture=True, shadow=True)
        self._anim = QPropertyAnimation(self, b"pos", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.setStartValue(start)
        self._anim.setEndValue(end)
        self._anim.start()

    def _restart_timer(self):
        seconds = settings().get("general/card_seconds")
        self._timer.stop()
        if seconds > 0:
            self._timer.start(seconds * 1000)

    def enterEvent(self, _):          # stays while the pointer is over it
        self._timer.stop()

    def leaveEvent(self, _):
        self._restart_timer()

    def paintEvent(self, _):
        p = QPainter(self)
        paint_glass(p, QRectF(self.rect()), 18)
        p.drawPixmap(PAD, 13, icons.pixmap("check", icons.ACCENT, 15))
        f = QFont()
        f.setPointSize(12)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(SUBTEXT)
        p.drawText(QRectF(PAD + 21, 10, WIDTH - 2 * PAD - 50, 21), Qt.AlignVCenter | Qt.AlignLeft, self.title)
        p.setFont(self._font)
        p.setPen(QColor(TEXT))
        fm = QFontMetrics(self._font)
        for i, line in enumerate(self._lines):
            p.drawText(QPoint(PAD, 40 + fm.ascent() + i * fm.height()), line)
