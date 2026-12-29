"""Night 5 (B6): the iPhone app's outside surface, checked by reading its files.

There is no Swift compiler next to this test suite, so these tests read `ios/project.yml` and the Swift sources as
text and pin the properties an attacker would look for first. Each one names the finding it keeps fixed
(docs/SECURITY-AUDIT.md, Night 5, ids N5-B6-n) or the earlier audit item it guards.

What they can and cannot prove: they prove what the files SAY (which keys the Info.plist gets, which call sites
exist, which lines are outside `#if DEBUG`). They do not prove the app compiles or behaves: Xcode CI does that.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
IOS = REPO / "ios"
SRC = IOS / "Hey"

pytestmark = pytest.mark.skipif(not (IOS / "project.yml").is_file(), reason="ios/ is not next to server/")

yaml = pytest.importorskip("yaml")


def _project() -> dict:
    return yaml.safe_load((IOS / "project.yml").read_text(encoding="utf-8"))


def _info() -> dict:
    return _project()["targets"]["Hey"]["info"]["properties"]


def _swift_files() -> list[Path]:
    return sorted(SRC.rglob("*.swift"))


def _code_lines(text: str):
    """(line number, code, debug_only) for every line, with comments removed.

    `debug_only` is true inside the first branch of `#if DEBUG` (or the `#else` branch of `#if !DEBUG`): code a
    Release build does not contain. Any other `#if` counts as "may be in a release build".
    """
    frames: list[str] = []  # "debug" | "release" | "other"
    in_block = False
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw
        if in_block:
            end = line.find("*/")
            if end < 0:
                continue
            line, in_block = line[end + 2:], False
        while "/*" in line:
            start = line.find("/*")
            end = line.find("*/", start + 2)
            if end < 0:
                line, in_block = line[:start], True
                break
            line = line[:start] + line[end + 2:]
        # a `//` that is not inside a string literal starts a comment ("https://…" must survive)
        out, quoted, i = [], False, 0
        while i < len(line):
            ch = line[i]
            if ch == "\\" and quoted:
                out.append(line[i:i + 2])
                i += 2
                continue
            if ch == '"':
                quoted = not quoted
            elif ch == "/" and not quoted and line[i:i + 2] == "//":
                break
            out.append(ch)
            i += 1
        code = "".join(out)
        s = code.strip()
        if s.startswith("#if"):
            cond = s[3:].strip()
            frames.append("debug" if cond == "DEBUG" else "release" if cond == "!DEBUG" else "other")
        elif s.startswith("#elseif"):
            if frames:
                frames[-1] = "other"
        elif s.startswith("#else"):
            if frames:
                frames[-1] = {"debug": "release", "release": "debug"}.get(frames[-1], "other")
        elif s.startswith("#endif"):
            if frames:
                frames.pop()
        else:
            yield n, code, "debug" in frames


def _hits(pattern: str, *, release_only: bool = False) -> list[str]:
    rx = re.compile(pattern)
    out = []
    for path in _swift_files():
        for n, code, debug_only in _code_lines(path.read_text(encoding="utf-8")):
            if release_only and debug_only:
                continue
            if rx.search(code):
                out.append(f"{path.relative_to(IOS)}:{n}: {code.strip()[:120]}")
    return out


# ---- the scanner itself (so a green run below means something) -----------------------------------------------------

def test_the_scanner_tells_debug_from_release_and_code_from_comments():
    sample = "\n".join([
        'let a = "https://example.com" // NSLog("in a comment")',
        "/* NSLog(\"block\") */ let b = 1",
        "/**",
        " * NSLog(\"doc\")",
        " */",
        "#if DEBUG",
        'print("debug only")',
        "#else",
        'NSLog("release")',
        "#endif",
        "#if !DEBUG",
        'NSLog("release two")',
        "#else",
        'print("debug two")',
        "#endif",
        "#if os(iOS)",
        'NSLog("release three")',
        "#endif",
    ])
    lines = list(_code_lines(sample))
    logging = [(n, debug) for n, code, debug in lines if re.search(r"\b(NSLog|print)\(", code)]
    assert logging == [(7, True), (9, False), (12, False), (14, True), (17, False)]
    assert lines[0][1].rstrip() == 'let a = "https://example.com"'


# ---- N5-B6-1 (was N3-I15): Swift packages pinned to commits --------------------------------------------------------

# From `git ls-remote` on 22 Dec 2026, recorded in tests/test_infra_n3_supply_chain.py and docs/SECURITY-AUDIT.md
# (N3-I15); the short forms were already in project.yml's own comments since 8.0. NOT re-checked against GitHub on
# night 5 (no outside contact from the test machine): the "Resolve Swift packages" step of the first iOS CI run is
# the proof that they resolve.
PINNED = {
    "Sodium": ("https://github.com/jedisct1/swift-sodium", "cfd195c76882aa9b997560ca7cb95d72fbf5db00"),
    "WebRTC": ("https://github.com/stasel/WebRTC", "c6cde72c7638acf8dc2b070aaecca054e9e20720"),
}
# XcodeGen reads the first of these it finds, in this order, so a `revision` next to an `exactVersion` is ignored.
OTHER_REQUIREMENTS = {"exactVersion", "version", "branch", "minVersion", "maxVersion", "minorVersion",
                      "majorVersion", "from"}


def test_swift_packages_are_pinned_to_the_recorded_commits():
    packages = _project()["packages"]
    assert set(packages) == set(PINNED), "a new Swift package needs a reviewed commit here"
    for name, (url, commit) in PINNED.items():
        pkg = packages[name]
        assert pkg["url"] == url
        assert isinstance(pkg.get("revision"), str) and re.fullmatch(r"[0-9a-f]{40}", pkg["revision"]), name
        assert pkg["revision"] == commit, f"{name}: the pinned commit changed; review the new one, then update PINNED"
        assert not (set(pkg) & OTHER_REQUIREMENTS), f"{name}: XcodeGen would use {set(pkg) & OTHER_REQUIREMENTS} and ignore revision"


def test_every_swift_package_is_used_by_exactly_the_app_target():
    """A package nobody links is a download with no reason; one linked into the test targets widens what CI runs."""
    targets = _project()["targets"]
    used = {d["package"] for d in targets["Hey"]["dependencies"] if "package" in d}
    assert used == set(PINNED)
    for name in ("HeyTests", "HeyUITests"):
        assert not [d for d in targets[name].get("dependencies", []) if "package" in d], name


# ---- transport: App Transport Security and the one http gate (BL G15 d) -------------------------------------------

def test_no_app_transport_security_exception():
    info = _info()
    assert "NSAppTransportSecurity" not in info
    assert "NSAllowsArbitraryLoads" not in (IOS / "project.yml").read_text(encoding="utf-8")
    assert "NSAllowsLocalNetworking" not in (IOS / "project.yml").read_text(encoding="utf-8")


def test_every_place_that_takes_a_server_address_refuses_http_in_release():
    """`Api.insecureAddressProblem` is the app's own gate (ATS is the second). An address reaches `api.base` from the
    sign-up step and from Settings; both must ask the gate first. The built-in address must be https as well."""
    model = (SRC / "App" / "AppModel.swift").read_text(encoding="utf-8")
    for func in ("func submitServer()", "func changeServer(_ input: String)", "func startSignIn()"):
        body = model[model.index(func):]
        body = body[:body.index("\n    }\n")]
        gate, use = body.find("Api.insecureAddressProblem(address)"), body.find("api.base = address")
        assert 0 <= gate < use, f"{func}: the https gate must come before the address is used"
    # the three above, and reloadAfterFirstUnlock (a saved address, or the built-in one: https only, next line)
    assert len(re.findall(r"api\.base = ", model)) == 4, "a new writer of api.base needs the https gate (and this count)"
    assert model.count('builtIn.hasPrefix("https://") ? builtIn : ""') == 2  # init and reloadAfterFirstUnlock
    api = (SRC / "Core" / "Net" / "Api.swift").read_text(encoding="utf-8")
    assert 'if debug || address.lowercased().hasPrefix("https://") { return nil }' in api


def test_sessions_keep_nothing_on_disk():
    """No shared session (its cache and cookie jar are files in the app container), no AsyncImage (same cache)."""
    assert _hits(r"URLSession\.shared|\bAsyncImage\b|URLCache\.shared") == []
    api = (SRC / "Core" / "Net" / "Api.swift").read_text(encoding="utf-8")
    assert "URLSessionConfiguration.ephemeral" in api and "cfg.urlCache = nil" in api
    live = (SRC / "Core" / "Net" / "Live.swift").read_text(encoding="utf-8")
    assert "cfg.urlCache = nil" in live and "cfg.httpCookieStorage = nil" in live


# ---- what other apps can reach: URL scheme, documents, entitlements ----------------------------------------------

def test_the_app_registers_one_url_scheme_and_no_document_or_sharing_surface():
    info = _info()
    assert info["CFBundleURLTypes"] == [{"CFBundleURLName": "co.peacehaven.hey", "CFBundleURLSchemes": ["hey"]}]
    for key in ("CFBundleDocumentTypes", "UTExportedTypeDeclarations", "UTImportedTypeDeclarations",
                "UIFileSharingEnabled", "LSSupportsOpeningDocumentsInPlace", "NSUserActivityTypes",
                "LSApplicationQueriesSchemes"):
        assert key not in info, f"{key} opens a new way into (or out of) the app: review it, then list it here"
    assert info["UIApplicationSceneManifest"] == {"UIApplicationSupportsMultipleScenes": False}
    assert sorted(info["UIBackgroundModes"]) == ["audio", "remote-notification", "voip"]


def test_entitlements_are_push_only():
    """No iCloud, no app group, no shared keychain group, no associated domains: nothing of Hey's is shared with
    another app or synced by an entitlement. (Universal links would add `com.apple.developer.associated-domains`
    here on purpose: see N5-B6-8.)"""
    import plistlib

    ent = _project()["targets"]["Hey"]["entitlements"]
    assert ent["properties"] == {"aps-environment": "development"}
    on_disk = plistlib.loads((SRC / "Hey.entitlements").read_bytes())
    assert on_disk == ent["properties"]


def test_an_opened_link_can_never_reach_the_device_link_approval():
    """N2-H2 (a past High): `hey://link/…` opened from another app linked an attacker's browser with one tap. The
    approval must be reachable only from the in-app scanner, behind its confirm dialog."""
    calls = _hits(r"\bmodel\.approveLink\(|[^.]\bapproveLink\(code: code\)")
    ui_calls = [c for c in calls if "func approveLink" not in c and "e2ee.approveLink" not in c and "api.approveLink" not in c]
    assert len(ui_calls) == 1 and ui_calls[0].startswith("Hey/UI/Screens/People/LineAndCode.swift:"), ui_calls
    scan = (SRC / "UI" / "Screens" / "People" / "LineAndCode.swift").read_text(encoding="utf-8")
    confirm = scan[scan.index('ConfirmSpec(title: "Link this device?"'):]
    assert "model.approveLink(code: code)" in confirm[:600]
    assert 'case .link: ok = code.hasPrefix("hey://link/")' in scan
    # the opener: RootView hands every URL to DeepLink, whose only outcomes are invite (asks), verify (compares), ignored
    root = (SRC / "App" / "RootView.swift").read_text(encoding="utf-8")
    assert root.count(".onOpenURL(") == 1 and ".onOpenURL(perform: handle)" in root
    handle = root[root.index("private func handle(_ url: URL)"):]
    handle = handle[:handle.index("\n    }\n")]
    assert "if model.locked { linkWhileLocked = url; return }" in handle
    assert "approveLink" not in handle and "ScanMode" not in handle and ".scan(" not in handle
    types = (SRC / "App" / "AppTypes.swift").read_text(encoding="utf-8")
    deep = types[types.index("enum DeepLink"):]
    deep = deep[:deep.index("\n}\n")]
    assert re.findall(r"case (\w+)", deep) == ["invite", "verify", "ignored"]
    assert _hits(r"onContinueUserActivity|NSUserActivity|application\(_[^)]*open url") == []


# ---- N5-B6-3: nothing is written to the system log by a release build ---------------------------------------------

LOG_CALL = r"\b(NSLog|print|debugPrint|dump|os_log|os_signpost)\(|\bLogger\("


def test_a_release_build_writes_nothing_to_the_system_log():
    """NSLog and os_log lines are readable from a Mac the phone trusts and are copied into sysdiagnose files. Message
    ids and kinds ("message 4211 ... sealed kind viewonce") are not content, but they are nobody else's business."""
    assert _hits(LOG_CALL, release_only=True) == []


# ---- N5-B6-4: one way onto the clipboard ----------------------------------------------------------------------------

def test_the_clipboard_is_only_written_through_secureclipboard_and_never_read():
    """`UIPasteboard.general.string = …` syncs to the person's other Apple devices (Universal Clipboard) and never
    expires. SecureClipboard (LocalStores.swift) is this-phone-only, five minutes, cleared by sign-out and wipe."""
    uses = _hits(r"UIPasteboard\.general|\bUIPasteboard\(|\.pasteboard\b")
    assert uses == [], uses
    # Reading: only through the system PasteButton, which reads on the person's own tap and needs no clipboard
    # permission. One place: pasting the server address while signing up.
    pastes = _hits(r"PasteButton")
    assert len(pastes) == 1 and pastes[0].startswith("Hey/UI/Onboarding/OnboardingView.swift:"), pastes
    store = (SRC / "Core" / "Security" / "LocalStores.swift").read_text(encoding="utf-8")
    assert "[.localOnly: true, .expirationDate: now.addingTimeInterval(lifetime)]" in store
    assert "pasteboard: UIPasteboard = .general" in store  # the one default, inside SecureClipboard


# ---- N5-B6-2: sign-out and the emergency wipe clear what Hey left in Notification Centre --------------------------

@pytest.mark.xfail(strict=True, reason="OPEN, N5-B6-2: after sign-out or an emergency wipe, Hey's delivered notifications "
                   "and its badge stay in Notification Centre. Not built yet (needs a Mac or a CI round to compile).")
def test_signed_out_clears_delivered_notifications_and_the_badge():
    push = (SRC / "Calls" / "PushCenter.swift").read_text(encoding="utf-8")
    assert "removeAllDeliveredNotifications()" in push and "removeAllPendingNotificationRequests()" in push
    refresh = push[push.index("private func refresh()"):]
    refresh = refresh[:refresh.index("\n    }\n")]
    signed_out = refresh[refresh.index("if !signedIn {"):refresh.index("return")]
    assert "PushHygiene.shouldClear(" in signed_out and "clearDelivered()" in signed_out
    types = (SRC / "App" / "AppTypes.swift").read_text(encoding="utf-8")
    assert "enum PushHygiene" in types
    assert (IOS / "HeyTests" / "PushHygieneN5Test.swift").is_file()


def test_notifications_never_carry_content():
    """The alert text is fixed on the server and in the app's own local notification; there is no notification
    service or content extension that could rewrite it, and no reply action that would work behind the lock."""
    push = (SRC / "Calls" / "PushCenter.swift").read_text(encoding="utf-8")
    assert 'content.title = "Hey"' in push and 'content.body = "New message"' in push
    assert _hits(r"UNNotificationServiceExtension|UNNotificationContentExtension|UNTextInputNotificationAction|"
                 r"UNNotificationAction\(|setNotificationCategories") == []
    assert set(_project()["targets"]) == {"Hey", "HeyTests", "HeyUITests"}  # no extension targets
    from app.push import MESSAGE_ALERT  # noqa: PLC0415

    assert MESSAGE_ALERT == {"title": "Hey", "body": "New message"}
    bridge = (SRC / "Calls" / "CallKitBridge.swift").read_text(encoding="utf-8")
    assert "config.includesCallsInRecents = false" in bridge  # Hey calls stay out of the Phone app (and iCloud)


# ---- privacy strings: a missing one is a crash at the permission prompt, a spare one a review question ------------

NEEDS = {
    "NSCameraUsageDescription": r"AVCaptureDevice|AVCaptureSession|sourceType = \.camera",
    "NSMicrophoneUsageDescription": r"AVAudioRecorder|AVAudioEngine|\.playAndRecord|requestRecordPermission",
    "NSLocationWhenInUseUsageDescription": r"CLLocationManager",
    "NSFaceIDUsageDescription": r"LAContext",
    "NSPhotoLibraryAddUsageDescription": r"UIActivityViewController|UIImageWriteToSavedPhotosAlbum|"
                                         r"UISaveVideoAtPathToSavedPhotosAlbum|PHAssetCreationRequest",
    "NSPhotoLibraryUsageDescription": r"PHPhotoLibrary|PHAsset\.fetch|sourceType = \.photoLibrary",
    "NSContactsUsageDescription": r"CNContactStore",
    "NSMotionUsageDescription": r"CMMotionActivityManager|CMPedometer",
    "NSBluetoothAlwaysUsageDescription": r"CBCentralManager|CBPeripheralManager",
    "NSSpeechRecognitionUsageDescription": r"SFSpeechRecognizer",
    "NSCalendarsUsageDescription": r"EKEventStore",
    "NSUserTrackingUsageDescription": r"ATTrackingManager",
    "NSLocationAlwaysAndWhenInUseUsageDescription": r"requestAlwaysAuthorization",
}


def test_privacy_strings_match_the_apis_the_app_uses():
    info = _info()
    declared = {k for k in info if k.startswith("NS") and k.endswith("UsageDescription")}
    assert declared <= set(NEEDS), f"unknown usage string {declared - set(NEEDS)}: add the API it is for to NEEDS"
    for key, pattern in NEEDS.items():
        used = bool(_hits(pattern))
        if used:
            assert isinstance(info.get(key), str) and len(info[key]) > 20, f"{key} is missing: iOS ends the app at the prompt"
        else:
            assert key not in info, f"{key} is declared but nothing in ios/Hey uses that API"
    assert info["NSLocationWhenInUseUsageDescription"].endswith("Your location never leaves this phone.")
