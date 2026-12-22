# PyToText — concept & feature analysis

Reference: the public feature list and release notes of [TextSniper](https://textsniper.app/).
PyToText is an original Python app that delivers the same *workflow*, with its own name, look and code.
It follows the design and structure of [PyShot](https://github.com/pypy-studio-universe/PyShot). It is an
independent project, not affiliated with or endorsed by the makers of TextSniper or by Apple.

## The concept

**Select → read → paste.** Text you can see should be text you can copy, even in a video, an image, a scanned
PDF or a locked web page. One shortcut, one drag, and the text is on the clipboard. Everything runs on the Mac.

## Feature map

| TextSniper | PyToText implementation |
|---|---|
| Capture Text with a shortcut or from the menu bar | `selector.py` → `ocr.py` → clipboard; frozen screen, crosshair, loupe |
| Keep Line Breaks on or off, and a shortcut for each | `layout.py` joins paragraphs, repairs hyphenated words, keeps lists and columns apart |
| Capture Previous Selection | `app.py` remembers the last area and captures it again |
| Switches during a capture (line breaks, history, speech) | L, H and S in the selector, for that capture only |
| QR codes and barcodes, open links automatically | Vision barcode request; only `http` and `https` links are ever opened |
| Text to speech, speed, stop shortcut | `speech.py` — system voices, matched to the language of the text |
| Additive Clipboard, clear, undo clear, clear on ⌘V | `additive.py`; window with everything collected |
| Languages and automatic detection | Whatever the installed macOS supports (33 on macOS 27) |
| Custom Words | Preferences → Recognition |
| Vertical Chinese, Japanese and Korean | `vertical.py` lays columns out as lines when Vision misses them |
| Import from iPhone or iPad | `continuity.py` — Continuity Camera photos and document scans |
| Notification after a capture | Off by default: the text is just copied. `card.py` — an optional glass card with the text, Copy, Open Link, Read aloud and Edit |
| Right-click the icon to capture, hide the icon | `macos.py`, menu |
| Check for updates | `updates.py` — compares versions with GitHub, only when asked |
| Launch at login, sounds on or off, custom shortcuts | `preferences.py` |

Added: images and PDFs from disk or the clipboard, an editor for captured text, recent captures, and a
command line (`--ocr`).

Left out: licence keys, trial and payments (PyToText is free and open source). Not copied on purpose: the product name, logo, artwork and visual styling.

## Default shortcuts

⌃⇧ plus the number-row keys that PyShot leaves free, so both apps can run together:

| Action | Shortcut |
|---|---|
| Capture Text | ⌃⇧2 |
| Capture Without Line Breaks | ⌃⇧1 |
| Capture Previous Area | ⌃⇧` |
| Capture and Read Aloud | ⌃⇧- |
| Stop Reading | ⌃⇧= |

## Architecture

```
py_to_text/
  app.py          menu-bar app, hotkeys, capture pipeline, single instance, command line
  ocr.py          Vision text and code recognition, image and PDF loading, background task
  layout.py       lines → rows, paragraphs, vertical text (pure Python)
  vertical.py     vertical Chinese, Japanese and Korean
  additive.py     additive clipboard, stored on disk
  speech.py       reading aloud
  card.py         the text card
  text_window.py  editor for one capture, window for collected text
  continuity.py   import from iPhone or iPad
  preferences.py  preferences window
  updates.py      Check for Updates
  config.py       settings (QSettings) + defaults + paths
From PyShot, trimmed to what PyToText needs:
  selector.py     region selector (frozen or live)
  capture.py      screencapture wrappers
  hotkeys.py      Carbon global hotkeys (ctypes)
  macos.py        PyObjC helpers (window levels, permissions, ⌘V, right-click)
  icons.py        vector icons drawn in code
  logo.py         logo geometry, app icon and menu-bar icon
  widgets.py      HUD/toast, shared styling
```

## Privacy

- Recognition uses Apple's Vision framework on the Mac. PyToText goes online only when you click
  Check for Updates, to read the latest version number from GitHub.
- Each screenshot is a temporary file that is deleted as soon as it is read.
- Recent captures are kept in memory only. Collected text is on disk, readable only by you, until you clear it.
- "Clear after pasting" watches for ⌘V and is off by default.
