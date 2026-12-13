#!/bin/bash
# Build the native capture app (tools/capture/mc-capture.swift) into "Meeting Copilot Capture.app".
#   tools/capture/build.sh [APP_PATH]     default: ~/Applications/Meeting Copilot Capture.app
# macOS 14.2+ and swiftc (Xcode or the Command Line Tools). Rebuilt only when the source changed: macOS keeps the
# app's permissions (System Audio Recording, Microphone) tied to its signature, and a rebuild asks again.
set -eu
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="${1:-$HOME/Applications/Meeting Copilot Capture.app}"
SRC="$HERE/mc-capture.swift"
[ "$(uname -s)" = Darwin ] || { echo "the capture app is for macOS only" >&2; exit 1; }
command -v swiftc >/dev/null 2>&1 || { echo "swiftc not found: install the Command Line Tools (xcode-select --install)" >&2; exit 1; }
SUM="$(shasum -a 256 "$SRC" | cut -d' ' -f1)"
STAMP="$APP/Contents/Resources/source.sha256"
if [ -f "$STAMP" ] && [ "$(cat "$STAMP")" = "$SUM" ] && [ -x "$APP/Contents/MacOS/mc-capture" ]; then
  echo "capture app up to date: $APP"
  exit 0
fi
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
swiftc -O -swift-version 5 "$SRC" -o "$TMP/mc-capture"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleIdentifier</key><string>io.github.meeting-copilot.capture</string>
  <key>CFBundleName</key><string>Meeting Copilot Capture</string>
  <key>CFBundleDisplayName</key><string>Meeting Copilot Capture</string>
  <key>CFBundleExecutable</key><string>mc-capture</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>14.2</string>
  <key>LSUIElement</key><true/>
  <key>NSAudioCaptureUsageDescription</key><string>meeting-copilot transcribes the call (the other people's voices) to suggest what to say. The sound goes to your transcription service and is not saved.</string>
  <key>NSMicrophoneUsageDescription</key><string>meeting-copilot transcribes what you say in the meeting to suggest what to say next. The sound goes to your transcription service and is not saved.</string>
</dict>
</plist>
PLIST
mv "$TMP/mc-capture" "$APP/Contents/MacOS/mc-capture"
echo "$SUM" > "$STAMP"   # before signing: the signature seals the whole bundle
codesign --force --sign - "$APP" >/dev/null 2>&1 || echo "note: codesign failed; macOS may refuse the permissions" >&2
echo "built $APP (the first capture asks for System Audio Recording and Microphone)"
