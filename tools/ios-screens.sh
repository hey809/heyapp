#!/usr/bin/env bash
# Capture screenshots of the Hey iPhone app in the CI simulator, so the app can be SEEN without an iPhone.
#
# Run from ios/ after the simulator build (ios.yml calls it). Usage: ios-screens.sh "<simulator name>"
# Writes PNGs to ios/screens/. Never fails the build.
#
# No XCUITest target exists, so this captures what the app shows on launch, at the default text size and at
# the largest accessibility text size (Dynamic Type) — the claim the accessibility pass makes is checkable here.

set -u
SIM="${1:-}"
OUT=screens
BUNDLE=co.peacehaven.hey
mkdir -p "$OUT"
log() { echo "[screens] $*"; }

APP=$(find "$HOME/Library/Developer/Xcode/DerivedData" -path '*Debug-iphonesimulator/Hey.app' -maxdepth 6 -type d 2>/dev/null | head -1)
[ -n "$APP" ] || { log "no simulator build of Hey.app found"; exit 0; }
[ -n "$SIM" ] || { log "no simulator name given"; exit 0; }
log "app: $APP  simulator: $SIM"

xcrun simctl boot "$SIM" 2>/dev/null || true
xcrun simctl bootstatus "$SIM" -b >/dev/null 2>&1 || true
xcrun simctl install "$SIM" "$APP" || { log "install failed"; exit 0; }
# A clean status bar, as in store screenshots.
xcrun simctl status_bar "$SIM" override --time "9:41" --batteryState charged --batteryLevel 100 --cellularBars 4 --wifiBars 3 >/dev/null 2>&1 || true

n=0
shot() {
  n=$((n + 1))
  local name; name=$(printf '%02d-%s' "$n" "$1")
  sleep "${2:-5}"
  xcrun simctl io "$SIM" screenshot --type=png "$OUT/$name.png" >/dev/null 2>&1 && log "captured $name"
}

xcrun simctl launch "$SIM" "$BUNDLE" >/dev/null 2>&1 || { log "launch failed"; exit 0; }
shot launch 8

# Largest accessibility text size. The app must relaunch to pick it up reliably.
xcrun simctl terminate "$SIM" "$BUNDLE" >/dev/null 2>&1
xcrun simctl ui "$SIM" content_size accessibility-extra-extra-extra-large >/dev/null 2>&1 || log "content_size not supported here"
xcrun simctl launch "$SIM" "$BUNDLE" >/dev/null 2>&1
shot launch-largest-text 8
xcrun simctl ui "$SIM" content_size large >/dev/null 2>&1 || true

log "done: $(ls "$OUT"/*.png 2>/dev/null | wc -l) screenshots"
exit 0
