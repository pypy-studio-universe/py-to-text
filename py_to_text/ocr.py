"""On-device text, QR and barcode recognition with Apple's Vision framework. Nothing leaves the Mac."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QImage, QPainter

from . import vertical
from .config import settings
from .layout import Line, compose, is_vertical

MIN_SIDE = 80            # Vision misses text in very small images, so those get a margin
MAX_PDF_PAGES = 50
IMAGE_TYPES = "*.png *.jpg *.jpeg *.gif *.tiff *.tif *.heic *.bmp *.webp *.pdf"


class OCRError(RuntimeError):
    pass


@dataclass
class Result:
    lines: list[Line] = field(default_factory=list)
    codes: list[str] = field(default_factory=list)
    columns: bool = False        # each line was a column of vertical text

    def text(self, line_breaks: bool = True) -> str:
        if self.columns and not line_breaks:
            return "".join(ln.text.strip() for ln in self.lines)
        return "\n".join(filter(None, [compose(self.lines, line_breaks), *self.codes]))

    @property
    def link(self) -> str | None:
        """The web link in a scanned code, if there is exactly one."""
        links = [c for c in self.codes if is_web_link(c)]
        return links[0] if len(links) == 1 else None


def is_web_link(text: str) -> bool:
    return bool(re.fullmatch(r"https?://[^\s/]+\S*", text.strip(), re.IGNORECASE))


def custom_words(raw: str) -> list[str]:
    return list(dict.fromkeys(w.strip() for w in re.split(r"[\n,]", raw or "") if w.strip()))


@lru_cache(maxsize=1)
def supported_languages() -> tuple[str, ...]:
    """Language codes this version of macOS can read."""
    try:
        import Vision
        langs, _err = Vision.VNRecognizeTextRequest.alloc().init().supportedRecognitionLanguagesAndReturnError_(None)
        return tuple(str(x) for x in langs or ())
    except Exception:
        return ("en-US",)


def language_name(code: str) -> str:
    try:
        from Foundation import NSLocale
        name = NSLocale.localeWithLocaleIdentifier_("en").localizedStringForLocaleIdentifier_(code)
        return str(name) if name else code
    except Exception:
        return code


def _padded(img: QImage) -> tuple[QImage, int]:
    """Add a margin in the image's own background colour when it is too small for Vision."""
    if min(img.width(), img.height()) >= MIN_SIDE:
        return img, 0
    pad = MIN_SIDE // 2
    out = QImage(img.width() + 2 * pad, img.height() + 2 * pad, QImage.Format_RGB32)
    out.fill(img.pixelColor(0, 0))
    p = QPainter(out)
    p.drawImage(pad, pad, img)
    p.end()
    return out, pad


def _png(img: QImage) -> bytes:
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    if not img.save(buf, "PNG", 100):        # 100 = least compression: this never touches the disk
        raise OCRError("The image could not be read.")
    return bytes(buf.data())


def recognize(img: QImage, language: str = "en-US", auto_language: bool = True, words: list[str] | None = None,
              codes: bool = True) -> Result:
    """Read an image. Safe to call from a worker thread."""
    result = _recognize(img, language, auto_language, words, codes)
    if language.split("-")[0] in vertical.LANGUAGES and not result.codes \
            and (not result.lines or is_vertical(result.lines)):
        flat = vertical.to_horizontal(img)
        if flat is not None:
            again = _recognize(flat, language, False, words, False)
            if sum(len(ln.text) for ln in again.lines) > sum(len(ln.text) for ln in result.lines):
                return Result(again.lines, columns=True)
    return result


def _recognize(img: QImage, language: str, auto_language: bool, words: list[str] | None, codes: bool) -> Result:
    if img is None or img.isNull():
        raise OCRError("The image could not be read.")
    try:
        import objc
        import Vision
        from Foundation import NSData
    except ImportError as exc:
        raise OCRError("Text recognition needs macOS and the packages in requirements.txt.") from exc

    img, _pad = _padded(img)
    w, h = img.width(), img.height()
    with objc.autorelease_pool():
        data = _png(img)
        text_req = Vision.VNRecognizeTextRequest.alloc().init()
        text_req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        text_req.setUsesLanguageCorrection_(True)
        if language in supported_languages():
            text_req.setRecognitionLanguages_([language])
        if text_req.respondsToSelector_("setAutomaticallyDetectsLanguage:"):     # macOS 13+
            text_req.setAutomaticallyDetectsLanguage_(bool(auto_language))
        if words:
            text_req.setCustomWords_(words)
        requests = [text_req]
        code_req = None
        if codes:
            code_req = Vision.VNDetectBarcodesRequest.alloc().init()
            requests.append(code_req)
        handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(
            NSData.dataWithBytes_length_(data, len(data)), None)
        ok, err = handler.performRequests_error_(requests, None)
        if not ok:
            raise OCRError(str(err.localizedDescription()) if err is not None else "Text recognition failed.")

        def box(obs):
            b = obs.boundingBox()            # normalised, origin at the bottom left
            return b.origin.x * w, (1 - b.origin.y - b.size.height) * h, b.size.width * w, b.size.height * h

        found, areas = [], []
        for obs in (code_req.results() or ()) if code_req is not None else ():
            payload = obs.payloadStringValue()
            if payload:
                areas.append(box(obs))
                found.append((areas[-1][1], areas[-1][0], str(payload)))
        lines = []
        for obs in text_req.results() or ():
            best = obs.topCandidates_(1)
            if best:
                lines.append(Line(str(best[0].string()), *box(obs)))
    payloads = list(dict.fromkeys(p for _y, _x, p in sorted(found)))
    return Result(_without_code_noise(lines, areas, payloads), payloads)


def _without_code_noise(lines: list[Line], areas, payloads: list[str]) -> list[Line]:
    """Drop 'text' read from the pattern of a code, and the digits printed under a barcode."""
    def squash(s):
        return re.sub(r"\W", "", s).lower()
    same = {squash(p) for p in payloads}

    def noise(ln: Line) -> bool:
        cx, cy = ln.x + ln.w / 2, ln.y + ln.h / 2
        return any(x <= cx <= x + w and y <= cy <= y + h for x, y, w, h in areas) or squash(ln.text) in same
    return [ln for ln in lines if not noise(ln)] if payloads else lines


def recognize_with_settings(img: QImage) -> Result:
    s = settings()
    return recognize(img, s.get("recognition/language"), s.get("recognition/auto_language"),
                     custom_words(s.get("recognition/custom_words")), s.get("recognition/codes"))


# ---------------------------------------------------------------- files

def load_images(source: Path | bytes) -> list[QImage]:
    """An image file, or every page of a PDF, as images. Raises OCRError with a readable message."""
    if isinstance(source, bytes):
        data = source
    else:
        try:
            data = Path(source).read_bytes()
        except OSError as exc:
            raise OCRError(f"“{Path(source).name}” could not be opened: {exc.strerror}.") from exc
    if data[:1024].lstrip().startswith(b"%PDF"):
        return _pdf_pages(data)
    img = QImage.fromData(data)
    if img.isNull():
        raise OCRError("This file is not an image or PDF that PyToText can read.")
    return [img]


def _pdf_pages(data: bytes) -> list[QImage]:
    from PySide6.QtPdf import QPdfDocument
    buf = QBuffer()
    buf.setData(data)
    buf.open(QIODevice.ReadOnly)
    doc = QPdfDocument()
    doc.load(buf)
    if doc.error() == QPdfDocument.Error.IncorrectPassword:
        raise OCRError("This PDF needs a password.")
    if doc.pageCount() < 1:
        raise OCRError("This PDF could not be opened.")
    if doc.pageCount() > MAX_PDF_PAGES:
        raise OCRError(f"This PDF has {doc.pageCount()} pages. PyToText reads up to {MAX_PDF_PAGES} at a time.")
    pages = []
    for i in range(doc.pageCount()):
        size = doc.pagePointSize(i)
        scale = min(200 / 72, 4000 / max(1.0, size.width(), size.height()))
        page = doc.render(i, QSize(round(size.width() * scale), round(size.height() * scale)))
        out = QImage(page.size(), QImage.Format_RGB32)
        out.fill(Qt.white)                   # pages have a transparent background
        p = QPainter(out)
        p.drawImage(0, 0, page)
        p.end()
        pages.append(out)
    doc.close()
    return pages


# ---------------------------------------------------------------- background work

class _Signals(QObject):
    done = Signal(object)        # list[Result]
    failed = Signal(str)


class RecognizeTask(QRunnable):
    """Recognises images away from the UI thread. Keep a reference until `done` or `failed`."""

    def __init__(self, images: list[QImage]):
        super().__init__()
        self.setAutoDelete(False)
        self.images = images
        self.signals = _Signals()

    def run(self):
        try:
            results = [recognize_with_settings(img) for img in self.images]
        except OCRError as exc:
            self.signals.failed.emit(str(exc))
        except Exception as exc:             # never leave the app stuck on "Reading…"
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.signals.done.emit(results)

    def start(self):
        QThreadPool.globalInstance().start(self)
