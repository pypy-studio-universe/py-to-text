"""The app without a screen: options, clipboard, card, menu, selector and preferences."""
import stat
import time

import pytest
from PySide6.QtCore import QEvent, QPointF, QRect, Qt
from PySide6.QtGui import QImage, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication

from py_to_text import app as app_module, macos, ocr, preferences, speech
from py_to_text.additive import AdditiveClipboard
from py_to_text.config import ACTIONS, settings
from py_to_text.hotkeys import describe
from py_to_text.layout import Line
from py_to_text.selector import SelectionSession


class FakeSpeaker:
    def __init__(self):
        self.said, self.speaking = [], False

    def speak(self, text):
        self.said.append(text)
        self.speaking = True

    def stop(self):
        self.speaking = False


@pytest.fixture
def app(qapp, monkeypatch):
    monkeypatch.setattr(app_module, "Speaker", FakeSpeaker)
    monkeypatch.setattr(app_module.HotkeyManager, "register", lambda *a: True)
    monkeypatch.setattr(macos, "hide_dock_icon", lambda: None)
    monkeypatch.setattr(macos, "activate_app", lambda: None)
    monkeypatch.setattr(macos, "has_screen_permission", lambda: True)
    opened = []
    monkeypatch.setattr(app_module.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    a = app_module.PyToTextApp(qapp)
    a.opened = opened
    monkeypatch.setattr(a, "_shutter", lambda: None)
    yield a
    a.paste.stop()
    a.card.hide()
    a.hud.hide()
    a.tray.hide()


def result(*texts, codes=()):
    return ocr.Result([Line(t, 10, 10 + 28 * i, 300, 20) for i, t in enumerate(texts)], list(codes))


def clip():
    return QApplication.clipboard().text()


def menu_titles(app):
    app._build_menu()
    return [a.text() for a in app.menu.actions() if a.text()]


def test_capture_only_copies_by_default(app):
    app.deliver([result("one", "two")], app.options())
    assert clip() == "one\ntwo"
    assert not app.card.isVisible() and not app.hud.isVisible()


def test_card_is_optional(app):
    settings().set("general/card", True)
    app.deliver([result("one", "two")], app.options())
    assert clip() == "one\ntwo"
    assert app.card.isVisible() and app.card.title == "Copied" and app.card.text == "one\ntwo"


def test_line_break_shortcuts_override_the_setting(app):
    app.deliver([result("one", "two")], app.options(line_breaks=False))
    assert clip() == "one two"
    settings().set("recognition/line_breaks", False)
    app.deliver([result("one", "two")], app.options())
    assert clip() == "one two"
    app.deliver([result("one", "two")], app.options(line_breaks=True))
    assert clip() == "one\ntwo"


def test_nothing_found_leaves_the_clipboard_alone(app):
    QApplication.clipboard().setText("mine")
    app.deliver([ocr.Result()], app.options())
    assert clip() == "mine" and not app.card.isVisible() and app.hud.isVisible()


def test_additive_clipboard(app):
    settings().set("general/card", True)
    settings().set("additive/on", True)
    app.deliver([result("one")], app.options())
    app.deliver([result("two")], app.options())
    assert clip() == "one\ntwo" and app.card.title == "Copied · 2 collected" and app.card.text == "two"
    settings().set("additive/separator", "blank")
    assert app.additive.text() == "one\n\ntwo"
    assert "Show Collected Text (2)…" in menu_titles(app)
    app.clear_additive()
    assert "Undo Clear" in menu_titles(app)
    app.additive.undo_clear()
    assert app.additive.items == ["one", "two"]


def test_collected_text_survives_a_restart_and_is_private(tmp_path):
    path = tmp_path / "deep" / "c.json"
    AdditiveClipboard(path).add("giữ lại")
    assert AdditiveClipboard(path).items == ["giữ lại"]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    again = AdditiveClipboard(path)
    again.clear()
    assert not path.exists()


def test_damaged_collected_file(tmp_path):
    (tmp_path / "c.json").write_text("{broken")
    assert AdditiveClipboard(tmp_path / "c.json").items == []


def test_paste_clears_only_the_collected_text(app):
    settings().set("additive/on", True)
    app.deliver([result("one")], app.options())
    QApplication.clipboard().setText("something else")
    app._pasted()
    assert app.additive.items == ["one"]
    QApplication.clipboard().setText("one")
    app._pasted()
    assert app.additive.items == []


def test_paste_is_watched_only_when_needed(app, monkeypatch):
    calls = []
    monkeypatch.setattr(app.paste, "start", lambda: calls.append("start"))
    monkeypatch.setattr(app.paste, "stop", lambda: calls.append("stop"))
    settings().set("additive/clear_on_paste", True)
    settings().set("additive/on", True)
    settings().set("additive/on", False)
    assert calls == ["stop", "start", "stop"]


def test_links_open_only_when_asked(app):
    settings().set("general/card", True)
    r = result(codes=["https://example.com"])
    app.deliver([r], app.options())
    assert app.opened == [] and app.card.link == "https://example.com" and not app.card.link_btn.isHidden()
    settings().set("recognition/open_links", True)
    app.deliver([r], app.options())
    assert app.opened == ["https://example.com"]
    app.deliver([result(codes=["file:///etc/passwd"])], app.options())
    assert len(app.opened) == 1 and app.card.link_btn.isHidden()


def test_reading_aloud(app):
    app.deliver([result("quiet")], app.options())
    app.deliver([result("loud")], app.options(speak=True))
    assert app.speaker.said == ["loud"]
    assert "Stop Reading" in menu_titles(app)
    app.toggle_reading("loud")
    assert not app.speaker.speaking


def test_speech_rate():
    assert speech.rate_for(100) == 0.5
    assert speech.rate_for(50) == 0.25
    assert 0.5 < speech.rate_for(150) < speech.rate_for(200) < 0.7


def test_recent_is_short_and_has_no_repeats(app):
    for i in range(9):
        app.deliver([result(f"text {i}")], app.options())
    app.deliver([result("text 5")], app.options())
    assert app.recent == ["text 5", "text 8", "text 7", "text 6", "text 4", "text 3"]


def test_previous_area(app, monkeypatch):
    assert app.previous_area() is None
    screen = QApplication.primaryScreen().geometry()
    settings().set("state/previous_area", "10,10,100,50")
    assert app.previous_area() == QRect(10, 10, 100, 50)
    settings().set("state/previous_area", f"{screen.right() + 500},10,100,50")      # that display is gone
    assert app.previous_area() is None


def test_no_permission_shows_help_instead_of_the_selector(app, monkeypatch):
    seen = []
    monkeypatch.setattr(macos, "has_screen_permission", lambda: False)
    monkeypatch.setattr(macos, "request_screen_permission", lambda: False)
    monkeypatch.setattr(app, "error", lambda *a: seen.append(a[1]))
    app.capture_text()
    assert seen == ["permission"] and not app.busy


def test_image_to_clipboard_end_to_end(app, qapp):
    from tests.test_ocr import picture
    app.read([picture("From image to clipboard")], app.options())
    end = time.time() + 20
    while app.keep and time.time() < end:
        qapp.processEvents()
        time.sleep(0.01)
    assert clip() == "From image to clipboard"


def test_menu(app):
    titles = menu_titles(app)
    for want in ("Capture Text", "Capture Without Line Breaks", "Capture Previous Area", "Open Image or PDF…",
                 "Import from iPhone or iPad…", "Keep Line Breaks", "Additive Clipboard", "Preferences…"):
        assert want in titles


def test_hidden_icon_returns_when_opened_again(app):
    settings().set("general/show_icon", False)
    assert not app.tray.isVisible()
    app.handle_command("show")
    assert settings().get("general/show_icon")


def test_long_text_is_shortened_on_the_card(app):
    app.card.present("word " * 400, "Copied")
    assert len(app.card._lines) == 6 and app.card._lines[-1].endswith("…")


def test_default_shortcuts_are_unique_and_allowed():
    used = [d for _i, _t, d in ACTIONS if d]
    assert len(used) == len(set(used))
    assert all(describe(d).startswith("⌃⇧") for d in used)
    assert not {describe(d)[-1] for d in used} & set("34567890")       # PyShot's defaults


def test_selector_switches_and_result(qapp, monkeypatch):
    settings().set("advanced/freeze", False)
    monkeypatch.setattr(macos, "activate_app", lambda: None)
    got = []
    s = SelectionSession({"line_breaks": True, "additive": False, "speak": False}, lambda *a: got.append(a))
    s.start()
    w = s.windows[0]
    w.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_L, Qt.NoModifier))
    w.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_S, Qt.ControlModifier))

    def mouse(kind, x, y):
        return QMouseEvent(kind, QPointF(x, y), QPointF(x, y), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    w.mousePressEvent(mouse(QEvent.MouseButtonPress, 20, 30))
    w.mouseMoveEvent(mouse(QEvent.MouseMove, 120, 90))
    w.mouseReleaseEvent(mouse(QEvent.MouseButtonRelease, 120, 90))
    end = time.time() + 3
    while not got and time.time() < end:
        qapp.processEvents()
        time.sleep(0.01)
    rect, _screen, img, options = got[0]
    assert (rect.width(), rect.height()) == (101, 61) and img is None
    assert options == {"line_breaks": False, "additive": False, "speak": True}
    assert settings().get("recognition/line_breaks")        # the switch was for this capture only


def test_preferences_pages(app, monkeypatch, tmp_path):
    monkeypatch.setattr(preferences, "LAUNCH_AGENT", tmp_path / "agent.plist")
    p = preferences.Preferences(app)
    assert p.stack.count() == len(preferences.PAGES) == 7
    preferences.set_launch_at_login(True)
    assert (tmp_path / "agent.plist").exists()
    preferences.set_launch_at_login(False)
    assert not (tmp_path / "agent.plist").exists()


def test_screenshot_helpers_do_not_leave_files(monkeypatch, tmp_path):
    from py_to_text import capture
    made = []

    def fake(args, out, timeout=30):
        QImage(4, 4, QImage.Format_RGB32).save(str(out))
        made.append(out)
        return out
    monkeypatch.setattr(capture, "_run", fake)
    assert capture.grab_rect(QRect(0, 0, 4, 4)).width() == 4
    assert made and not made[0].exists()


def test_drag_over_a_frozen_screen_to_clipboard(app, qapp, monkeypatch):
    """The whole path: shortcut, frozen Retina screen, drag, crop, recognition, clipboard, remembered area."""
    from PySide6.QtGui import QPainter
    from py_to_text import selector
    from tests.test_ocr import picture
    size = qapp.primaryScreen().geometry().size() * 2
    screen = QImage(size, QImage.Format_RGB32)
    screen.fill(Qt.white)
    p = QPainter(screen)
    p.drawImage(200, 200, picture("Wanted text", w=500, h=100))
    p.drawImage(200, 600, picture("Not this", w=500, h=100))
    p.end()
    monkeypatch.setattr(selector, "grab_screen", lambda _s: screen)
    sessions = []
    start = SelectionSession.start
    monkeypatch.setattr(SelectionSession, "start", lambda s: (sessions.append(s), start(s)))
    app.capture_text()
    w = sessions[0].windows[0]

    def mouse(kind, x, y):
        return QMouseEvent(kind, QPointF(x, y), QPointF(x, y), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    w.mousePressEvent(mouse(QEvent.MouseButtonPress, 95, 95))
    w.mouseMoveEvent(mouse(QEvent.MouseMove, 360, 160))
    w.mouseReleaseEvent(mouse(QEvent.MouseButtonRelease, 360, 160))
    end = time.time() + 20
    while not app.recent and time.time() < end:
        qapp.processEvents()
        time.sleep(0.01)
    assert clip() == "Wanted text" and not app.busy
    assert app.previous_area() == QRect(95, 95, 266, 66)


def test_versions():
    from py_to_text.updates import find_version, is_newer
    assert find_version('"""x"""\n\n__version__ = "1.10.0"\nAPP = 1') == "1.10.0"
    assert find_version("<html>404</html>") is None
    assert is_newer("1.10.0", "1.9.3") and is_newer("2", "1.9")
    assert not is_newer("1.0.0", "1.0") and not is_newer("0.9", "1.0.0")


def test_update_messages(app, monkeypatch):
    shown = []
    monkeypatch.setattr(app.hud, "message", lambda text, *a, **k: shown.append(text))
    monkeypatch.setattr(app_module.QMessageBox, "exec", lambda box: shown.append(box.text()))
    app._update_found("0.0.1")
    app._update_found("99.0")
    assert shown == ["PyToText is up to date", "PyToText 99.0 is available."]
    assert "Check for Updates…" in menu_titles(app)


def test_update_check_without_a_connection(qapp):
    from py_to_text.updates import UpdateCheck
    got = []
    check = UpdateCheck(url="http://127.0.0.1:9/nothing")
    check.failed.connect(got.append)
    check.start()
    end = time.time() + 12
    while not got and time.time() < end:
        qapp.processEvents()
        time.sleep(0.01)
    assert "could not reach GitHub" in got[0] and not check.running
