"""PyToText application: menu-bar icon, global shortcuts and the capture → recognise → clipboard pipeline."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QRect, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon, QImage, QKeySequence
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QMessageBox, QSystemTrayIcon

from . import APP_NAME, __version__, icons, macos, ocr, updates
from .additive import AdditiveClipboard
from .capture import CaptureError, grab_rect
from .card import TextCard
from .config import ACTIONS, settings
from .hotkeys import HotkeyManager, parse
from .selector import SelectionSession
from .speech import Speaker
from .widgets import HUD

SERVER_NAME = f"py-to-text-{os.getuid()}"
SOUND = "/System/Library/Components/CoreAudio.component/Contents/SharedSupport/SystemSounds/system/Screen Capture.aif"
SCREEN_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"
RECENT = 6
COMMANDS = {
    "text": "capture_text", "lines": "capture_lines", "joined": "capture_joined", "previous": "capture_previous",
    "speak": "capture_speak", "stop": "stop_speaking",
}


def qt_sequence(sc: str) -> QKeySequence:
    """Display-only QKeySequence for a stored shortcut (PortableText: Meta=⌃, Ctrl=⌘ on macOS)."""
    parsed = parse(sc)
    if not parsed:
        return QKeySequence()
    mods, _code, label = parsed
    parts = [name for mask, name in ((0x1000, "Meta"), (0x0800, "Alt"), (0x0200, "Shift"), (0x0100, "Ctrl"))
             if mods & mask]
    key = {"↩": "Return", "⇥": "Tab", "←": "Left", "→": "Right", "↑": "Up", "↓": "Down"}.get(label, label)
    return QKeySequence.fromString("+".join(parts + [key]), QKeySequence.PortableText)


class PyToTextApp(QObject):
    def __init__(self, qapp: QApplication):
        super().__init__()
        self.qapp = qapp
        self.s = settings()
        macos.hide_dock_icon()
        self.hud = HUD()
        self.card = TextCard()
        self.card.copy_clicked.connect(self._copy_from_card)
        self.card.edit_clicked.connect(self.edit_text)
        self.card.speak_clicked.connect(self.toggle_reading)
        self.card.link_clicked.connect(self.open_link)
        self.additive = AdditiveClipboard()
        self.speaker = Speaker()
        self.hotkeys = HotkeyManager()
        self.paste = macos.PasteMonitor(lambda: QTimer.singleShot(400, self._pasted))
        self.keep: list = []             # strong refs for windows and background tasks
        self.recent: list[str] = []      # in memory only: gone when PyToText quits
        self.prefs = None
        self.collected_win = None
        self.import_panel = None
        self.updates = updates.UpdateCheck(self)
        self.updates.found.connect(self._update_found)
        self.updates.failed.connect(lambda msg: self.error("Could not check for updates", msg))
        self.busy = False                # the selector is on screen
        self.actions = {
            "capture_text": self.capture_text,
            "capture_joined": lambda: self.capture_text(line_breaks=False),
            "capture_lines": lambda: self.capture_text(line_breaks=True),
            "capture_previous": self.capture_previous,
            "capture_speak": lambda: self.capture_text(speak=True),
            "stop_speaking": self.speaker.stop,
            "toggle_additive": self.toggle_additive,
            "clear_additive": self.clear_additive,
        }
        self.tray = QSystemTrayIcon(icons.tray_icon(), self)
        self.tray.setToolTip(APP_NAME)
        self.menu = QMenu()
        self.menu.aboutToShow.connect(self._build_menu)
        self.tray.setContextMenu(self.menu)
        self._build_menu()
        self.tray.setVisible(self.s.get("general/show_icon"))
        self.right_click = macos.StatusRightClick(lambda: self.s.get("general/right_click"),
                                                  lambda: QTimer.singleShot(180, self.capture_text))
        self.register_hotkeys()
        self._watch_paste()
        self.s.changed.connect(self._setting_changed)

    # ------------------------------------------------------------ menu & shortcuts
    def register_hotkeys(self):
        self.hotkeys.unregister_all()
        for action_id, _title, _d in ACTIONS:
            sc = self.s.get(f"shortcuts/{action_id}")
            if sc:
                self.hotkeys.register(sc, self.actions[action_id])

    def _setting_changed(self, key: str):
        if key.startswith("shortcuts/"):
            self.register_hotkeys()
        elif key in ("additive/on", "additive/clear_on_paste"):
            self._watch_paste()
        elif key == "general/show_icon":
            self.tray.setVisible(self.s.get(key))

    def _build_menu(self):
        m = self.menu
        m.clear()

        def add(action_id, title):
            # let the menu finish closing before a capture starts
            a = m.addAction(title, lambda: QTimer.singleShot(180, self.actions[action_id]))
            a.setShortcut(qt_sequence(self.s.get(f"shortcuts/{action_id}")))
            a.setShortcutVisibleInContextMenu(True)
            return a

        def check(key, title):
            a = m.addAction(title)
            a.setCheckable(True)
            a.setChecked(self.s.get(key))
            a.toggled.connect(lambda on: self.s.set(key, on))
            return a

        titles = {action_id: title for action_id, title, _d in ACTIONS}
        for action_id in ("capture_text", "capture_joined", "capture_lines", "capture_previous", "capture_speak"):
            add(action_id, titles[action_id])
        m.actions()[3].setEnabled(self.previous_area() is not None)
        if self.speaker.speaking:
            add("stop_speaking", titles["stop_speaking"])
        m.addSeparator()
        m.addAction("Open Image or PDF…", self.open_file)
        on_clipboard = QApplication.clipboard().mimeData()       # None when the clipboard is empty
        m.addAction("Read Image on Clipboard", self.read_clipboard).setEnabled(
            on_clipboard is not None and on_clipboard.hasImage())
        m.addAction("Import from iPhone or iPad…", self.import_from_device)
        m.addSeparator()
        check("recognition/line_breaks", "Keep Line Breaks")
        check("speech/always", "Read Captures Aloud")
        a = check("additive/on", titles["toggle_additive"])
        a.setShortcut(qt_sequence(self.s.get("shortcuts/toggle_additive")))
        n = len(self.additive.items)
        if n or self.additive.can_undo:
            m.addAction(f"Show Collected Text ({n})…", self.open_collected)
            if n:
                add("clear_additive", titles["clear_additive"])
            else:
                m.addAction("Undo Clear", self.additive.undo_clear)
        if self.recent:
            m.addSeparator()
            m.addAction("Recent").setEnabled(False)
            for text in self.recent:
                line = " ".join(text.split())
                label = line if len(line) < 40 else line[:38] + "…"
                m.addAction(label.replace("&", "&&"), lambda t=text: self._copy_again(t))
            m.addAction("Clear Recent", self.recent.clear)
        m.addSeparator()
        m.addAction("Hide Menu Bar Icon", self.hide_icon)
        m.addAction("Check for Updates…", self.updates.start)
        m.addAction("Preferences…", self.open_preferences).setShortcut(QKeySequence("Ctrl+,"))
        m.addAction(f"Quit {APP_NAME}", self.quit)

    def hide_icon(self):
        macos.activate_app()
        box = QMessageBox(QMessageBox.Information, APP_NAME, "Hide the menu bar icon?")
        box.setInformativeText("Your shortcuts keep working. To bring the icon back, open PyToText again.")
        hide = box.addButton("Hide", QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is hide:
            self.s.set("general/show_icon", False)

    # ------------------------------------------------------------ captures
    def options(self, line_breaks: bool | None = None, speak: bool | None = None) -> dict:
        return {
            "line_breaks": self.s.get("recognition/line_breaks") if line_breaks is None else line_breaks,
            "speak": self.s.get("speech/always") if speak is None else speak,
            "additive": self.s.get("additive/on"),
        }

    def _allowed(self) -> bool:
        """macOS returns only the wallpaper without this permission, so check before showing the selector."""
        if macos.has_screen_permission():
            return True
        macos.request_screen_permission()
        self.error("Capture failed", "permission")
        return False

    def capture_text(self, line_breaks: bool | None = None, speak: bool | None = None):
        if self.busy or not self._allowed():
            return
        self.busy = True
        self.card.hide()
        try:
            SelectionSession(self.options(line_breaks, speak), self._area_done, self._unbusy).start()
        except CaptureError as exc:
            self.busy = False
            self.error("Capture failed", str(exc))

    def _unbusy(self):
        self.busy = False

    def _area_done(self, rect: QRect, _screen, img: QImage | None, options: dict):
        self.busy = False
        self.s.set("state/previous_area", f"{rect.x()},{rect.y()},{rect.width()},{rect.height()}")
        self._grab_and_read(rect, img, options)

    def _grab_and_read(self, rect: QRect, img: QImage | None, options: dict):
        try:
            img = img if img is not None else grab_rect(rect)
        except CaptureError as exc:
            self.error("Capture failed", str(exc))
            return
        self._shutter()
        self.read([img], options)

    def previous_area(self) -> QRect | None:
        """The last captured area, if it is still on a connected display."""
        try:
            x, y, w, h = (int(v) for v in self.s.get("state/previous_area").split(","))
        except ValueError:
            return None
        rect = QRect(x, y, w, h)
        return rect if any(s.geometry().contains(rect) for s in QGuiApplication.screens()) else None

    def capture_previous(self):
        if self.busy:
            return
        rect = self.previous_area()
        if rect is None:                 # nothing to repeat yet
            self.capture_text()
        elif self._allowed():
            self.card.hide()
            QTimer.singleShot(60, lambda: self._grab_and_read(rect, None, self.options()))

    def _shutter(self):
        if self.s.get("general/sound"):
            QProcess.startDetached("/usr/bin/afplay",
                                   [SOUND if os.path.exists(SOUND) else "/System/Library/Sounds/Tink.aiff"])

    # ------------------------------------------------------------ images from elsewhere
    def open_file(self):
        macos.activate_app()
        name, _ = QFileDialog.getOpenFileName(None, "Read Text from an Image or PDF", str(Path.home()),
                                              f"Images and PDFs ({ocr.IMAGE_TYPES})")
        if name:
            self.read_source(Path(name))

    def read_source(self, source: Path | bytes):
        try:
            images = ocr.load_images(source)
        except ocr.OCRError as exc:
            self.error("Could not read the file", str(exc))
            return
        self.read(images, self.options())

    def read_clipboard(self):
        img = QApplication.clipboard().image()
        if img.isNull():
            self.hud.message("No image on the clipboard", "alert")
        else:
            self.read([img], self.options())

    def import_from_device(self):
        if self.import_panel is None:
            from .continuity import ImportPanel
            self.import_panel = ImportPanel(lambda data: QTimer.singleShot(0, lambda: self.read_source(data)))
        self.import_panel.open()

    # ------------------------------------------------------------ pipeline
    def read(self, images: list[QImage], options: dict):
        task = ocr.RecognizeTask(images)
        self.keep.append(task)
        slow = QTimer(self, singleShot=True, interval=500)       # quick reads show no progress
        slow.timeout.connect(lambda: self.hud.message("Reading…", "text", timeout=120_000))
        slow.start()

        def finished():
            slow.stop()
            slow.deleteLater()
            self.hud.hide()
            self.keep.remove(task)

        def done(results: list[ocr.Result]):
            finished()
            self.deliver(results, options)

        def failed(message: str):
            finished()
            self.error("Could not read the text", message)
        task.signals.done.connect(done)
        task.signals.failed.connect(failed)
        task.start()

    def deliver(self, results: list[ocr.Result], options: dict):
        text = "\n\n".join(filter(None, (r.text(options["line_breaks"]) for r in results)))
        if not text:
            self.hud.message("No text found", "alert")
            return
        self.recent = [text, *(t for t in self.recent if t != text)][:RECENT]
        title = "Copied"
        copied = text
        if options["additive"]:
            copied = self.additive.add(text)
            title = f"Copied · {len(self.additive.items)} collected"
        QApplication.clipboard().setText(copied)
        link = results[0].link if len(results) == 1 else None
        if self.s.get("general/card"):
            self.card.present(text, title, link)
        if link and self.s.get("recognition/open_links"):
            self.open_link(link)
        if options["speak"]:
            self.speaker.speak(text)

    def open_link(self, link: str):
        if ocr.is_web_link(link):        # never other schemes: a code can hold anything
            QDesktopServices.openUrl(QUrl(link))

    def toggle_reading(self, text: str):
        if self.speaker.speaking:
            self.speaker.stop()
        else:
            self.speaker.speak(text)

    def _copy_from_card(self, text: str):
        QApplication.clipboard().setText(text)
        self.card.hide()

    def _copy_again(self, text: str):
        QApplication.clipboard().setText(text)
        self.hud.message("Copied")

    # ------------------------------------------------------------ additive clipboard
    def toggle_additive(self):
        on = not self.s.get("additive/on")
        self.s.set("additive/on", on)
        self.hud.message("Additive clipboard on" if on else "Additive clipboard off", "stack")

    def clear_additive(self):
        self.additive.clear()
        self.hud.message("Collected text cleared", "stack")

    def _watch_paste(self):
        if self.s.get("additive/on") and self.s.get("additive/clear_on_paste"):
            self.paste.start()
        else:
            self.paste.stop()

    def _pasted(self):
        """⌘V in another app. Clear only if what was pasted is the collected text."""
        if self.additive.items and QApplication.clipboard().text() == self.additive.text():
            self.additive.clear()

    # ------------------------------------------------------------ windows
    def _keep_window(self, win):
        self.keep.append(win)
        win.destroyed.connect(lambda: win in self.keep and self.keep.remove(win))
        win.open()

    def edit_text(self, text: str):
        from .text_window import EditWindow
        self.card.hide()
        self._keep_window(EditWindow(text, self.toggle_reading))

    def open_collected(self):
        from .text_window import CollectedWindow
        if self.collected_win is None:
            self.collected_win = CollectedWindow(self.additive)
            self.collected_win.destroyed.connect(lambda: setattr(self, "collected_win", None))
        self.collected_win.open()

    def _update_found(self, latest: str):
        if not updates.is_newer(latest):
            self.hud.message("PyToText is up to date")
            return
        macos.activate_app()
        box = QMessageBox(QMessageBox.Information, APP_NAME, f"PyToText {latest} is available.")
        box.setInformativeText(f"You have version {__version__}. To update, run git pull in the py-to-text folder, "
                               "then quit PyToText and open it again.")
        go = box.addButton("Open GitHub", QMessageBox.AcceptRole)
        box.addButton("Later", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is go:
            QDesktopServices.openUrl(QUrl(updates.REPO_URL))

    def open_preferences(self):
        from .preferences import Preferences
        if self.prefs is None:
            self.prefs = Preferences(self)
            self.prefs.destroyed.connect(lambda: setattr(self, "prefs", None))
        self.prefs.open()

    def error(self, title: str, message: str):
        macos.activate_app()
        if message == "permission":
            box = QMessageBox(QMessageBox.Warning, APP_NAME, "PyToText needs Screen Recording permission.")
            box.setInformativeText("Open System Settings → Privacy & Security → Screen & System Audio Recording and "
                                   "turn on PyToText (or your terminal, if you started it there). Then quit "
                                   "PyToText and open it again.")
            go = box.addButton("Open System Settings", QMessageBox.AcceptRole)
            box.addButton(QMessageBox.Cancel)
            box.exec()
            if box.clickedButton() is go:
                QDesktopServices.openUrl(QUrl(SCREEN_URL))
            return
        QMessageBox.warning(None, f"{APP_NAME} — {title}", message)

    def handle_command(self, cmd: str):
        cmd = cmd.strip()
        if cmd in COMMANDS:
            QTimer.singleShot(0, self.actions[COMMANDS[cmd]])
        elif cmd == "show":              # opened again while running: bring a hidden icon back
            self.s.set("general/show_icon", True)
        elif cmd == "prefs":
            self.open_preferences()
        elif cmd.startswith("open "):
            self.read_source(Path(cmd[5:]))
        elif cmd == "quit":
            self.quit()

    def quit(self):
        self.speaker.stop()
        self.paste.stop()
        self.right_click.stop()
        self.hotkeys.unregister_all()
        self.tray.hide()
        self.qapp.quit()


# ---------------------------------------------------------------- entry point

def _send_to_running(command: str) -> bool:
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if not sock.waitForConnected(400):
        return False
    sock.write(command.encode())
    sock.flush()
    sock.waitForBytesWritten(1000)
    sock.disconnectFromServer()
    return True


def _receive_commands(name: str, handle) -> QLocalServer:
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    server.listen(name)

    def incoming():
        conn = server.nextPendingConnection()

        def read():
            cmd = bytes(conn.readAll()).decode(errors="ignore")
            # Not from in here: a command may open a dialog, and the connection is gone by the time it closes.
            QTimer.singleShot(0, lambda: handle(cmd))
        conn.readyRead.connect(read)
        conn.disconnected.connect(conn.deleteLater)
    server.newConnection.connect(incoming)
    return server


def print_text(files: list[str], line_breaks: bool) -> int:
    """`--ocr`: read files and print their text, without the menu-bar app."""
    status = 0
    for name in files:
        try:
            for img in ocr.load_images(Path(name)):
                print(ocr.recognize_with_settings(img).text(line_breaks))
        except ocr.OCRError as exc:
            print(f"{name}: {exc}", file=sys.stderr)
            status = 1
    return status


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="py-to-text", description="PyToText — copy text from anything on your screen")
    parser.add_argument("--capture", choices=sorted(COMMANDS), help="trigger an action in the running PyToText")
    parser.add_argument("--open", metavar="FILE", help="read an image or PDF and copy its text")
    parser.add_argument("--ocr", metavar="FILE", nargs="+", help="print the text of images or PDFs and exit")
    parser.add_argument("--join", action="store_true", help="with --ocr: join lines into paragraphs")
    parser.add_argument("--prefs", action="store_true", help="open Preferences")
    parser.add_argument("--quit", action="store_true", help="quit the running PyToText")
    args = parser.parse_args(argv)

    QApplication.setApplicationName(APP_NAME)
    QApplication.setOrganizationName(APP_NAME)
    if args.ocr:
        from PySide6.QtGui import QGuiApplication as Gui
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        _gui = Gui.instance() or Gui(sys.argv[:1])
        return print_text(args.ocr, line_breaks=not args.join)

    command = (args.capture or ("prefs" if args.prefs else None) or ("quit" if args.quit else None)
               or (f"open {os.path.abspath(args.open)}" if args.open else None))
    qapp = QApplication(sys.argv[:1])
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setWindowIcon(QIcon(icons.app_icon_pixmap(256)))

    if _send_to_running(command or "show"):
        return 0
    if command == "quit":
        return 0
    if not QSystemTrayIcon.isSystemTrayAvailable():
        print("PyToText needs a menu bar (system tray).", file=sys.stderr)
        return 1

    if not os.environ.get("PY_TO_TEXT_AT_LOGIN"):
        settings().set("general/show_icon", True)        # opening the app always brings the icon back
    app = PyToTextApp(qapp)
    QLocalServer.removeServer(SERVER_NAME)
    app.commands = _receive_commands(SERVER_NAME, app.handle_command)
    if command:
        QTimer.singleShot(400, lambda: app.handle_command(command))
    elif not macos.has_screen_permission():
        macos.request_screen_permission()
    print(f"{APP_NAME} is running in the menu bar.", flush=True)
    return qapp.exec()
