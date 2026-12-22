"""Preferences: General · Recognition · Shortcuts · Speech · Clipboard · Advanced · About."""
from __future__ import annotations

import os
import plistlib
import sys
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel,
                               QPlainTextEdit, QPushButton, QSlider, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from . import APP_NAME, __version__, icons, macos, ocr, speech
from .config import ACTIONS, settings
from .hotkeys import KEY_LABELS, describe, qt_to_carbon_mods

PAGES = [("General", "settings"), ("Recognition", "text"), ("Shortcuts", "keyboard"), ("Speech", "speaker"),
         ("Clipboard", "stack"), ("Advanced", "select"), ("About", "info")]
LAUNCH_AGENT = Path.home() / "Library" / "LaunchAgents" / "app.py-to-text.plist"


def set_launch_at_login(on: bool) -> None:
    if not on:
        LAUNCH_AGENT.unlink(missing_ok=True)
        return
    bundle = os.environ.get("PY_TO_TEXT_APP_BUNDLE")
    env = {"PY_TO_TEXT_AT_LOGIN": "1"}         # keeps a hidden menu-bar icon hidden
    if bundle:
        args = ["/usr/bin/open", "--env", "PY_TO_TEXT_AT_LOGIN=1", bundle]
    else:
        args = [sys.executable, "-m", "py_to_text"]
        env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)
    LAUNCH_AGENT.parent.mkdir(parents=True, exist_ok=True)
    with LAUNCH_AGENT.open("wb") as fh:
        plistlib.dump({"Label": "app.py-to-text", "ProgramArguments": args, "RunAtLoad": True,
                       "EnvironmentVariables": env}, fh)


class ShortcutEdit(QPushButton):
    """Click, then press the new combination (needs ⌘ or ⌃). ⌫ clears, Esc cancels."""

    def __init__(self, key: str):
        super().__init__()
        self.key = key
        self.recording = False
        self.setFixedWidth(150)
        self.clicked.connect(self._begin)
        self._refresh()

    def _refresh(self):
        txt = describe(settings().get(self.key))
        self.setText("Type shortcut…" if self.recording else (txt or "Record Shortcut"))

    def _begin(self):
        self.recording = True
        self._refresh()
        self.grabKeyboard()

    def _end(self):
        self.recording = False
        self.releaseKeyboard()
        self._refresh()

    def keyPressEvent(self, e):
        if not self.recording:
            return super().keyPressEvent(e)
        if e.key() == Qt.Key_Escape:
            self._end()
            return
        if e.key() in (Qt.Key_Backspace, Qt.Key_Delete) and not e.modifiers():
            settings().set(self.key, "")
            self._end()
            return
        if e.key() in (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta):
            return
        mods = qt_to_carbon_mods(e.nativeModifiers())
        code = e.nativeVirtualKey()
        if not mods & (0x0100 | 0x1000):  # macOS requires ⌘ or ⌃ for global hotkeys
            self.setText("Add ⌘ or ⌃")
            return
        label = KEY_LABELS.get(code, (e.text() or "?").upper())
        settings().set(self.key, f"{mods}:{code}:{label}")
        self._end()

    def focusOutEvent(self, e):
        if self.recording:
            self._end()
        super().focusOutEvent(e)


def _row(*widgets, stretch=True):
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    for x in widgets:
        lay.addWidget(x)
    if stretch:
        lay.addStretch(1)
    return w


def _note(text):
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setStyleSheet("color: palette(placeholder-text); font-size: 11px;")
    lab.setFixedWidth(420)
    lab.setMinimumHeight(lab.heightForWidth(420))
    return lab


class Preferences(QWidget):
    def __init__(self, app=None):
        super().__init__(None)
        self.app = app
        self.s = settings()
        self.setWindowTitle("PyToText Preferences")
        self.setAttribute(Qt.WA_DeleteOnClose)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("tabs")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(10, 6, 10, 4)
        bl.setSpacing(2)
        self.stack = QStackedWidget()
        group = QButtonGroup(self)
        builders = [self._general, self._recognition, self._shortcuts, self._speech, self._clipboard,
                    self._advanced, self._about]
        for i, ((title, icon_name), build) in enumerate(zip(PAGES, builders)):
            b = QToolButton()
            b.setText(title)
            b.setIcon(icons.icon(icon_name, icons.ACCENT, 22))
            b.setIconSize(QSize(22, 22))
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setCheckable(True)
            b.setMinimumWidth(66)
            b.setStyleSheet("QToolButton { border: none; border-radius: 6px; padding: 4px; font-size: 11px; }"
                            "QToolButton:checked { background: rgba(127,127,127,0.22); }")
            b.clicked.connect(lambda _=False, i=i: self.stack.setCurrentIndex(i))
            group.addButton(b, i)
            bl.addWidget(b)
            page = QWidget()
            outer = QVBoxLayout(page)
            outer.setContentsMargins(0, 0, 0, 0)
            form = QFormLayout()
            outer.addLayout(form)
            outer.addStretch(1)
            form.setContentsMargins(36, 22, 36, 22)
            form.setHorizontalSpacing(14)
            form.setVerticalSpacing(10)
            form.setLabelAlignment(Qt.AlignRight)
            form.setFormAlignment(Qt.AlignHCenter | Qt.AlignTop)
            build(form)
            self.stack.addWidget(page)
            if i == 0:
                b.setChecked(True)
        self.stack.currentChanged.connect(lambda i: group.button(i).setChecked(True))
        root.addWidget(bar)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color: rgba(127,127,127,0.3);")
        root.addWidget(line)
        root.addWidget(self.stack, 1)
        self.resize(720, 520)

    # ------------------------------------------------------------ binding helpers
    def check(self, key, text):
        cb = QCheckBox(text)
        cb.setChecked(self.s.get(key))
        cb.toggled.connect(lambda v: self.s.set(key, bool(v)))
        return cb

    def combo(self, key, options):
        cb = QComboBox()
        for label, value in options:
            cb.addItem(label, value)
        cur = self.s.get(key)
        idx = next((i for i, (_l, v) in enumerate(options) if v == cur), 0)
        cb.setCurrentIndex(idx)
        cb.currentIndexChanged.connect(lambda i: self.s.set(key, cb.itemData(i)))
        return cb

    def slider(self, key, lo, hi, suffix=""):
        sl = QSlider(Qt.Horizontal)
        sl.setRange(lo, hi)
        sl.setValue(self.s.get(key))
        sl.setFixedWidth(200)
        lab = QLabel(f"{self.s.get(key)}{suffix}")
        lab.setMinimumWidth(44)

        def changed(v):
            lab.setText(f"{v}{suffix}")
            self.s.set(key, int(v))
        sl.valueChanged.connect(changed)
        return _row(sl, lab)

    # ------------------------------------------------------------ pages
    def _general(self, f: QFormLayout):
        f.addRow("After capture:", self.check("general/card", "Show the text on a card"))
        f.addRow("", self.check("general/sound", "Play a shutter sound"))
        f.addRow("Card position:", self.combo("general/card_position", [("Left", "left"), ("Right", "right")]))
        f.addRow("Close the card after:", self.combo("general/card_seconds", [
            ("3 seconds", 3), ("6 seconds", 6), ("15 seconds", 15), ("Never", 0)]))
        f.addRow("Menu bar icon:", self.check("general/right_click", "Right-click to capture text"))
        login = self.check("general/login", "Launch PyToText at login")
        login.toggled.connect(set_launch_at_login)
        f.addRow("Startup:", login)

    def _recognition(self, f: QFormLayout):
        f.addRow("Text:", self.check("recognition/line_breaks", "Keep line breaks"))
        f.addRow("", _note("When this is off, lines are joined into paragraphs and words split by a hyphen are "
                           "put back together."))
        f.addRow("Language:", self.check("recognition/auto_language", "Detect automatically"))
        langs = sorted((ocr.language_name(c), c) for c in ocr.supported_languages())
        f.addRow("Main language:", self.combo("recognition/language", langs))
        f.addRow("", _note("For vertical Chinese, Japanese or Korean, choose it as the main language."))
        words = QPlainTextEdit(self.s.get("recognition/custom_words"))
        words.setPlaceholderText("One per line: names, brands, technical terms")
        words.setFixedSize(320, 84)
        words.textChanged.connect(lambda: self.s.set("recognition/custom_words", words.toPlainText()))
        f.addRow("Custom words:", words)
        f.addRow("Codes:", self.check("recognition/codes", "Read QR codes and barcodes"))
        f.addRow("", self.check("recognition/open_links", "Open web links in codes automatically"))

    def _shortcuts(self, f: QFormLayout):
        f.addRow(_note("Click a shortcut, then press the new keys. Global shortcuts must include ⌘ or ⌃. "
                       "⌫ removes a shortcut."))
        for action_id, title, _default in ACTIONS:
            f.addRow(f"{title}:", ShortcutEdit(f"shortcuts/{action_id}"))
        reset = QPushButton("Restore Defaults")

        def do_reset():
            self.s.reset("shortcuts/")
            for w in self.findChildren(ShortcutEdit):
                w._refresh()
        reset.clicked.connect(do_reset)
        f.addRow("", reset)
        if self.app and self.app.hotkeys.errors:
            f.addRow(_note("⚠︎ " + "; ".join(self.app.hotkeys.errors)))

    def _speech(self, f: QFormLayout):
        f.addRow("Read aloud:", self.check("speech/always", "Read every capture aloud"))
        f.addRow("Speed:", self.slider("speech/rate", 50, 200, "%"))
        voice = self.combo("speech/voice", [("Match the language of the text", ""), *speech.voices()])
        voice.setMaximumWidth(320)
        f.addRow("Voice:", voice)
        test = QPushButton("Play a Sample")
        test.clicked.connect(lambda: self.app and self.app.toggle_reading("PyToText reads your captures aloud."))
        f.addRow("", test)
        f.addRow("", _note("Add more voices in System Settings → Accessibility → Read & Speak."))

    def _clipboard(self, f: QFormLayout):
        f.addRow("Additive clipboard:", self.check("additive/on", "Add each capture to the ones before it"))
        f.addRow("", _note("Capture several times, then paste everything at once. The collected text is kept on this "
                           "Mac until you clear it."))
        f.addRow("Between captures:", self.combo("additive/separator", [("New line", "line"), ("Blank line", "blank"),
                                                                        ("Space", "space")]))
        clear = self.check("additive/clear_on_paste", "Clear after pasting with ⌘V")
        clear.toggled.connect(lambda on: on and macos.can_watch_keys(ask=True))
        f.addRow("After pasting:", clear)
        f.addRow("", _note("This needs Accessibility permission, because PyToText has to notice ⌘V in other apps. It "
                           "reacts to that shortcut only and records nothing."))

    def _advanced(self, f: QFormLayout):
        f.addRow("Crosshair:", self.check("advanced/crosshair", "Show while selecting"))
        f.addRow("Magnifier:", self.check("advanced/magnifier", "Show the pixel loupe"))
        f.addRow("Freeze screen:", self.check("advanced/freeze", "Freeze the screen while selecting an area"))
        f.addRow("", _note("Freezing lets you capture text from videos and menus. The magnifier needs it."))

    def _about(self, f: QFormLayout):
        logo = QLabel()
        pm = icons.app_icon_pixmap(256)
        pm.setDevicePixelRatio(2)
        logo.setPixmap(pm)
        f.addRow(logo)
        f.addRow(QLabel(f"<b style='font-size:20px'>{APP_NAME}</b><br>Version {__version__}"))
        f.addRow(_note("Copy text from anything on your screen: images, videos, PDFs, QR codes. Text is recognised "
                       "on this Mac, and your captures are never uploaded."))

    def open(self):
        self.show()
        self.raise_()
        macos.activate_app()
        self.activateWindow()
