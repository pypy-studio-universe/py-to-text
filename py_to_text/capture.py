"""Screen grabbing (via macOS `screencapture`)."""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from PySide6.QtCore import QRect
from PySide6.QtGui import QGuiApplication, QImage

from . import macos

SCREENCAPTURE = "/usr/sbin/screencapture"


class CaptureError(RuntimeError):
    pass


def screen_index(screen) -> int:
    screens = QGuiApplication.screens()
    try:
        return screens.index(screen)
    except ValueError:
        return 0


def _run(args: list[str], out: Path, timeout: float | None = 30) -> Path | None:
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run([SCREENCAPTURE, *args, str(out)], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None
    if out.exists() and out.stat().st_size > 0:
        return out
    err = (proc.stderr or "").strip()
    if proc.returncode != 0 and err:
        if "could not create image" in err.lower() or not macos.has_screen_permission():
            raise CaptureError("permission")
        raise CaptureError(err)
    return None  # user cancelled an interactive capture


def _tmp_png() -> Path:
    fd, name = tempfile.mkstemp(prefix="py_to_text-", suffix=".png")
    os.close(fd)
    os.unlink(name)
    return Path(name)


def grab_screen(screen) -> QImage:
    """Full-resolution image of one display (used for the frozen selector)."""
    path = _tmp_png()
    args = ["-x", "-t", "png", "-D", str(screen_index(screen) + 1)]
    if _run(args, path) is None:
        raise CaptureError("Could not capture the screen")
    img = QImage(str(path))
    path.unlink(missing_ok=True)
    return img


def grab_rect(rect: QRect) -> QImage:
    """Live capture of a global rect (points)."""
    path = _tmp_png()
    args = ["-x", "-t", "png", "-R", f"{rect.x()},{rect.y()},{rect.width()},{rect.height()}"]
    if _run(args, path) is None:
        raise CaptureError("Could not capture the area")
    img = QImage(str(path))
    path.unlink(missing_ok=True)
    return img
