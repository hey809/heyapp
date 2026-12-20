#!/usr/bin/env bash
# Capture screenshots of the Hey Android app on the CI emulator, so the app can be SEEN without a phone.
#
# Run from android/ while an emulator is attached (android.yml calls it inside the emulator step). Writes PNGs
# and a UI tree dump to android/screens/. It never fails the build: a screenshot is a bonus, not a gate.
#
# What it does: install the debug APK, open Hey, capture the first screen, then walk the first-run flow by
# tapping buttons found by their on-screen text (via uiautomator), capturing after each step. No server is
# reachable from CI, so screens past "enter your phone number" are not reachable here.

set -u
OUT=screens
mkdir -p "$OUT"
APK=app/build/outputs/apk/debug/app-debug.apk
PKG=co.peacehaven.hey

log() { echo "[screens] $*"; }

if [ ! -f "$APK" ]; then
  log "no debug APK at $APK — building it"
  ./gradlew assembleDebug --no-daemon -q || { log "assembleDebug failed"; exit 0; }
fi

adb install -r -g "$APK" >/dev/null 2>&1 || { log "install failed"; exit 0; }
adb shell settings put global window_animation_scale 0 >/dev/null 2>&1
adb shell settings put global transition_animation_scale 0 >/dev/null 2>&1
adb shell settings put global animator_duration_scale 0 >/dev/null 2>&1

n=0
shot() {
  n=$((n + 1))
  local name; name=$(printf '%02d-%s' "$n" "$1")
  sleep "${2:-3}"
  adb exec-out screencap -p > "$OUT/$name.png" 2>/dev/null && log "captured $name"
  adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1 && adb pull /sdcard/ui.xml "$OUT/$name.xml" >/dev/null 2>&1
  # What is on this screen, in one line: every non-empty text / content-desc, so later steps can target exactly.
  [ -f "$OUT/$name.xml" ] && python3 - "$OUT/$name.xml" <<'PY' | sed "s/^/[screens]   $name: /"
import re, sys
xml = open(sys.argv[1], encoding="utf-8", errors="replace").read()
seen = []
for m in re.finditer(r'(?:text|content-desc)="([^"]+)"', xml):
    t = m.group(1).strip()
    if t and t not in seen: seen.append(t)
print(" | ".join(seen)[:900])
PY
}

# Tap the first node whose text or content-desc matches the regex (case-insensitive). Returns 1 if none.
tap_text() {
  local re="$1" xml
  adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1 || return 1
  xml=$(adb exec-out cat /sdcard/ui.xml 2>/dev/null) || return 1
  local coords
  coords=$(printf '%s' "$xml" | python3 -c '
import re, sys
xml = sys.stdin.read(); pat = re.compile(sys.argv[1], re.I)
for m in re.finditer(r"<node [^>]*>", xml):
    n = m.group(0)
    t = (re.search(r"\btext=\"([^\"]*)\"", n) or [None, ""])[1]
    d = (re.search(r"content-desc=\"([^\"]*)\"", n) or [None, ""])[1]
    b = re.search(r"bounds=\"\[(\d+),(\d+)\]\[(\d+),(\d+)\]\"", n)
    if b and (pat.search(t) or pat.search(d)):
        x1, y1, x2, y2 = map(int, b.groups()); print((x1 + x2) // 2, (y1 + y2) // 2); break
' "$re")
  [ -n "$coords" ] || { log "no element matching /$re/"; return 1; }
  log "tap /$re/ at $coords"
  adb shell input tap $coords
}

# Type into the field whose label/hint/text matches the regex: tap it, then send the text.
type_into() {
  tap_text "$1" || return 1
  sleep 1
  adb shell input text "$2"
  sleep 1
}

# A six-digit code visible on screen (demo sign-in codes are shown in the app), or empty.
code_on_screen() {
  adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1
  # Text values only, and never inside an HTML entity (the India flag is &#127470;&#127475; — "127470" is not a code).
  adb exec-out cat /sdcard/ui.xml 2>/dev/null | python3 -c '
import re, sys
for t in re.findall(r"text=\"([^\"]*)\"", sys.stdin.read()):
    t = re.sub(r"&#\d+;", " ", t)
    m = re.search(r"(?<!\d)(\d{6})(?!\d)", t)
    if m: print(m.group(1)); break
'
}

# Tap the first checkable control (a checkbox or switch) on screen — at its left edge, where the box is drawn:
# the consent row is checkable as a whole, and its centre holds the Terms link.
tap_checkable() {
  adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1 || return 1
  local coords
  coords=$(adb exec-out cat /sdcard/ui.xml 2>/dev/null | python3 -c '
import re, sys
for n in re.findall(r"<node [^>]*>", sys.stdin.read()):
    if "checkable=\"true\"" in n:
        b = re.search(r"bounds=\"\[(\d+),(\d+)\]\[(\d+),(\d+)\]\"", n)
        if b:
            x1, y1, x2, y2 = map(int, b.groups()); print(x1 + min(30, (x2 - x1) // 2), (y1 + y2) // 2); break
')
  [ -n "$coords" ] || { log "no checkable control"; return 1; }
  log "tap checkable at $coords"
  adb shell input tap $coords
}

adb shell am start -W -n "$PKG/.MainActivity" >/dev/null 2>&1
shot launch 6

# With a server reachable (CI runs one, HEY_CI_SERVER=1), walk the real sign-up as far as it goes.
if [ "${HEY_CI_SERVER:-}" = "1" ]; then
  log "server available: walking sign-up"
  if tap_text '^create account$'; then
    shot signup-phone
    type_into '^phone number$' 9000000001 && shot signup-number
    # Hide the keyboard only if it is up (BACK with no keyboard would leave the screen), then tick the box by its
    # own description — tapping the sentence can land on the Terms link and open the browser.
    adb shell dumpsys input_method | grep -q 'mInputShown=true' && adb shell input keyevent KEYCODE_BACK; sleep 1
    tap_checkable && shot signup-terms-ticked
    if tap_text '^continue$'; then
      shot signup-code 4
      code=$(code_on_screen); log "demo code on screen: ${code:-none}"
      # Demo mode offers "Skip for now", which signs in with the demo code (a real server never shows it).
      if [ -n "$code" ] || tap_text '^skip for now$'; then
        if [ -n "$code" ]; then adb shell input text "$code"; tap_text '^verify$'; fi
        shot after-code 5
        # The notification prompt (if it still shows here) is dismissed, then the profile is filled.
        tap_text '^not now$' && sleep 1
        type_into '^full name$' Asha%sRao
        type_into '^username$' asha_ci
        adb shell dumpsys input_method | grep -q 'mInputShown=true' && adb shell input keyevent KEYCODE_BACK; sleep 1
        if tap_text '^date of birth$|choose your date of birth'; then
          shot dob-picker 2
          tap_text '[a-z]+ 15, [0-9]{4}' && sleep 1
          tap_text '^ok$'
        fi
        shot profile-filled
        tap_text '^continue$' && shot after-profile 5
        # Verification (face, then ID) — everything offered is optional; walk past it to the app.
        for i in 1 2 3 4; do
          tap_text '^(verify later|later|not now|skip|skip for now|maybe later|i.ll do it later)$' || tap_text '^continue$' || break
          shot "onward-$i" 4
        done
        # The PIN comes after sign-up. Choose 1357 twice, then the app.
        if tap_text '^1$'; then
          for d in 3 5 7; do tap_text "^$d\$"; done
          shot pin-typed 1
          tap_text '^continue$' && sleep 2
          for d in 1 3 5 7; do tap_text "^$d\$"; done
          tap_text '^(save pin|continue)$' && shot app 6
          tap_text '^not now$' && shot app-after-prompt 3
          # A tour of the app itself.
          for tab in Groups People Calls; do tap_text "^$tab\$" && shot "tab-$(echo $tab | tr '[:upper:]' '[:lower:]')" 3; done
          tap_text '^chats$' && sleep 1
          tap_text '^more options$' && shot menu 2 && adb shell input keyevent KEYCODE_BACK && sleep 1
          tap_text '^find people$' && shot find-people 3 && adb shell input keyevent KEYCODE_BACK && sleep 1
          tap_text '^new chat$' && shot new-chat 3 && adb shell input keyevent KEYCODE_BACK && sleep 1
          if tap_text '^more options$'; then sleep 1; tap_text '^settings$' && shot settings 3
            # 'Block screenshots' is on by default and works: chat screens capture as empty files (first run).
            # Switch it off here, as a user could, so the conversation can be seen below.
            tap_text '^block screenshots$' && shot settings-screenshots-allowed 2
          fi
          adb shell input keyevent KEYCODE_BACK; sleep 1
          # A real conversation: Message yourself, type, send (sealed end to end like any other chat).
          if tap_text '^new chat$' && sleep 1 && tap_text '^message yourself$'; then
            shot chat-empty 3
            if tap_text '^message$'; then
              adb shell input text 'Hello%sfrom%sthe%sCI%semulator'
              shot chat-typed 1
              tap_text '^send' && shot chat-sent 4
              adb shell dumpsys input_method | grep -q 'mInputShown=true' && adb shell input keyevent KEYCODE_BACK
              shot chat-sent-keyboard-closed 2
            fi
          fi
        fi
      fi
    fi
  fi
  log "sign-up walk finished"
  exit 0
fi

# The first-run flow. Each step is tried; a missing button just ends the walk.
if tap_text '^(sign up|create (an )?account|get started|new to hey)'; then
  shot signup
  if tap_text '^(continue|next|i agree|agree)'; then shot after-continue; fi
  adb shell input keyevent KEYCODE_BACK; sleep 1; adb shell input keyevent KEYCODE_BACK; sleep 1
fi
adb shell am force-stop "$PKG"; adb shell am start -W -n "$PKG/.MainActivity" >/dev/null 2>&1; sleep 3
if tap_text '^(log ?in|sign in|i have an account)'; then shot login; fi
if tap_text '(terms|privacy)'; then shot terms; adb shell input keyevent KEYCODE_BACK; fi

# Large text: the accessibility pass claims screens grow with font size. Check the first screen at 1.3x.
adb shell am force-stop "$PKG"
adb shell settings put system font_scale 1.3 >/dev/null 2>&1
adb shell am start -W -n "$PKG/.MainActivity" >/dev/null 2>&1
shot launch-large-text 5
adb shell settings put system font_scale 1.0 >/dev/null 2>&1

log "done: $(ls "$OUT"/*.png 2>/dev/null | wc -l) screenshots"
exit 0
