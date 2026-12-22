"""Additive clipboard: collect several captures and paste them together. Survives a restart."""
from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from . import config

SEPARATORS = {"line": "\n", "blank": "\n\n", "space": " "}


class AdditiveClipboard(QObject):
    changed = Signal()

    def __init__(self, path: Path | None = None):
        super().__init__()
        self.path = Path(path or config.COLLECTED_FILE)
        self.items: list[str] = []
        self._cleared: list[str] = []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.items = [str(x) for x in data] if isinstance(data, list) else []
        except (OSError, ValueError):
            pass

    def add(self, text: str) -> str:
        """Append a capture and return everything collected so far."""
        self.items.append(text)
        self._save()
        return self.text()

    def text(self) -> str:
        return SEPARATORS.get(config.settings().get("additive/separator"), "\n").join(self.items)

    def clear(self) -> None:
        if self.items:
            self._cleared, self.items = self.items, []
            self._save()

    @property
    def can_undo(self) -> bool:
        return bool(self._cleared)

    def undo_clear(self) -> None:
        """Bring back what the last Clear removed, in front of anything collected since."""
        if self._cleared:
            self.items, self._cleared = self._cleared + self.items, []
            self._save()

    def _save(self) -> None:
        try:
            if self.items:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)      # only this user can read it
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(self.items, fh, ensure_ascii=False, indent=1)
                os.replace(tmp, self.path)
            else:
                self.path.unlink(missing_ok=True)
        except OSError:
            pass
        self.changed.emit()
