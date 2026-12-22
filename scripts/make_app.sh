#!/bin/bash
# Build PyToText.app (default: ./dist) that runs this checkout's .venv. Rebuild if you move the folder.
# A small native launcher is the bundle's executable, so macOS asks for Screen Recording
# permission for "PyToText" itself (not for Terminal or Python).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${1:-$ROOT/dist}"
APP="$DEST/PyToText.app"
PY="$ROOT/.venv/bin/python"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$ROOT/py_to_text/__init__.py")"

if [ ! -x "$PY" ]; then
  echo "No virtualenv yet — run ./run.sh once (or: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt)"
  exit 1
fi

echo "Building $APP"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$DEST"

"$PY" "$ROOT/scripts/make_icon.py" "$APP/Contents/Resources/PyToText.icns"

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>PyToText</string>
  <key>CFBundleDisplayName</key><string>PyToText</string>
  <key>CFBundleIdentifier</key><string>app.py-to-text.PyToText</string>
  <key>CFBundleExecutable</key><string>PyToText</string>
  <key>CFBundleIconFile</key><string>PyToText</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSScreenCaptureUsageDescription</key><string>PyToText needs to see the screen to read the text you select.</string>
</dict>
</plist>
PLIST

# Native launcher: spawns python as a child so the app stays the "responsible" process for permissions.
LAUNCHER_DIR="$(mktemp -d -t py-to-text-launcher)"
trap 'rm -rf "$LAUNCHER_DIR"' EXIT
LAUNCHER_SRC="$LAUNCHER_DIR/launcher.c"
cat > "$LAUNCHER_SRC" <<'C'
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/wait.h>
extern char **environ;
int main(int argc, char **argv) {
    setenv("PYTHONPATH", PY_TO_TEXT_ROOT, 1);
    setenv("PY_TO_TEXT_APP_BUNDLE", PY_TO_TEXT_APP, 1);
    char *args[argc + 4];
    int n = 0;
    args[n++] = PY_TO_TEXT_PY;
    args[n++] = "-m";
    args[n++] = "py_to_text";
    for (int i = 1; i < argc; i++) {
        if (argv[i][0] == '-' && argv[i][1] == 'p' && argv[i][2] == 's' && argv[i][3] == 'n') continue; /* -psn_ */
        args[n++] = argv[i];
    }
    args[n] = NULL;
    pid_t pid;
    if (posix_spawn(&pid, PY_TO_TEXT_PY, NULL, NULL, args, environ) != 0) { perror("PyToText"); return 1; }
    int status = 0;
    waitpid(pid, &status, 0);
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
C
xcrun clang -O2 -o "$APP/Contents/MacOS/PyToText" "$LAUNCHER_SRC" \
  -DPY_TO_TEXT_ROOT="\"$ROOT\"" -DPY_TO_TEXT_APP="\"$APP\"" -DPY_TO_TEXT_PY="\"$PY\""

codesign --force --deep --sign - "$APP" >/dev/null 2>&1 || true
echo "Done. Open it with:  open \"$APP\""
