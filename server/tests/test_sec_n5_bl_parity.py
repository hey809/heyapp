"""Night 5 (BL, team B): the same security rule must mean the same thing on Android and on iPhone.

The apps cannot be compiled on the test machine, so these tests READ the two rule files and compare the numbers and
the words in them (the control matrix is in the night-5 team notes; docs/PROTOCOL.md says what each rule must be).
They fail when one app's rule is changed and the other's is not.

Open gaps in Hey for web are pinned at the bottom as xfail(strict), the same convention as
test_infra_n3_supply_chain.py: the marker turns red once the gap is closed, and whoever closes it deletes the marker.

Nothing here starts a server or touches the database.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ANDROID = REPO / "android" / "app" / "src" / "main" / "java" / "co" / "peacehaven" / "hey"
IOS = REPO / "ios" / "Hey"
WEB_ASSETS = REPO / "server" / "web" / "assets"

PROTOCOL_BUCKETS = [128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536]  # docs/PROTOCOL.md 2.1 "Padding"


def _read(path: Path) -> str:
    if not path.is_file():
        pytest.skip(f"{path.relative_to(REPO)} is not in this checkout")
    return path.read_text(encoding="utf-8")


def _ints(text: str) -> list[int]:
    return [int(n.replace("_", "")) for n in re.findall(r"\d[\d_]*", text)]


def _one(pattern: str, text: str, what: str) -> re.Match:
    m = re.search(pattern, text, re.S)
    assert m, f"could not find {what}: the rule file changed shape, update this test with it"
    return m


@pytest.fixture(scope="module")
def android_rules() -> str:
    return _read(ANDROID / "crypto" / "ServerDistrust.kt")


@pytest.fixture(scope="module")
def ios_rules() -> str:
    return _read(IOS / "Core" / "Crypto" / "ServerDistrust.swift")


# ---- padding (PROTOCOL 2.1, night 3 S9) ---------------------------------------------------------------------------

def test_padding_buckets_are_the_same_on_both_apps_and_in_the_protocol(android_rules, ios_rules):
    android = _ints(_one(r"BUCKETS\s*=\s*intArrayOf\(([^)]*)\)", android_rules, "Android Padding.BUCKETS").group(1))
    ios = _ints(_one(r"static let buckets\s*=\s*\[([^\]]*)\]", ios_rules, "iOS Padding.buckets").group(1))
    assert android == ios == PROTOCOL_BUCKETS


def test_padding_counts_the_field_itself_the_same_way(android_rules, ios_rules):
    android = int(_one(r"FIELD_OVERHEAD\s*=\s*(\d+)", android_rules, "Android Padding.FIELD_OVERHEAD").group(1))
    ios = int(_one(r"fieldOverhead\s*=\s*(\d+)", ios_rules, "iOS Padding.fieldOverhead").group(1))
    # `,"p":""` is 7 bytes: a different number on one side gives sealed JSON of a different length for the same text.
    assert android == ios == len(',"p":""')


# ---- replay ledger (PROTOCOL 2.1, night 3 S7) ---------------------------------------------------------------------

def test_replay_ledger_keeps_the_same_number_of_envelopes(android_rules, ios_rules):
    android = _ints(_one(r"const val CAP\s*=\s*([\d_]+)", android_rules, "Android NonceLedger.CAP").group(1))[0]
    ios = _ints(_one(r"static let defaultCap\s*=\s*([\d_]+)", ios_rules, "iOS NonceLedger.defaultCap").group(1))[0]
    assert android == ios == 20_000  # "the newest 20,000"


# ---- device-link key binding (PROTOCOL 4.2, night 3 S1) -----------------------------------------------------------

def test_link_binding_domain_is_the_same_on_both_apps(android_rules, ios_rules):
    android = _one(r'const val DOMAIN\s*=\s*"([^"]+)"', android_rules, "Android LinkRules.DOMAIN").group(1)
    ios = _one(r'static let domain\s*=\s*"([^"]+)"', ios_rules, "iOS LinkRules.domain").group(1)
    assert android == ios == "HeyLink/v1"


# ---- earlier identity keys (PROTOCOL 1.3, night 3 S3) -------------------------------------------------------------

def test_both_apps_keep_at_most_three_earlier_keys(android_rules, ios_rules):
    android = int(_one(r"\.filter \{ it != newPk \}\.take\((\d+)\)", android_rules, "Android KeyChange.previousAfter").group(1))
    ios = int(_one(r"previous\s*=\s*Array\(previous\.prefix\((\d+)\)\)", ios_rules, "iOS KeyChange.previousAfter").group(1))
    assert android == ios == 3


def test_an_earlier_key_with_no_retired_time_is_refused_on_both_apps(android_rules, ios_rules):
    # Android: `retiredAt != null && sentAt < retiredAt`. iOS: `guard let retiredAt else { return false }` then `<`.
    assert re.search(r"fun accepts\(sentAt: Long, retiredAt: Long\?\): Boolean = retiredAt != null && sentAt < retiredAt", android_rules)
    ios = _one(r"static func accepts\(sentAt: Int64, retiredAt: Int64\?\) -> Bool \{(.*?)\n    \}", ios_rules, "iOS PreviousKeys.accepts").group(1)
    assert "guard let retiredAt else { return false }" in ios and "return sentAt < retiredAt" in ios


# ---- the words the person reads when a send is held (same words on both phones) -----------------------------------

def _plain_words(template: str) -> str:
    """A Kotlin or Swift string template with its placeholders and escapes taken out."""
    t = re.sub(r"\$\{?[A-Za-z_][\w.\[\]]*\}?", "<name>", template)   # Kotlin $first / ${x}
    t = re.sub(r"\\\([^)]*\)", "<name>", t)                           # Swift \(first)
    return t.replace('\\"', '"')


def test_the_held_line_message_reads_the_same_on_both_phones(android_rules, ios_rules):
    android = _one(r'fun heldMessage\(first: String\): String =\s*"((?:[^"\\]|\\.)*)"', android_rules, "Android KeyHold.heldMessage").group(1)
    ios = _one(r'static func heldMessage\(_ first: String\) -> String \{\s*"((?:[^"\\]|\\.)*)"', ios_rules, "iOS KeyHold.heldMessage").group(1)
    assert _plain_words(android) == _plain_words(ios)
    assert "Accept new key" in android  # the CI walk and the chat button use these words


def test_the_new_member_hold_reads_the_same_on_both_phones(android_rules, ios_rules):
    android = _one(r'const val HELD\s*=\s*"([^"]+)"', android_rules, "Android GroupNewcomers.HELD").group(1)
    ios = _one(r'static let held\s*=\s*"([^"]+)"', ios_rules, "iOS GroupNewcomers.held").group(1)
    assert android == ios


# ---- prekey lifetime (PROTOCOL 1.1, 4.3) --------------------------------------------------------------------------

def _product_ms(expr: str) -> int:
    n = 1
    for part in _ints(expr):
        n *= part
    return n


def test_prekey_rotation_and_keep_times_are_the_same(android_rules, ios_rules):
    android = _read(ANDROID / "crypto" / "KeyStore.kt")
    ios = _read(IOS / "Core" / "Crypto" / "KeyStore.swift")
    a_rotate = _product_ms(_one(r"const val ROTATE_MS\s*=\s*([^\n]+)", android, "Android ROTATE_MS").group(1))
    a_keep = _product_ms(_one(r"const val KEEP_PREVIOUS_MS\s*=\s*([^\n]+)", android, "Android KEEP_PREVIOUS_MS").group(1))
    i_rotate = _product_ms(_one(r"static let rotateMs: Int64\s*=\s*([^\n]+)", ios, "iOS rotateMs").group(1))
    i_keep = _product_ms(_one(r"static let keepPreviousMs: Int64\s*=\s*([^\n]+)", ios, "iOS keepPreviousMs").group(1))
    day = 24 * 3600 * 1000
    assert a_rotate == i_rotate == 7 * day
    assert a_keep == i_keep == 14 * day


# ---- app lock: the wait after wrong PINs (first audit N2-L4) ------------------------------------------------------

def test_pin_cool_down_schedule_is_the_same_on_both_phones():
    android = _read(ANDROID / "security" / "PinCooldown.kt")
    ios = _read(IOS / "Core" / "Security" / "AppLock.swift")
    a_ms = _ints(_one(r"SCHEDULE_MS\s*=\s*longArrayOf\(([^)]*)\)", android, "Android PinCooldown.SCHEDULE_MS").group(1))
    a_max = _ints(_one(r"const val MAX_MS\s*=\s*([\d_]+)", android, "Android PinCooldown.MAX_MS").group(1))[0]
    i_body = _one(r"static func cooldown\(failed: Int.*?\{(.*?)\n    \}", ios, "iOS AppLock.cooldown").group(1)
    i_first = int(_one(r"guard failed >= (\d+)", i_body, "iOS first miss that waits").group(1))
    i_sec = _ints(_one(r"schedule: \[TimeInterval\]\s*=\s*\[([^\]]*)\]", i_body, "iOS schedule").group(1))
    i_max = int(_one(r"schedule\[failed - \d+\]\s*:\s*(\d+)", i_body, "iOS longest wait").group(1))
    # Android's array is indexed by misses (0, 1 and 2 cost nothing); iPhone's starts at the first miss that waits.
    assert a_ms[:i_first] == [0] * i_first
    assert a_ms[i_first:] == [s * 1000 for s in i_sec]
    assert a_max == i_max * 1000 == 3_600_000


# ---- Hey for web: open gaps, pinned -------------------------------------------------------------------------------

def _web_bundle() -> str:
    bundles = sorted(WEB_ASSETS.glob("index-*.js"))
    if not bundles:
        pytest.skip("the built web client is not in this checkout")
    return "\n".join(b.read_text(encoding="utf-8", errors="replace") for b in bundles)


@pytest.mark.xfail(strict=True, reason="N5-BL-1 open (night 3 N3-C1): Hey for web shows the server's link code as it is, "
                                       "with no hash of its own key after '#', so a phone that links it certifies "
                                       "whatever key the server hands back. Web owner: PROTOCOL.md 4.2 step 1.")
def test_web_link_code_binds_the_browser_key():
    assert "HeyLink/v1" in _web_bundle()


@pytest.mark.xfail(strict=True, reason="N5-BL-3 open (first audit M3): Hey for web still opens its socket with the session "
                                       "token in the URL. PROTOCOL.md 5.3: send it in Sec-WebSocket-Protocol.")
def test_web_socket_token_is_not_in_the_url():
    # A plain yes or no: asserting `not in` on the bundle itself makes pytest explain the failure by diffing several
    # megabytes of minified code, which took almost four minutes on CI (where explanations are not cut short).
    in_url = "/api/ws?token=" in _web_bundle()
    assert not in_url, "Hey for web opens its socket with the session token in the URL"
