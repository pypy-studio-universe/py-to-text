"""Turn recognised lines and their positions into text: rows, paragraphs, hyphens, vertical writing.

Pure Python, so it is easy to test. Boxes are in pixels with the origin at the top left.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from statistics import median

BULLET = re.compile(r"^\s*(?:[•◦▪‣·●○■□*–—-]\s+|\(?\d{1,3}[.)]\s+|\(?[a-zA-Z][.)]\s+)")
SENTENCE_END = tuple(".!?:。！？：…")


@dataclass
class Line:
    text: str
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h


def no_space_script(ch: str) -> bool:
    """Chinese, Japanese and Thai are written without spaces between words (Korean uses them)."""
    if not ch:
        return False
    name = unicodedata.name(ch, "")
    return name.startswith(("CJK ", "HIRAGANA", "KATAKANA", "IDEOGRAPHIC", "THAI", "FULLWIDTH"))


def is_vertical(lines: list[Line]) -> bool:
    """True for columns of vertical Chinese, Japanese or Korean."""
    tall = [ln for ln in lines if len(ln.text.strip()) > 1 and ln.h > ln.w * 1.8]
    east_asian = [ln for ln in tall if any(no_space_script(c) or "HANGUL" in unicodedata.name(c, "")
                                           for c in ln.text)]
    return bool(lines) and len(east_asian) * 2 > len(lines)


def merge_rows(lines: list[Line]) -> list[Line]:
    """Join neighbours that Vision split although they sit side by side on one row."""
    out: list[Line] = []
    for ln in lines:
        prev = out[-1] if out else None
        if prev is not None:
            overlap = min(prev.bottom, ln.bottom) - max(prev.y, ln.y)
            height = min(prev.h, ln.h)
            gap = ln.x - prev.right
            if height > 0 and overlap > 0.6 * height and -0.5 * height <= gap <= 2.0 * height:
                y, bottom = min(prev.y, ln.y), max(prev.bottom, ln.bottom)
                out[-1] = Line(_join(prev.text, ln.text), prev.x, y, ln.right - prev.x, bottom - y)
                continue
        out.append(ln)
    return out


def _join(a: str, b: str) -> str:
    a, b = a.rstrip(), b.lstrip()
    if not a or not b:
        return a + b
    if no_space_script(a[-1]) and no_space_script(b[0]):
        return a + b
    return f"{a} {b}"


def _join_wrapped(a: str, b: str) -> str:
    """Join two lines of one paragraph, undoing end-of-line hyphenation."""
    a, b = a.rstrip(), b.lstrip()
    if a.endswith("\u00ad"):
        return a[:-1] + b
    if len(a) > 1 and a[-1] in "-‐" and a[-2].isalpha() and b[:1].islower():
        return a[:-1] + b
    return _join(a, b)


def paragraphs(lines: list[Line]) -> list[str]:
    """Group wrapped lines into paragraphs."""
    if not lines:
        return []
    gaps = [b.y - a.bottom for a, b in zip(lines, lines[1:]) if b.y > a.y]
    usual_gap = median(gaps) if gaps else 0.0
    out = [lines[0].text.strip()]
    for prev, ln in zip(lines, lines[1:]):
        height = max(1.0, min(prev.h, ln.h))
        gap = ln.y - prev.bottom
        block_right = max(x.right for x in lines if abs(x.x - prev.x) < 4 * height)
        new = (
            ln.y < prev.y                                        # next column
            or gap > max(1.1 * height, usual_gap + 0.45 * height)  # extra space
            or max(prev.h, ln.h) > 1.45 * height                 # heading next to body text
            or bool(BULLET.match(ln.text))
            or ln.x > prev.right or ln.right < prev.x            # not above each other
            or (prev.text.rstrip().endswith(SENTENCE_END) and block_right - prev.right > 3 * height)
        )
        if new:
            out.append(ln.text.strip())
        else:
            out[-1] = _join_wrapped(out[-1], ln.text)
    return out


def compose(lines: list[Line], line_breaks: bool = True) -> str:
    lines = [ln for ln in lines if ln.text.strip()]
    if not lines:
        return ""
    if is_vertical(lines):
        lines = sorted(lines, key=lambda ln: -(ln.x + ln.w / 2))     # columns run right to left
        texts = [ln.text.strip() for ln in lines]
        return "\n".join(texts) if line_breaks else "".join(texts)
    lines = merge_rows(lines)
    if line_breaks:
        return "\n".join(ln.text.strip() for ln in lines)
    return "\n".join(paragraphs(lines))
