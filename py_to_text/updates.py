"""Check for Updates: compares this version with the one on GitHub. Runs only when the user asks."""
from __future__ import annotations

import re

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from . import __version__

REPO_URL = "https://github.com/pypy-studio-universe/py-to-text"
VERSION_URL = "https://raw.githubusercontent.com/pypy-studio-universe/py-to-text/main/py_to_text/__init__.py"


def find_version(source: str) -> str | None:
    m = re.search(r'^__version__ = "(\d+(?:\.\d+)*)"$', source, re.MULTILINE)
    return m.group(1) if m else None


def is_newer(latest: str, current: str = __version__) -> bool:
    def parts(v):
        nums = [int(x) for x in v.split(".")]
        while nums and nums[-1] == 0:        # 1.1 and 1.1.0 are the same version
            nums.pop()
        return nums
    return parts(latest) > parts(current)


class UpdateCheck(QObject):
    found = Signal(str)          # the latest version, newer or not
    failed = Signal(str)

    def __init__(self, parent=None, url: str = VERSION_URL):
        super().__init__(parent)
        self.url = url
        self.net = QNetworkAccessManager(self)
        self.reply: QNetworkReply | None = None

    @property
    def running(self) -> bool:
        return self.reply is not None

    def start(self) -> None:
        if self.running:
            return
        req = QNetworkRequest(QUrl(self.url))
        req.setHeader(QNetworkRequest.UserAgentHeader, "PyToText")
        req.setAttribute(QNetworkRequest.CacheLoadControlAttribute, QNetworkRequest.AlwaysNetwork)
        req.setTransferTimeout(10_000)
        self.reply = self.net.get(req)
        self.reply.finished.connect(self._finished)

    def _finished(self) -> None:
        reply, self.reply = self.reply, None
        reply.deleteLater()
        if reply.error() != QNetworkReply.NoError:
            self.failed.emit("PyToText could not reach GitHub. Check your internet connection, then try again.")
            return
        latest = find_version(bytes(reply.readAll()).decode("utf-8", "replace"))
        if latest:
            self.found.emit(latest)
        else:
            self.failed.emit("The latest version could not be read from GitHub. Try again later.")
