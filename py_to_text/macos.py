"""Thin PyObjC helpers. Everything degrades to a no-op if PyObjC is missing."""
from __future__ import annotations

import sys

try:
    import objc  # type: ignore
    from AppKit import (  # type: ignore
        NSApplication,
    )
    import Quartz  # type: ignore

    HAVE_OBJC = sys.platform == "darwin"
except Exception:  # pragma: no cover - non-mac / missing deps
    HAVE_OBJC = False

LEVELS = {
    "normal": 0,
    "floating": 3,
    "status": 25,
    "popup": 101,
    "screensaver": 1000,
}

CAN_JOIN_ALL_SPACES = 1 << 0
STATIONARY = 1 << 4
IGNORES_CYCLE = 1 << 6
FULLSCREEN_AUXILIARY = 1 << 8


def nswindow(widget):
    if not HAVE_OBJC:
        return None
    from PySide6.QtGui import QGuiApplication
    if QGuiApplication.platformName() != "cocoa":  # e.g. offscreen tests: winId() is not an NSView
        return None
    try:
        view = objc.objc_object(c_void_p=int(widget.winId()))
        return view.window()
    except Exception:
        return None


def float_window(widget, level: str | int = "floating", all_spaces: bool = True,
                 exclude_from_capture: bool = False, shadow: bool | None = None) -> None:
    """Raise a (shown) Qt window to a Cocoa window level and pin it to every Space."""
    win = nswindow(widget)
    if win is None:
        return
    try:
        lvl = LEVELS.get(level, level) if isinstance(level, str) else level
        if level == "desktop_icons":
            lvl = Quartz.CGWindowLevelForKey(Quartz.kCGDesktopIconWindowLevelKey) + 1
        win.setLevel_(lvl)
        if all_spaces:
            win.setCollectionBehavior_(CAN_JOIN_ALL_SPACES | STATIONARY | IGNORES_CYCLE | FULLSCREEN_AUXILIARY)
        win.setHidesOnDeactivate_(False)
        if exclude_from_capture:
            win.setSharingType_(0)  # NSWindowSharingNone
        if shadow is not None:
            win.setHasShadow_(bool(shadow))
            if shadow:
                win.invalidateShadow()
    except Exception:
        pass


def set_click_through(widget, enabled: bool) -> None:
    win = nswindow(widget)
    if win is not None:
        try:
            win.setIgnoresMouseEvents_(bool(enabled))
        except Exception:
            pass


def hide_dock_icon() -> None:
    if HAVE_OBJC:
        try:
            NSApplication.sharedApplication().setActivationPolicy_(1)  # Accessory
        except Exception:
            pass


def activate_app() -> None:
    if HAVE_OBJC:
        try:
            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        except Exception:
            pass


def has_screen_permission() -> bool:
    if not HAVE_OBJC:
        return True
    try:
        return bool(Quartz.CGPreflightScreenCaptureAccess())
    except Exception:
        return True


def request_screen_permission() -> bool:
    if not HAVE_OBJC:
        return True
    try:
        return bool(Quartz.CGRequestScreenCaptureAccess())
    except Exception:
        return True


# ---------------------------------------------------------------- SF Symbols

_sf_cache: dict = {}


def sf_symbol_png(name: str, rgba: tuple[int, int, int, int], point_size: float, box: int, scale: int = 2,
                  weight: float = 0.0) -> bytes | None:
    """Render an SF Symbol (tinted) into PNG bytes of box×box points at `scale`. None if unavailable."""
    if not HAVE_OBJC:
        return None
    key = (name, rgba, point_size, box, scale, weight)
    if key in _sf_cache:
        return _sf_cache[key]
    try:
        from AppKit import (NSBitmapImageRep, NSColor, NSGraphicsContext, NSImage, NSImageSymbolConfiguration,
                            NSRectFillUsingOperation)
        from Foundation import NSMakeRect
        img = NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, None)
        if img is None:
            _sf_cache[key] = None
            return None
        cfg = NSImageSymbolConfiguration.configurationWithPointSize_weight_scale_(point_size, weight, 2)
        img = img.imageWithSymbolConfiguration_(cfg) or img
        sz = img.size()
        px = box * scale
        rep = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(  # noqa: E501
            None, px, px, 8, 4, True, False, "NSDeviceRGBColorSpace", 0, 0)
        ctx = NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.setCurrentContext_(ctx)
        w, h = sz.width * scale, sz.height * scale
        if w > px or h > px:
            f = min(px / w, px / h)
            w, h = w * f, h * f
        rect = NSMakeRect((px - w) / 2, (px - h) / 2, w, h)
        img.drawInRect_(rect)
        NSColor.colorWithSRGBRed_green_blue_alpha_(rgba[0] / 255, rgba[1] / 255, rgba[2] / 255, rgba[3] / 255).set()
        NSRectFillUsingOperation(NSMakeRect(0, 0, px, px), 5)  # NSCompositingOperationSourceAtop
        NSGraphicsContext.restoreGraphicsState()
        data = rep.representationUsingType_properties_(4, None)  # NSBitmapImageFileTypePNG
        out = bytes(data) if data is not None else None
    except Exception:
        out = None
    _sf_cache[key] = out
    return out


# ---------------------------------------------------------------- noticing ⌘V, right-clicks on the menu-bar icon

def can_watch_keys(ask: bool = False) -> bool:
    """Whether macOS lets us see key presses in other apps (Accessibility). `ask` shows the system prompt."""
    if not HAVE_OBJC:
        return False
    try:
        import ctypes
        lib = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        fn = lib.AXIsProcessTrustedWithOptions
        fn.argtypes, fn.restype = [ctypes.c_void_p], ctypes.c_bool
        from Foundation import NSDictionary
        options = NSDictionary.dictionaryWithDictionary_({"AXTrustedCheckOptionPrompt": bool(ask)})
        return bool(fn(objc.pyobjc_id(options)))
    except Exception:
        return False


class PasteMonitor:
    """Calls back after ⌘V in another app. It looks at nothing but that one key combination."""

    KEY_DOWN_MASK, V, COMMAND, OTHERS = 1 << 10, 0x09, 1 << 20, (1 << 17) | (1 << 18) | (1 << 19)

    def __init__(self, on_paste):
        self.on_paste = on_paste
        self._monitor = None

    @property
    def active(self) -> bool:
        return self._monitor is not None

    def start(self) -> None:
        if not HAVE_OBJC or self._monitor is not None:
            return
        from AppKit import NSEvent

        def seen(event):
            if event.keyCode() == self.V and event.modifierFlags() & self.COMMAND \
                    and not event.modifierFlags() & self.OTHERS:
                self.on_paste()
        self._monitor = NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(self.KEY_DOWN_MASK, seen)

    def stop(self) -> None:
        if self._monitor is not None:
            from AppKit import NSEvent
            NSEvent.removeMonitor_(self._monitor)
            self._monitor = None


class StatusRightClick:
    """Right-clicking our menu-bar icon runs `callback` instead of opening the menu.

    The click is taken before AppKit handles it, so the menu never starts to open.
    """

    def __init__(self, enabled, callback):
        self._monitor = None
        if not HAVE_OBJC:
            return
        from AppKit import NSEvent

        def clicked(event):
            window = event.window()
            if window is None or "StatusBar" not in str(window.className()) or not enabled():
                return event
            if event.type() == 3:            # right mouse down; its mouse up is dropped as well
                callback()
            return None
        self._monitor = NSEvent.addLocalMonitorForEventsMatchingMask_handler_((1 << 3) | (1 << 4), clicked)

    def stop(self) -> None:
        if self._monitor is not None:
            from AppKit import NSEvent
            NSEvent.removeMonitor_(self._monitor)
            self._monitor = None
