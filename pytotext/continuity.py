"""Import a photo or scan from a nearby iPhone or iPad (Continuity Camera).

AppKit offers "Take Photo" and "Scan Documents" only to a native view that says it accepts images, so
this small panel is made with AppKit instead of Qt. macOS fills its menu with the devices it finds.
"""
from __future__ import annotations

from . import macos

_classes: dict = {}


def _view_class():
    """Defined on first use: an Objective-C class can only be registered once per process."""
    if "view" in _classes:
        return _classes["view"]
    import objc
    from AppKit import NSImage, NSView

    class PyToTextImportView(NSView):
        def acceptsFirstResponder(self):
            return True

        @objc.typedSelector(b"@@:@@")
        def validRequestorForSendType_returnType_(self, send_type, return_type):
            if return_type is not None and (return_type in NSImage.imageTypes() or return_type == "com.adobe.pdf"):
                return self
            return objc.super(PyToTextImportView, self).validRequestorForSendType_returnType_(send_type, return_type)

        @objc.typedSelector(b"Z@:@")
        def readSelectionFromPasteboard_(self, pasteboard):
            for kind in ("com.adobe.pdf", "public.jpeg", "public.heic", "public.png", "public.tiff"):
                data = pasteboard.dataForType_(kind)
                if data is not None and data.length():
                    self.on_image(bytes(data))
                    return True
            image = NSImage.alloc().initWithPasteboard_(pasteboard)
            if image is None or image.TIFFRepresentation() is None:
                return False
            self.on_image(bytes(image.TIFFRepresentation()))
            return True

        @objc.typedSelector(b"v@:@")
        def chooseDevice_(self, sender):
            self.window().makeFirstResponder_(self)
            self.device_menu.popUpMenuPositioningItem_atLocation_inView_(None, (0, sender.frame().size.height + 4),
                                                                         sender)
    _classes["view"] = PyToTextImportView
    return PyToTextImportView


class ImportPanel:
    """`on_image(bytes)` gets a photo (JPEG, HEIC…) or a scan (PDF)."""

    def __init__(self, on_image):
        from AppKit import (NSBackingStoreBuffered, NSButton, NSFont, NSMakeRect, NSMenu, NSMenuItem, NSPanel,
                            NSTextField)
        w, h = 400, 170
        self.panel = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, w, h), 1 | 2, NSBackingStoreBuffered, False)        # titled, closable
        self.panel.setTitle_("Import from iPhone or iPad")
        self.panel.setReleasedWhenClosed_(False)
        self.panel.setHidesOnDeactivate_(False)
        self.view = _view_class().alloc().initWithFrame_(NSMakeRect(0, 0, w, h))

        def received(data: bytes):
            self.panel.orderOut_(None)
            on_image(data)
        self.view.on_image = received

        label = NSTextField.wrappingLabelWithString_(
            "Click Choose Device, then take a photo or scan a document on your iPhone or iPad. The text is copied "
            "when it arrives.\n\nBoth devices need Wi-Fi and Bluetooth on, and the same Apple Account.")
        label.setFont_(NSFont.systemFontOfSize_(13))
        label.setFrame_(NSMakeRect(20, 62, w - 40, h - 78))
        self.view.addSubview_(label)

        menu = NSMenu.alloc().init()
        item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Import from iPhone or iPad", None, "")
        item.setIdentifier_("NSMenuItemImportFromDeviceIdentifier")
        menu.addItem_(item)
        self.view.device_menu = menu
        button = NSButton.buttonWithTitle_target_action_("Choose Device", self.view, "chooseDevice:")
        button.setFrame_(NSMakeRect(w - 150, 16, 134, 32))
        button.setKeyEquivalent_("\r")
        self.view.addSubview_(button)
        self.panel.setContentView_(self.view)

    def open(self):
        self.panel.center()
        macos.activate_app()
        self.panel.makeKeyAndOrderFront_(None)
        self.panel.makeFirstResponder_(self.view)
