"""Settings, defaults and well-known paths."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Signal

APP_SUPPORT = Path.home() / "Library" / "Application Support" / "PyToText"
COLLECTED_FILE = APP_SUPPORT / "additive-clipboard.json"

# Carbon modifier masks (what hotkeys.py registers)
CMD, SHIFT, OPT, CTRL = 0x0100, 0x0200, 0x0800, 0x1000

# mac virtual key codes for the default shortcuts: the number-row keys PyShot leaves free
KC = {"1": 0x12, "2": 0x13, "`": 0x32, "-": 0x1B, "=": 0x18}


def _sc(key: str, mods: int = CTRL | SHIFT) -> str:
    """Shortcut string: '<carbon mods>:<keycode>:<label>'."""
    return f"{mods}:{KC[key]}:{key}"


ACTIONS = [
    # id, menu title, default shortcut ('' = none until the user records one)
    ("capture_text", "Capture Text", _sc("2")),
    ("capture_joined", "Capture Without Line Breaks", _sc("1")),
    ("capture_lines", "Capture With Line Breaks", ""),
    ("capture_previous", "Capture Previous Area", _sc("`")),
    ("capture_speak", "Capture and Read Aloud", _sc("-")),
    ("stop_speaking", "Stop Reading", _sc("=")),
    ("toggle_additive", "Additive Clipboard", ""),
    ("clear_additive", "Clear Additive Clipboard", ""),
]

DEFAULTS: dict[str, object] = {
    # General
    "general/sound": True,
    "general/card": False,            # show the captured text on a card; off = just copy it
    "general/card_position": "left",  # left | right
    "general/card_seconds": 6,        # 0 = until closed
    "general/right_click": True,      # right-click the menu-bar icon to capture
    "general/show_icon": True,
    "general/login": False,
    # Recognition
    "recognition/line_breaks": True,
    "recognition/auto_language": True,
    "recognition/language": "en-US",
    "recognition/custom_words": "",   # one per line
    "recognition/codes": True,        # QR codes and barcodes
    "recognition/open_links": False,
    # Speech
    "speech/always": False,
    "speech/rate": 100,               # percent of the normal speed
    "speech/voice": "",               # '' = match the language of the text
    # Additive clipboard
    "additive/on": False,
    "additive/separator": "line",     # line | blank | space
    "additive/clear_on_paste": False,
    # Advanced
    "advanced/crosshair": True,
    "advanced/magnifier": True,
    "advanced/freeze": True,
    # Remembered, not shown
    "state/previous_area": "",        # 'x,y,w,h' in global points
}
for _id, _title, _sc_default in ACTIONS:
    DEFAULTS[f"shortcuts/{_id}"] = _sc_default


class Settings(QObject):
    """Typed wrapper around QSettings. Emits `changed(key)` on every write."""

    changed = Signal(str)

    def __init__(self):
        super().__init__()
        # the (org, app) constructor always uses the native plist; pass the format so tests can redirect it
        self._q = QSettings(QSettings.defaultFormat(), QSettings.UserScope, "PyToText", "PyToText")

    def get(self, key: str):
        default = DEFAULTS.get(key)
        value = self._q.value(key, default)
        if value is None:
            return default
        if isinstance(default, bool):
            if isinstance(value, str):
                return value.lower() in ("1", "true", "yes")
            return bool(value)
        if isinstance(default, int):
            try:
                return int(value)
            except (TypeError, ValueError):
                return default
        return value

    def set(self, key: str, value) -> None:
        if self.get(key) == value:
            return
        self._q.setValue(key, value)
        self._q.sync()
        self.changed.emit(key)

    def reset(self, prefix: str) -> None:
        for key in DEFAULTS:
            if key.startswith(prefix):
                self._q.remove(key)
                self.changed.emit(key)
        self._q.sync()


_settings: Settings | None = None


def settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
