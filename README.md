<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/py-to-text-logo-white.svg">
    <img src="assets/brand/py-to-text-logo.svg" alt="PyToText logo" width="220">
  </picture>
</p>

<h3 align="center">Copy text from anything on your Mac's screen, made with Python</h3>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#how-to-use">How to use</a> ·
  <a href="#shortcuts">Shortcuts</a> ·
  <a href="https://github.com/pypy-studio-universe/py-to-text/raw/main/media/py-to-text-demo.mp4">Demo video</a> ·
  <a href="LICENSE">MIT License</a>
</p>

<p align="center">
  <a href="https://github.com/pypy-studio-universe/py-to-text/raw/main/media/py-to-text-demo.mp4"><img src="docs/images/preview.gif" alt="PyToText copying text from a video, a scanned PDF and a QR code" width="800"></a>
</p>

<p align="center"><a href="https://github.com/pypy-studio-universe/py-to-text/raw/main/media/py-to-text-demo.mp4">Download the full 78-second demo with sound</a> (MP4, 7.7 MB)</p>

PyToText lives in the menu bar. Press a shortcut, drag over any text, and it's on your clipboard, even from
videos, images, scanned PDFs and apps that don't let you select text.

## Features

- **Capture text** from any part of the screen, with or without line breaks
- **33 languages** on macOS 27, detected automatically (older versions of macOS support fewer)
- **QR codes and barcodes**, with an option to open links
- **Read aloud** in a voice that matches the language
- **Additive clipboard** that collects several captures so you can paste them together
- **Images and PDFs** from your Mac, the clipboard, or the camera of your iPhone or iPad
- **Custom words** for names and technical terms

Everything runs on your Mac. PyToText doesn't keep your screenshots, and it goes online only when you click
**Check for Updates…**.

## Install

You need a Mac, [Python 3.11 or newer](https://www.python.org/downloads/), Git and Apple's command line tools
(`xcode-select --install`).

**1. Get the code**

```bash
git clone https://github.com/pypy-studio-universe/py-to-text.git
cd py-to-text
```

**2. Install the dependencies**

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

**3. Build and open the app**

```bash
./scripts/make_app.sh
open dist/PyToText.app
```

The app uses the code in this folder, so build it again if you move the folder.

If the folder is in Desktop, Documents or Downloads, macOS first asks whether PyToText may access files there. Click
**Allow**: the app's code is in that folder, so it can't start without it.

**4. Allow screen recording**

macOS asks for permission the first time. Turn PyToText on in **System Settings → Privacy & Security → Screen &
System Audio Recording**, then quit PyToText and open it again.

> To run PyToText without building the app, use `./run.sh`. macOS then asks for the permission for your
> terminal instead of PyToText.

## How to use

Press **⌃⇧2** (Control + Shift + 2) and drag over the text. It's copied to your clipboard, ready to paste.

To see each capture on a card, with buttons to read it aloud, edit it or open a link from a QR code, turn on
**Show the text on a card** in Preferences → General.

While selecting, these keys change the current capture only:

| Key | Switches |
|---|---|
| L | Keep line breaks, or join lines into paragraphs |
| H | Add to the additive clipboard |
| S | Read aloud |
| ↩ / Esc | Capture the full screen / cancel |

### Collect several captures

Turn on **Additive Clipboard** in the menu. Each capture is added to the ones before it, so one paste gives you
everything. **Show Collected Text** lists it, and **Clear** can be undone. To start fresh after every paste, turn
on **Clear after pasting with ⌘V** in Preferences → Clipboard.

### Import from iPhone or iPad

Choose **Import from iPhone or iPad…**, click **Choose Device**, then take a photo or scan a document. Both devices
need Wi-Fi and Bluetooth on, and the same Apple Account.

## Shortcuts

Change them, or add more, in **Preferences → Shortcuts**.

| Shortcut | Action |
|---|---|
| ⌃⇧2 | Capture text |
| ⌃⇧1 | Capture without line breaks |
| ⌃⇧` | Capture the previous area again |
| ⌃⇧- | Capture and read aloud |
| ⌃⇧= | Stop reading |

You can also right-click the menu-bar icon to capture.

## Command line

```bash
./run.sh --ocr scan.pdf photo.png   # print the text and exit
./run.sh --ocr scan.pdf --join      # join lines into paragraphs
./run.sh --capture text             # text, lines, joined, previous, speak or stop, in the running app
./run.sh --open image.png           # read a file and copy its text
./run.sh --quit                     # quit PyToText
```

## Updating

**Check for Updates…** in the menu tells you when there is a new version. To install it, run these in the py-to-text
folder, then quit PyToText and open it again:

```bash
git pull
.venv/bin/pip install -r requirements.txt
```

## If something doesn't work

| Problem | Try this |
|---|---|
| No text is found, or only the wallpaper is read | Allow screen recording (install step 4), then quit and reopen PyToText |
| Permission is on but captures fail after a rebuild | Remove PyToText from the permission list, then add it again |
| The first capture in a language is slow | macOS is loading its language model; the next ones are fast |
| Nothing happens when you open the app | Turn on its folder in System Settings → Privacy & Security → Files & Folders → PyToText |
| A shortcut does nothing | Another app may be using it; choose a different one in Preferences → Shortcuts |
| The menu-bar icon is hidden | Open PyToText again |

Text with many symbols, such as code, can contain mistakes, so check it before you use it.

## Contributing

```bash
.venv/bin/pip install pytest
.venv/bin/python -m pytest -q
```

[CONCEPT.md](CONCEPT.md) explains the design and what each file does. `scripts/make_logo.py` draws the logo,
and `scripts/make_demo.py` renders the demo video (it needs ffmpeg and `pip install numpy`).
PyToText is developed on macOS 27. It is set to allow macOS 13 and newer, but older versions are untested.

## License

[MIT](LICENSE). PyToText uses [PySide6](https://doc.qt.io/qtforpython-6/) (LGPL) and
[PyObjC](https://pyobjc.readthedocs.io/) (MIT), which are installed separately under their own licenses.

PyToText is an independent project. It is not affiliated with or endorsed by TextSniper or Apple.
