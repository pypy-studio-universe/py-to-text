"""Windows with editable text: one capture, or everything on the additive clipboard."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from . import macos
from .additive import AdditiveClipboard


class _TextWindow(QWidget):
    def __init__(self, title: str):
        super().__init__(None)
        self.setWindowTitle(title)
        self.setAttribute(Qt.WA_DeleteOnClose)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 14)
        lay.setSpacing(12)
        self.edit = QPlainTextEdit()
        self.edit.setStyleSheet("QPlainTextEdit { font-size: 14px; border-radius: 8px; padding: 6px; }")
        lay.addWidget(self.edit, 1)
        self.count = QLabel()
        self.count.setStyleSheet("color: palette(placeholder-text); font-size: 11px;")
        self.buttons = QHBoxLayout()
        self.buttons.addWidget(self.count)
        self.buttons.addStretch(1)
        lay.addLayout(self.buttons)
        self.edit.textChanged.connect(self._count)
        self.resize(560, 420)

    def button(self, text: str, fn, default: bool = False) -> QPushButton:
        b = QPushButton(text)
        b.setDefault(default)
        b.clicked.connect(fn)
        self.buttons.addWidget(b)
        return b

    def _count(self):
        text = self.edit.toPlainText()
        words, chars = len(text.split()), len(text)
        self.count.setText(f"{words} word{'' if words == 1 else 's'} · {chars} character{'' if chars == 1 else 's'}")

    def copy(self):
        QApplication.clipboard().setText(self.edit.toPlainText())

    def open(self):
        self.show()
        self.raise_()
        macos.activate_app()
        self.activateWindow()


class EditWindow(_TextWindow):
    def __init__(self, text: str, speak):
        super().__init__("Captured Text")
        self.edit.setPlainText(text)
        self._count()
        self.button("Read Aloud", lambda: speak(self.edit.toPlainText()))
        self.button("Copy and Close", lambda: (self.copy(), self.close()), default=True)


class CollectedWindow(_TextWindow):
    def __init__(self, additive: AdditiveClipboard):
        super().__init__("Additive Clipboard")
        self.additive = additive
        self.edit.setReadOnly(True)
        self.edit.setPlaceholderText("Text you capture while the additive clipboard is on is collected here.")
        self.undo_btn = self.button("Undo Clear", additive.undo_clear)
        self.clear_btn = self.button("Clear", additive.clear)
        self.copy_btn = self.button("Copy All", self.copy, default=True)
        additive.changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.edit.setPlainText(self.additive.text())
        self._count()
        self.undo_btn.setEnabled(self.additive.can_undo)
        self.clear_btn.setEnabled(bool(self.additive.items))
        self.copy_btn.setEnabled(bool(self.additive.items))
