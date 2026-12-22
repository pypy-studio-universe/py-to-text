"""Real recognition with Apple's Vision framework. macOS only."""
import sys

import pytest
from PySide6.QtCore import QMarginsF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPageSize, QPainter, QPdfWriter

from py_to_text import ocr
from py_to_text.app import main

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="needs macOS")


def picture(text, w=900, h=220, size=34, fg="black", bg="white", family="Helvetica Neue"):
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(QColor(bg))
    p = QPainter(img)
    f = QFont(family)
    f.setPixelSize(size)
    p.setFont(f)
    p.setPen(QColor(fg))
    p.drawText(QRectF(24, 20, w - 48, h - 40), Qt.AlignLeft | Qt.AlignTop, text)
    p.end()
    return img


def code(payload, kind="CIQRCodeGenerator", scale=8):
    import Quartz
    from Foundation import NSData
    raw = payload.encode()
    gen = Quartz.CIFilter.filterWithName_(kind)
    gen.setDefaults()
    gen.setValue_forKey_(NSData.dataWithBytes_length_(raw, len(raw)), "inputMessage")
    out = gen.valueForKey_("outputImage").imageByApplyingTransform_(Quartz.CGAffineTransformMakeScale(scale, scale))
    cg = Quartz.CIContext.context().createCGImage_fromRect_(out, out.extent())
    from AppKit import NSBitmapImageRep
    png = NSBitmapImageRep.alloc().initWithCGImage_(cg).representationUsingType_properties_(4, None)
    img = QImage.fromData(bytes(png))
    page = QImage(img.width() + 120, img.height() + 120, QImage.Format_RGB32)
    page.fill(Qt.white)
    p = QPainter(page)
    p.drawImage(60, 60, img)
    p.end()
    return page


def test_reads_lines():
    r = ocr.recognize(picture("Copy text from\nanything on screen"))
    assert r.text(True) == "Copy text from\nanything on screen"
    assert r.text(False) == "Copy text from anything on screen"


def test_reads_light_text_on_dark():
    assert ocr.recognize(picture("Dark mode works too", fg="#EEE", bg="#1E1E22")).text() == "Dark mode works too"


def test_reads_a_tiny_selection():
    assert ocr.recognize(picture("Save", w=100, h=56, size=13)).text() == "Save"


@pytest.mark.parametrize("text, lang", [
    ("Tiếng Việt có nhiều dấu thanh", "vi-VT"), ("Größe und Übung für alle", "de-DE"),
    ("今日はいい天気ですね", "ja-JP"), ("Привет, как дела сегодня", "ru-RU")])
def test_languages(text, lang):
    if lang not in ocr.supported_languages():
        pytest.skip(f"{lang} needs a newer macOS")
    got = ocr.recognize(picture(text), language=lang).text()
    assert got.replace(" ", "") == text.replace(" ", "")


def test_language_is_detected_without_choosing_it():
    if "vi-VT" not in ocr.supported_languages():
        pytest.skip("needs a newer macOS")
    assert ocr.recognize(picture("Tiếng Việt có nhiều dấu thanh")).text() == "Tiếng Việt có nhiều dấu thanh"


def test_qr_code():
    r = ocr.recognize(code("https://example.com/menu?table=7"))
    assert r.text() == "https://example.com/menu?table=7"
    assert r.link == "https://example.com/menu?table=7"
    assert ocr.recognize(code("https://example.com"), codes=False).codes == []


def test_barcode():
    assert ocr.recognize(code("PYTOTEXT-2026", "CICode128BarcodeGenerator", 4)).codes == ["PYTOTEXT-2026"]


def test_only_web_links_can_be_opened():
    assert ocr.is_web_link("https://example.com/a?b=c") and ocr.is_web_link("HTTP://EXAMPLE.COM")
    for bad in ("file:///etc/passwd", "javascript:alert(1)", "tel:123", "WIFI:S:home;;", "https://", "see https://a.b"):
        assert not ocr.is_web_link(bad)
    assert ocr.Result(codes=["https://a.example", "https://b.example"]).link is None


def test_digits_under_a_barcode_are_not_repeated():
    lines = [ocr.Line("4 006381 333931", 0, 100, 90, 10), ocr.Line("Pens", 0, 0, 40, 10)]
    kept = ocr._without_code_noise(lines, [(0, 20, 100, 70)], ["4006381333931"])
    assert [ln.text for ln in kept] == ["Pens"]


def test_custom_words():
    assert ocr.custom_words("PyShot\n PyPaste ,PyShot\n\n") == ["PyShot", "PyPaste"]
    assert "PyShot" in ocr.recognize(picture("PyShot"), words=["PyShot"]).text()


def test_blank_image_has_no_text():
    assert ocr.recognize(picture("")).text() == ""


def make_pdf(path, pages):
    w = QPdfWriter(str(path))
    w.setPageSize(QPageSize(QPageSize.A5))
    w.setPageMargins(QMarginsF(15, 15, 15, 15))
    p = QPainter(w)
    f = QFont("Helvetica Neue")
    f.setPointSize(20)
    for i, text in enumerate(pages):
        if i:
            w.newPage()
        p.setFont(f)
        p.drawText(QRectF(0, 0, w.width(), w.height()), Qt.AlignLeft | Qt.AlignTop, text)
    p.end()


def test_pdf_pages(tmp_path):
    make_pdf(tmp_path / "two.pdf", ["First page", "Second page"])
    images = ocr.load_images(tmp_path / "two.pdf")
    assert [ocr.recognize(i).text() for i in images] == ["First page", "Second page"]


def test_unreadable_files(tmp_path):
    (tmp_path / "x.png").write_text("not an image")
    with pytest.raises(ocr.OCRError, match="not an image or PDF"):
        ocr.load_images(tmp_path / "x.png")
    with pytest.raises(ocr.OCRError, match="could not be opened"):
        ocr.load_images(tmp_path / "missing.png")


def test_command_line(tmp_path, capsys):
    picture("Hello from\nthe terminal").save(str(tmp_path / "a.png"))
    assert main(["--ocr", str(tmp_path / "a.png"), "--join"]) == 0
    assert capsys.readouterr().out == "Hello from the terminal\n"
    assert main(["--ocr", str(tmp_path / "missing.png")]) == 1
