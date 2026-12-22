#!/usr/bin/env bash
# Capture screenshots of the Hey Android app on the CI emulator, so the app can be SEEN without a phone.
#
# Run from android/ while an emulator is attached (android.yml calls it inside the emulator step). Writes PNGs
# and a UI tree dump to android/screens/. It never fails the build: a screenshot is a bonus, not a gate.
#
# What it does: install the debug APK, open Hey, capture the first screen, then walk the first-run flow by
# tapping buttons found by their on-screen text (via uiautomator), capturing after each step.
#
# With HEY_CI_SERVER=1 (android.yml runs a throwaway server, and server/tools/e2e_peer.py on it) the walk signs a
# real account up, then does what people do with OTHER people: accepts @peer_asks's connection request, finds
# @peer_accepts and connects, opens the chat, sends a message and screenshots the peer's sealed reply; then the
# profile, settings, locking and unlocking with the PIN, and signing out. A control that is not on screen costs
# one "missing-…" screenshot and a line in the summary at the end; the walk carries on.
#
# Night 3 (the UI team sees the redesign only through these): also a longer conversation (Meera sends ~15 messages
# when asked "more please": long, emoji-only, links, Hindi — e2e_peer.py BURST), the long-press menu on a bubble, the
# attachment sheet, the chat's ⋮ and the Line page, Group info, the full chat list, Edit profile, My code, Settings in
# four scroll positions and the first screen of each of its rows, then a second pass over the main screens at font
# scale 1.3 (names end in -large), and after signing out the Log in screen (also at 1.3). Same soft-miss model.

set -u
OUT=screens
mkdir -p "$OUT"
APK=app/build/outputs/apk/debug/app-debug.apk
PKG=co.peacehaven.hey

log() { echo "[screens] $*"; echo "[screens] $*" >> "$OUT/walk.log"; }

if [ ! -f "$APK" ]; then
  log "no debug APK at $APK — building it"
  ./gradlew assembleDebug --no-daemon -q || { log "assembleDebug failed"; exit 0; }
fi

adb install -r -g "$APK" >/dev/null 2>&1 || { log "install failed"; exit 0; }
adb shell settings put global window_animation_scale 0 >/dev/null 2>&1
adb shell settings put global transition_animation_scale 0 >/dev/null 2>&1
adb shell settings put global animator_duration_scale 0 >/dev/null 2>&1

# One parser for every uiautomator dump. uiautomator writes an attribute in DOUBLE quotes, but in SINGLE quotes when
# the value itself contains a double quote (a4d28fb: text='Quote check: she said "hi" and &apos;bye&apos;'), and
# escapes &quot; &apos; &amp; &lt; &gt; &#…; inside. The first version read only text="…", so such a node looked absent.
UIPY="$OUT/.ui.py"
cat > "$UIPY" <<'PY'
import html, re, sys

ATTR = re.compile(r'([\w:-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')
NODE = re.compile(r"<node\b[^>]*>")


def nodes(xml):
    for m in NODE.finditer(xml):
        a = {}
        for k, dq, sq in ATTR.findall(m.group(0)):
            a[k] = html.unescape(dq if dq or not sq else sq)
        yield a


def bounds(a):
    b = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", a.get("bounds", ""))
    return tuple(map(int, b.groups())) if b else None


def main():
    mode = sys.argv[1]
    xml = open(sys.argv[2], encoding="utf-8", errors="replace").read() if mode == "summary" else sys.stdin.read()
    if mode == "summary":           # every non-empty text / content-desc, once, in screen order
        seen = []
        for a in nodes(xml):
            for k in ("text", "content-desc"):
                t = a.get(k, "").strip()
                if t and t not in seen:
                    seen.append(t)
        print(" | ".join(seen)[:900])
    elif mode in ("first", "last"):  # centre of the first / last node whose text or content-desc matches
        pat, hit = re.compile(sys.argv[2], re.I), None
        for a in nodes(xml):
            b = bounds(a)
            if b and (pat.search(a.get("text", "")) or pat.search(a.get("content-desc", ""))):
                hit = ((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)
                if mode == "first":
                    break
        if hit:
            print(*hit)
    elif mode == "has":             # exit 0 if some node's text or content-desc matches
        pat = re.compile(sys.argv[2], re.I)
        sys.exit(0 if any(pat.search(a.get("text", "")) or pat.search(a.get("content-desc", "")) for a in nodes(xml)) else 1)
    elif mode == "code":            # a six-digit code in some text (entities are decoded first, so a flag is no code)
        for a in nodes(xml):
            m = re.search(r"(?<!\d)(\d{6})(?!\d)", a.get("text", ""))
            if m:
                print(m.group(1))
                break
    elif mode == "editable":        # centre of the first text field (EditText)
        for a in nodes(xml):
            b = bounds(a)
            if b and a.get("class", "").endswith("EditText"):
                print((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)
                break
    elif mode == "datehint":        # the date format a typed date field asks for (MM/DD/YYYY, DD.MM.YYYY, …)
        for a in nodes(xml):
            for k in ("text", "content-desc", "hint"):
                m = re.search(r"\b([MDY]{1,4})([/.\-])([MDY]{1,4})\2([MDY]{1,4})\b", a.get(k, ""), re.I)
                if m:
                    print(m.group(1).upper(), m.group(3).upper(), m.group(4).upper())
                    sys.exit(0)
    elif mode == "checkable":       # left edge of the first checkable control, where its box is drawn
        for a in nodes(xml):
            b = bounds(a)
            if a.get("checkable") == "true" and b:
                print(b[0] + min(30, (b[2] - b[0]) // 2), (b[1] + b[3]) // 2)
                break


main()
PY
ui() { python3 "$UIPY" "$@"; }

n=0
# Name suffix for a second pass (the large-text pass sets SFX=-large): every screenshot and missing- line of that pass
# carries it, so the UI team can put "tab-chats" and "tab-chats-large" side by side.
SFX=""
shot() {
  n=$((n + 1))
  local name; name=$(printf '%02d-%s%s' "$n" "$1" "$SFX")
  sleep "${2:-3}"
  adb exec-out screencap -p > "$OUT/$name.png" 2>/dev/null && log "captured $name"
  adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1 && adb pull /sdcard/ui.xml "$OUT/$name.xml" >/dev/null 2>&1
  display_check "$OUT/$name.png" "$OUT/$name.xml"
  # What is on this screen, in one line: every non-empty text / content-desc, so later steps can target exactly.
  [ -f "$OUT/$name.xml" ] && ui summary "$OUT/$name.xml" | sed "s/^/[screens]   $name: /"
}

# Tap the first node whose text or content-desc matches the regex (case-insensitive). Returns 1 if none.
tap_text() {
  local re="$1" xml
  adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1 || return 1
  xml=$(adb exec-out cat /sdcard/ui.xml 2>/dev/null) || return 1
  local coords
  coords=$(printf '%s' "$xml" | ui first "$re")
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
  # Entities are decoded before looking (the India flag is &#127470;&#127475; — "127470" is not a code).
  adb exec-out cat /sdcard/ui.xml 2>/dev/null | ui code
}

# Tap the first checkable control (a checkbox or switch) on screen — at its left edge, where the box is drawn:
# the consent row is checkable as a whole, and its centre holds the Terms link.
tap_checkable() {
  adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1 || return 1
  local coords
  coords=$(adb exec-out cat /sdcard/ui.xml 2>/dev/null | ui checkable)
  [ -n "$coords" ] || { log "no checkable control"; return 1; }
  log "tap checkable at $coords"
  adb shell input tap $coords
}

# The typed date field (Material DateInput): find the format it asks for in the dump (en-US: MM/DD/YYYY), type
# 15 January 2000 in that order as digits (the field adds the separators), and screenshot it.
type_dob() {
  local fmt order="" part
  adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1
  fmt=$(adb exec-out cat /sdcard/ui.xml 2>/dev/null | ui datehint)
  [ -n "$fmt" ] || fmt="MM DD YYYY"
  for part in $fmt; do
    case "$part" in M*) order="${order}01" ;; D*) order="${order}15" ;; Y*) order="${order}2000" ;; esac
  done
  log "typed date field: format '$fmt' -> $order"
  local xy; xy=$(adb exec-out cat /sdcard/ui.xml 2>/dev/null | ui editable)
  [ -n "$xy" ] && adb shell input tap $xy && sleep 1
  adb shell input text "$order"; sleep 1
  shot dob-typed 1
}

# ---- display watchdog. 69be4c7: after "Continue" every screenshot was 0 bytes and every dump empty (the emulator
# logged "Failed to find ColorBuffer"), and the walk then reported a dozen steps as MISSING that had nothing to do
# with the app's controls. Three captures in a row whose screen dump has no nodes at all: say so plainly, diagnose, try to bring the display back;
# if it stays blank, stop the walk instead of marching on.
BLANK=0
display_check() {  # $1 = the PNG just captured, $2 = the dump just pulled
  if grep -q '<node' "$2" 2>/dev/null; then
    # A 0-byte PNG with a full dump is not the display: it is FLAG_SECURE ("Block screenshots" blanks chat screens).
    [ -s "$1" ] || log "note: $(basename "$1") is empty but the screen dump is not — screenshots blocked by the app (Block screenshots)?"
    BLANK=0; return 0
  fi
  BLANK=$((BLANK + 1))
  log "WARNING: blank capture #$BLANK in a row ($(basename "$1"): $(stat -c %s "$1" 2>/dev/null || echo 0) bytes, dump $([ -s "$2" ] && echo 'without nodes' || echo empty))"
  [ "$BLANK" -ge 3 ] || return 0
  log "DISPLAY LOST: $BLANK blank captures in a row. Diagnosis:"
  log "  Hey process: $(adb shell pidof "$PKG" 2>/dev/null | tr -d '\r' || true)$(adb shell pidof "$PKG" >/dev/null 2>&1 || echo 'NOT RUNNING (crashed or killed)')"
  log "  focused window: $(adb shell dumpsys window 2>/dev/null | grep -m1 -E 'mCurrentFocus' | tr -d '\r' | sed 's/^ *//')"
  adb logcat -d -t 600 2>/dev/null | grep -E 'FATAL EXCEPTION|ANR in|AndroidRuntime|ColorBuffer|invalid color buffer|SurfaceFlinger.*error' \
    | tail -12 | while IFS= read -r l; do log "  logcat: $l"; done
  local attempt
  for attempt in 1 2 3; do
    log "  recovery attempt $attempt: wake, unlock$([ "$attempt" -ge 2 ] && echo ', bring Hey to the front')"
    adb shell input keyevent KEYCODE_WAKEUP >/dev/null 2>&1; sleep 2
    adb shell input keyevent 82 >/dev/null 2>&1; sleep 2
    [ "$attempt" -ge 2 ] && adb shell am start -n "$PKG/.MainActivity" >/dev/null 2>&1
    sleep 4
    adb exec-out screencap -p > "$OUT/.probe.png" 2>/dev/null
    adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1 && adb pull /sdcard/ui.xml "$OUT/.probe.xml" >/dev/null 2>&1
    if grep -q '<node' "$OUT/.probe.xml" 2>/dev/null; then
      log "  display back after attempt $attempt"; BLANK=0; rm -f "$OUT/.probe.png" "$OUT/.probe.xml"; return 0
    fi
  done
  log "DISPLAY LOST: still blank after 3 recovery attempts. This is the emulator (or Hey is gone, see above), NOT a missing"
  log "control: the walk stops here rather than report every later step as MISSING. Re-run the job."
  walk_summary
  exit 0
}

walk_summary() {
  if [ -n "$MISSING" ]; then log "SUMMARY: steps whose control was not found:$MISSING"; else log "SUMMARY: every step found its control"; fi
}

# ---- forgiving steps: a missing control = a "missing-<name>" screenshot + a line in the summary, never a stop ----
MISSING=""
missing() { log "MISSING: $1$SFX"; MISSING="$MISSING $1$SFX"; shot "missing-$1" 1; }
step() { tap_text "$2" || { missing "$1"; return 1; }; }
back() { adb shell input keyevent KEYCODE_BACK; sleep "${1:-2}"; }
hide_keyboard() { adb shell dumpsys input_method | grep -q 'mInputShown=true' && adb shell input keyevent KEYCODE_BACK; sleep 1; }

# Swipe the content up by about half a screen (for rows further down a scrolling screen).
swipe_up() {
  local size w h
  size=$(adb shell wm size 2>/dev/null | grep -oE '[0-9]+x[0-9]+' | tail -1)
  w=${size%x*}; h=${size#*x}; [ -n "$w" ] && [ -n "$h" ] || { w=1080; h=1920; }
  adb shell input swipe $((w / 2)) $((h * 3 / 4)) $((w / 2)) $((h / 4)) 300; sleep 1
}

# Like `step`, but scrolls down (up to 6 swipes) until the control is on screen.
step_scroll() {
  local i
  for i in 1 2 3 4 5 6 7; do
    tap_text "$2" && return 0
    [ "$i" -lt 7 ] && swipe_up
  done
  missing "$1"; return 1
}

# Swipe the content down by about half a screen (back up a scrolling screen, older messages in a chat).
swipe_down() {
  local size w h
  size=$(adb shell wm size 2>/dev/null | grep -oE '[0-9]+x[0-9]+' | tail -1)
  w=${size%x*}; h=${size#*x}; [ -n "$w" ] && [ -n "$h" ] || { w=1080; h=1920; }
  adb shell input swipe $((w / 2)) $((h / 3)) $((w / 2)) $((h * 5 / 6)) 300; sleep 1
}

# Long-press the LAST node matching the regex (in a chat: the newest bubble that matches). Returns 1 if none.
long_press() {
  local coords
  adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1 || return 1
  coords=$(adb exec-out cat /sdcard/ui.xml 2>/dev/null | ui last "$1")
  [ -n "$coords" ] || { log "no element matching /$1/ to long-press"; return 1; }
  log "long-press /$1/ at $coords"
  # shellcheck disable=SC2086
  adb shell input swipe $coords $coords 1000
}

# Taps the LAST node matching the regex: a confirm dialog's button comes after the row that opened it.
tap_last() {
  local re="$1" coords
  adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1 || return 1
  coords=$(adb exec-out cat /sdcard/ui.xml 2>/dev/null | ui last "$re")
  [ -n "$coords" ] || { log "no element matching /$re/"; return 1; }
  log "tap (last) /$re/ at $coords"
  adb shell input tap $coords
}

# True if some node's text or content-desc matches the regex.
on_screen() {
  adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1 || return 1
  adb exec-out cat /sdcard/ui.xml 2>/dev/null | ui has "$1"
}

# The lock screen, if it is up (a configuration change such as the font scale can bring it back): type the PIN.
unlock_if_locked() {
  on_screen '^enter your pin$' || return 0
  log "lock screen is up; unlocking with the PIN"
  for d in 1 3 5 7; do tap_last "^$d\$"; done
  on_screen '^enter your pin$' && tap_text '^unlock$'
  sleep 2
}

# ⋮ on the current tab, then one of its items. $1 = step name, $2 = item regex.
menu_item() {
  step "menu-for-$1" '^more options$' || return 1
  sleep 1
  step "$1" "$2"
}

# Other people: server/tools/e2e_peer.py runs two scripted users on the CI server. @peer_asks has asked this user to
# connect; @peer_accepts accepts any request and answers every message with a sealed reply.
PEER_A_NAME='Meera Peer'; PEER_A_USER='peer_accepts'

# 87a0c18/a4d28fb: texts containing a double quote seemed absent from the dump. They were not: uiautomator writes such
# an attribute in single quotes, which the old parser could not read (fixed above, `ui`). Not an app bug. Meera still
# sends 'Quote check: she said "hi" and 'bye'' after her reply, so the parser keeps being checked against it.
quote_probe() {
  local i
  for i in 1 2 3 4; do on_screen 'Quote check' && break; sleep 3; done
  shot quote-check 1
  if on_screen 'Quote check'; then
    log "NOTE quote-check: a message containing double quotes IS in the accessibility tree"
  else
    log "NOTE quote-check: a message containing double quotes is NOT in the accessibility tree (see the quote-check screenshot: is it on screen?)"
  fi
  adb exec-out cat /sdcard/ui.xml 2>/dev/null | grep -oE '.{0,160}(Quote check|she said|reply from).{0,200}' | head -5 | while IFS= read -r l; do log "NOTE quote-check raw: $l"; done
}

# Back to the tab bar from wherever the walk is (BACK on a tab itself would close the app, so look first).
to_tabs() {
  local i
  for i in 1 2 3 4; do on_screen '^people$' && return 0; back; done
  log "tab bar not found; reopening Hey"
  adb shell am start -n "$PKG/.MainActivity" >/dev/null 2>&1; sleep 4
}

# A group with both peers (PROTOCOL.md §3): Chats ▸ New chat ▸ New group, name it, tick Meera and Kiran, create, write.
# Meera opens it (checking the sealed "g" is this group) and answers in the group: "Meera here in CI group - got: …".
group_walk() {
  log "group: CI group with both peers"
  step chats-tab-for-group '^chats$' && sleep 2
  if ! step new-chat-for-group '^new chat$'; then return; fi
  sleep 2
  step new-group '^new group$' || { back; return; }
  shot group-create 3
  if step group-name '^group name$'; then sleep 1; adb shell input text 'CI%sgroup'; sleep 1; fi
  hide_keyboard
  step group-pick-meera "^$PEER_A_NAME\$" && sleep 1
  step group-pick-kiran '^Kiran Peer$' && sleep 1
  shot group-members-picked 1
  if step create-group '^create group$'; then
    shot group-chat 4
    if step group-message-field '^message$'; then
      adb shell input text 'Hello%sCI%sgroup,%sthis%sis%sthe%semulator'
      step group-send '^send' && shot group-sent 3
      hide_keyboard
      for i in 1 2 3 4 5 6 7 8; do on_screen 'Meera here in CI group' && break; sleep 3; done
      if on_screen 'Meera here in CI group'; then shot group-reply 1; else missing group-reply-not-shown; fi
    fi
    # Group info, from the group chat's ⋮.
    if step group-menu '^more options$'; then
      sleep 1
      if step group-info '^group info$'; then shot group-info 3; swipe_up; shot group-info-2 1; back; fi
    fi
  fi
}

peer_walk() {
  log "peers: connections and a real conversation"
  hide_keyboard
  to_tabs
  # 1. People: Kiran's request is waiting. Accept it.
  step people-tab '^people$' && shot people-requests 4
  step accept-request '^accept$' && shot request-accepted 4
  # 2. Find Meera by username and connect; look at her profile.
  if step people-search '^search name'; then
    sleep 1; adb shell input text "$PEER_A_USER"; sleep 4
    hide_keyboard
    shot people-search-peer 1
    step connect '^connect$' && shot connect-sent 3
    if step peer-profile "^$PEER_A_NAME\$"; then shot peer-profile 3; back; fi
  fi
  # 3. Meera accepts within seconds and sends a sealed greeting: the chat list shows both new conversations.
  sleep 8
  step chats-tab '^chats$' && shot chats-with-peers 4
  # 4. Open Meera's chat (from the list, or from New chat ▸ Your connections), write, send, wait for her reply.
  if tap_text "^$PEER_A_NAME" || { tap_text '^new chat$' && sleep 2 && tap_text "^$PEER_A_NAME"; }; then
    shot peer-chat 4
    if step peer-message-field '^message$'; then
      adb shell input text 'Hello%sMeera,%sthis%sis%sthe%sCI%semulator'
      shot peer-chat-typed 1
      step peer-send '^send' && shot peer-chat-sent 3
      hide_keyboard
      # The reply is sealed by the peer on the server's side of the world and must be opened by this phone.
      for i in 1 2 3 4 5 6; do on_screen 'reply from Meera' && break; sleep 3; done
      if on_screen 'reply from Meera'; then shot peer-chat-reply 1; else missing peer-reply-not-shown; fi
      quote_probe
      chat_extras_walk
    fi
  else
    missing peer-chat
  fi
  to_tabs
  group_walk
  to_tabs
  # The chat list with everything in it: Meera, Kiran (unread follow-ups), Message yourself, CI group.
  step chats-tab-full '^chats$' && shot chats-list-full 3
  to_tabs
  # 5. My profile.
  if step menu-for-profile '^more options$'; then
    sleep 1
    if step my-profile '^my profile$'; then
      shot my-profile 3
      # Edit profile (a button on My profile; its ⋮ has it too), then the rest of My profile.
      if step edit-profile '^edit profile$'; then shot edit-profile 3; hide_keyboard; swipe_up; shot edit-profile-2 1; back; fi
      on_screen '^edit profile$' && { swipe_up; shot my-profile-2 1; }
    fi
  fi
  to_tabs
  # My code (Invite code & QR), from the ⋮.
  menu_item my-code '^invite code & qr$|^my code$|^invite code' && shot my-code 3
  to_tabs
  settings_sections
  large_text_pass
  # 6. Lock and unlock: App lock ▸ Immediately, leave the app, come back, type the PIN.
  if step menu-for-lock '^more options$'; then
    sleep 1
    if step settings-for-lock '^settings$'; then
      shot settings-top 2
      if step_scroll app-lock '^app lock$'; then
        shot app-lock 2
        step lock-immediately '^immediately$' && shot app-lock-immediately 1
      fi
    fi
  fi
  to_tabs
  adb shell input keyevent KEYCODE_HOME; sleep 3
  adb shell am start -n "$PKG/.MainActivity" >/dev/null 2>&1
  shot locked 4
  if on_screen '^enter your pin$'; then
    # The LAST "1": an unread badge under the lock screen can also read "1", and the keypad is drawn on top.
    for d in 1 3 5 7; do tap_last "^$d\$"; done
    on_screen '^enter your pin$' && tap_text '^unlock$'
    sleep 2
    if on_screen '^enter your pin$'; then missing still-locked; else shot unlocked 2; fi
  else
    missing lock-screen
  fi
  to_tabs
  # 7. Sign out (last: it ends the session). Settings ▸ Sign out ▸ confirm.
  if step menu-for-sign-out '^more options$'; then
    sleep 1
    if step settings-for-sign-out '^settings$'; then
      if step_scroll sign-out '^sign out$'; then
        shot sign-out-confirm 2
        tap_last '^sign out$' || missing sign-out-confirm-button
        shot signed-out 5
        on_screen '^create account$|^log in$' || missing welcome-after-sign-out
      fi
    fi
  fi
  signed_out_walk
}

# After sign-out: the Log in screen, then welcome and Log in again at font scale 1.3.
signed_out_walk() {
  on_screen '^create account$|^log in$' || { log "not on the welcome screen; no signed-out screens"; return; }
  if step log-in '^log in$'; then
    shot log-in 3
    hide_keyboard
    on_screen '^create account$' || back
  fi
  adb shell settings put system font_scale 1.3 >/dev/null 2>&1; sleep 4
  SFX=-large
  shot welcome 2
  if step log-in '^log in$'; then shot log-in 3; hide_keyboard; on_screen '^create account$' || back; fi
  SFX=""
  adb shell settings put system font_scale 1.0 >/dev/null 2>&1; sleep 2
}

# In Meera's chat, after her reply: a longer conversation (she sends ~15 messages when asked "more please":
# long, emoji-only, links, Hindi, line breaks — server/tools/e2e_peer.py BURST), the message long-press menu, the
# attachment sheet, the chat's ⋮ menu and the Line & security code page. Each step is soft.
chat_extras_walk() {
  log "chat extras: a longer conversation, message menu, attach sheet, chat menu, Line page"
  if step burst-message-field '^message$'; then
    # 22d8350: the text was 'Send more please' and /^send/ then matched the typed text in the field, above the Send
    # button, so nothing was sent. The text no longer starts with "Send", and the button is matched exactly first.
    adb shell input text 'Could%syou%swrite%smore%splease'
    tap_text '^send$' || step burst-send '^send'
    hide_keyboard
    for i in 1 2 3 4 5 6 7 8 9 10 11 12; do on_screen 'end of the burst' && break; sleep 3; done
    if on_screen 'end of the burst'; then shot peer-chat-many 1; else missing burst-not-shown; fi
    swipe_down; shot peer-chat-scrolled-up 1
    swipe_down; shot peer-chat-scrolled-up-2 1
    swipe_up; swipe_up; swipe_up
  fi
  # Long-press a bubble: its menu (Pin, Copy, What the server sees, Report…).
  if long_press 'end of the burst|reply from Meera|Quote check'; then
    shot message-menu 2
    back 1
  else
    missing message-long-press
  fi
  in_meera_chat || return
  if step attach '^attach$'; then shot attach-sheet 2; back 1; fi
  in_meera_chat || return
  if step chat-menu '^more options$'; then
    shot chat-menu 1
    if step line-page '^line & security code$|security code'; then shot line-page 3; swipe_up; shot line-page-2 1; back; fi
  fi
}

# True if Meera's chat is open (its composer is on screen); otherwise reopens it from the chat list.
in_meera_chat() {
  on_screen '^message$' && return 0
  log "not in Meera's chat any more; reopening it"
  to_tabs
  step chats-tab-reopen '^chats$' && sleep 1
  tap_text "^$PEER_A_NAME" && sleep 3
  on_screen '^message$' || { missing meera-chat-reopen; return 1; }
}

# Settings: the top level in three scroll positions, then the first screen of each section's rows. Each row is opened
# from a freshly opened Settings (the walk does not rely on where BACK leaves the scroll position).
open_settings() {
  to_tabs
  menu_item "settings-for-$1" '^settings$'
}
settings_sections() {
  log "settings: every section's first level"
  if open_settings top; then
    shot settings-all 3
    swipe_up; shot settings-all-2 1
    swipe_up; shot settings-all-3 1
    swipe_up; shot settings-all-4 1
  fi
  local label slug
  for label in 'Invite code & QR' 'Linked devices' 'Verification' 'Privacy & encryption' 'Flip to hide' 'Blocked people' 'Scheduled messages'; do
    slug=$(echo "$label" | tr '[:upper:]' '[:lower:]' | sed -E 's/[^a-z0-9]+/-/g; s/-$//')
    open_settings "$slug" || continue
    sleep 1
    if step_scroll "settings-$slug" "^$label\$"; then
      shot "settings-$slug" 3
      if [ "$slug" = privacy-encryption ]; then swipe_up; shot "settings-$slug-2" 1; swipe_up; shot "settings-$slug-3" 1; fi
    fi
  done
  to_tabs
}

# Large text: font scale 1.3 and a second look at the main screens (names end in -large), then back to 1.0.
# Changing the font scale recreates the activity; Hey may come back on its lock screen, which is unlocked with the PIN.
large_text_pass() {
  log "large text: font scale 1.3, a second pass over the main screens"
  adb shell settings put system font_scale 1.3 >/dev/null 2>&1; sleep 4
  SFX=-large
  unlock_if_locked
  to_tabs
  local tab lc
  for tab in Chats Groups People Calls; do
    lc=$(echo "$tab" | tr '[:upper:]' '[:lower:]')
    step "tab-$lc" "^$tab\$" && shot "tab-$lc" 2
  done
  step chats-tab '^chats$' && sleep 1
  if step peer-chat "^$PEER_A_NAME"; then shot peer-chat 3; hide_keyboard; fi
  to_tabs
  if step groups-tab '^groups$'; then sleep 1; step group-chat '^CI group$' && shot group-chat 3; fi
  to_tabs
  if menu_item my-profile '^my profile$'; then
    shot my-profile 3
    step edit-profile '^edit profile$' && shot edit-profile 3
  fi
  to_tabs
  menu_item my-code '^invite code & qr$|^my code$|^invite code' && shot my-code 3
  to_tabs
  if menu_item settings '^settings$'; then shot settings 3; swipe_up; shot settings-2 1; fi
  to_tabs
  step chats-tab-new '^chats$' && sleep 1
  step new-chat '^new chat$' && shot new-chat 2
  to_tabs
  SFX=""
  adb shell settings put system font_scale 1.0 >/dev/null 2>&1; sleep 4
  unlock_if_locked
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
          # cf9c55f: under 360 dp (this 320 dp emulator) the picker opens as a TYPED date field; wider, a calendar.
          if on_screen '[a-z]+ 15, [0-9]{4}'; then
            tap_text '[a-z]+ 15, [0-9]{4}' && sleep 1
          else
            type_dob
          fi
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
  peer_walk
  log "peer walk finished"
  walk_summary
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
