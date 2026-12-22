#!/usr/bin/env bash
# Type-checks the Hey sources that the 6.0 verification work touches (and everything they reach) on Linux, against
# small hand-written stand-ins of the Apple frameworks (stubs/*.swift). It proves names, types, signatures,
# optionals, async/actor use and exhaustive switches line up — NOT that the Apple APIs behave as stubbed: every stub
# signature was written from Apple's documentation and is only as right as that. Needs a Swift 6 toolchain
# (`swiftc` on PATH or SWIFTC=…; Ubuntu: the `swiftlang` package). Usage: tools/linux-harness/run.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
SWIFTC="${SWIFTC:-$(command -v swiftc || echo /opt/swift/usr/bin/swiftc)}"
# 8.1: a private directory per run, removed on exit. It used to be the shared `build/`, wiped with `rm -rf` at the
# start — so two runs at once (several people, or run.sh beside test.sh) deleted each other's modules mid-compile
# ("no such module '_Clibsodium'"). Set HEY_HARNESS_KEEP=1 to keep the directory (its path is printed) for a look.
OUT="$(mktemp -d "${TMPDIR:-/tmp}/hey-typecheck.XXXXXX")"
if [ "${HEY_HARNESS_KEEP:-}" = 1 ]; then echo "build dir: $OUT"; else trap 'rm -rf "$OUT"' EXIT; fi
mkdir -p "$OUT/modules" "$OUT/src"

# Stub frameworks, in dependency order.
for m in DarwinCompat CoreGraphics CoreVideo Accelerate CoreMedia ImageIO UIKit Combine UniformTypeIdentifiers SwiftUI AVFoundation CoreImage CoreML Vision PhotosUI \
         Security LocalAuthentication CoreLocation CoreMotion CryptoKit; do
  "$SWIFTC" -parse-as-library -emit-module -module-name "$m" -I "$OUT/modules" \
    -emit-module-path "$OUT/modules/$m.swiftmodule" "$HERE/stubs/$m.swift" -swift-version 5 -suppress-warnings
done

# libsodium: the REAL C header (Ubuntu libsodium-dev), as the module swift-sodium's xcframework provides.
SODIUM_H="${SODIUM_H:-/usr/include/sodium.h}"
mkdir -p "$OUT/modules/Clibsodium"
printf 'module Clibsodium [system] {\n  header "%s"\n  link "sodium"\n  export *\n}\n' "$SODIUM_H" > "$OUT/modules/Clibsodium/module.modulemap"

# The real sources (copied: Linux Foundation keeps URLSession in FoundationNetworking, so each copy gets that import).
FILES=(
  Hey/Core/Net/Api.swift Hey/Core/Net/Models.swift Hey/Core/Net/JSONValue.swift Hey/Core/Net/HeyTime.swift
  Hey/Core/Net/Defaults.swift Hey/Core/Net/Live.swift Hey/Core/Net/SendAttempt.swift Hey/Core/ImageTools.swift
  Hey/Core/Crypto/HeyCrypto.swift Hey/Core/Crypto/KeyStore.swift Hey/Core/Crypto/Keychain.swift Hey/Core/Crypto/LibSodium.swift Hey/Core/Crypto/ServerDistrust.swift
  Hey/Core/E2ee.swift Hey/Core/Security/AppLock.swift Hey/Core/Security/FlipDetector.swift Hey/Core/Security/LocalStores.swift
  Hey/Core/Links/LinkAnalyser.swift Hey/Core/Links/Punycode.swift
  Hey/Core/Onboarding.swift Hey/Core/Legal.swift Hey/Media/ViewOnceGuard.swift Hey/Core/MessageOrder.swift Hey/Core/CappedRead.swift
  Hey/App/AppTypes.swift Hey/App/AppModel.swift Hey/App/ShieldWindow.swift Hey/App/OrientationLock.swift
  Hey/UI/Theme.swift Hey/UI/Kit/Controls.swift Hey/UI/Kit/Rows.swift Hey/UI/Kit/Feedback.swift Hey/UI/Kit/TopBars.swift
  Hey/UI/Kit/Seal.swift Hey/UI/Kit/Avatar.swift
  Hey/UI/Onboarding/OnboardingView.swift
  Hey/UI/Screens/Settings/VerificationScreen.swift Hey/UI/Screens/Settings/SettingsScreens.swift
  Hey/UI/Screens/People/ProfileScreens.swift Hey/UI/Screens/Common/ScreenKit.swift Hey/UI/Screens/AppModel+Screens.swift
  Hey/UI/Screens/RouteView.swift Hey/UI/Lock/LockViews.swift Hey/App/RootView.swift Hey/UI/Screens/Chat/ChatItem.swift
  Hey/Media/CameraSession.swift Hey/Media/VerifyDecisions.swift Hey/Media/VerifyCapture.swift Hey/Media/FaceVerifyView.swift
  Hey/Media/IdCaptureView.swift Hey/Media/FaceScanView.swift
  Hey/Media/ViewOnce.swift Hey/Media/PhoneDetector.swift
  Hey/Media/QRCode.swift Hey/UI/Screens/People/LineAndCode.swift
  # Night 3 pass 2 (IU1): the chat, group and tab screens.
  Hey/UI/Screens/Chat/ChatView.swift Hey/UI/Screens/Chat/Bubbles.swift Hey/UI/Screens/Chat/ChatTools.swift Hey/UI/Screens/Tabs/ChatsTab.swift
  Hey/UI/Screens/Groups/GroupScreens.swift Hey/UI/Screens/Tabs/CallsTab.swift
  # Day 4 (D4): the People tab and My connections.
  Hey/UI/Screens/Tabs/PeopleTab.swift Hey/UI/Screens/People/MyConnectionsView.swift Hey/UI/Screens/People/ConnectionIndex.swift
)
ARGS=()
for f in "${FILES[@]}"; do
  dst="$OUT/src/$(echo "$f" | tr / _)"
  # Linux-only adjustments: corelibs' URLSessionConfiguration.waitsForConnectivity is read-only, and the stubs have no
  # CoreImage submodule (CIFilterBuiltins lives in the CoreImage stub itself).
  { echo "import FoundationNetworking; import DarwinCompat"; \
    sed -e 's/cfg.waitsForConnectivity = false/()/' -e '/^import CoreImage.CIFilterBuiltins$/d' "$ROOT/$f"; } > "$dst"
  ARGS+=("$dst")
done
# Stand-ins for the parts of the app outside this set (other screens, calls, push, media helpers).
ARGS+=("$HERE/Shims.swift")

"$SWIFTC" -typecheck -swift-version 5 -I "$OUT/modules" -I "$OUT/modules/Clibsodium" -module-name Hey "${ARGS[@]}" 2>&1 | tee "$OUT/typecheck.log" \
  | grep -E "error:" | sed "s#$OUT/src/##" || true
if grep -q "error:" "$OUT/typecheck.log"; then echo "TYPECHECK FAILED ($(grep -c 'error:' "$OUT/typecheck.log") errors)"; exit 1; fi
echo "TYPECHECK OK: ${#FILES[@]} app files"
