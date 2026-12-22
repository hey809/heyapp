#!/usr/bin/env bash
# Builds and RUNS the platform-independent tests on Linux:
#  - HeyTests/CoreTests (JSON models incl. the 6.0 verification answers, request shapes, Retry-After, dates, live
#    events, address cleaning, and the E2EE round trips with the real libsodium). Skipped: the PIN hash test (CryptoKit
#    is only a stand-in here).
#  - HeyTests/UITests (8.1: the pure rules behind the screens, from Hey/App/AppTypes.swift).
# 8.1: self-contained, in a private directory per run (removed on exit). It no longer needs run.sh to have built the
# stubs first, and two runs at once no longer delete each other's files. HEY_HARNESS_KEEP=1 keeps the directory.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
SWIFTC="${SWIFTC:-$(command -v swiftc || echo /opt/swift/usr/bin/swiftc)}"
OUT="$(mktemp -d "${TMPDIR:-/tmp}/hey-tests.XXXXXX")"
if [ "${HEY_HARNESS_KEEP:-}" = 1 ]; then echo "build dir: $OUT"; else trap 'rm -rf "$OUT"' EXIT; fi
MOD="$OUT/modules"
mkdir -p "$OUT/src" "$OUT/lib" "$MOD"

# Stub frameworks, in dependency order: a module (for the compiler) and a static library (for the linker) each.
for m in DarwinCompat CoreGraphics CoreVideo CoreMedia ImageIO UIKit Security LocalAuthentication CoreLocation CoreMotion CryptoKit; do
  "$SWIFTC" -parse-as-library -emit-library -static -module-name "$m" -I "$MOD" \
    -emit-module -emit-module-path "$MOD/$m.swiftmodule" \
    -o "$OUT/lib/lib$m.a" "$HERE/stubs/$m.swift" -swift-version 5 -suppress-warnings
done

# libsodium: the REAL C header (Ubuntu libsodium-dev), as the module swift-sodium's xcframework provides.
SODIUM_H="${SODIUM_H:-/usr/include/sodium.h}"
mkdir -p "$MOD/Clibsodium"
printf 'module Clibsodium [system] {\n  header "%s"\n  link "sodium"\n  export *\n}\n' "$SODIUM_H" > "$MOD/Clibsodium/module.modulemap"

FILES=(Hey/Core/Net/Api.swift Hey/Core/Net/Models.swift Hey/Core/Net/JSONValue.swift Hey/Core/Net/HeyTime.swift
  Hey/Core/Net/Defaults.swift Hey/Core/Net/Live.swift Hey/Core/Net/SendAttempt.swift Hey/Core/ImageTools.swift Hey/Core/Crypto/HeyCrypto.swift
  Hey/Core/Crypto/KeyStore.swift Hey/Core/Crypto/Keychain.swift Hey/Core/Crypto/LibSodium.swift Hey/Core/Crypto/ServerDistrust.swift Hey/Core/E2ee.swift
  Hey/Core/Security/AppLock.swift Hey/Core/Security/FlipDetector.swift
  Hey/Core/Security/LocalStores.swift
  Hey/Core/Onboarding.swift Hey/Core/Legal.swift Hey/Media/ViewOnceGuard.swift
  Hey/Core/MessageOrder.swift Hey/Core/CappedRead.swift
  Hey/App/AppTypes.swift
  Hey/UI/Screens/People/ConnectionIndex.swift
  Hey/Media/VerifyDecisions.swift)
ARGS=()
for f in "${FILES[@]}"; do
  dst="$OUT/src/$(echo "$f" | tr / _)"
  { echo "import FoundationNetworking; import DarwinCompat"; sed -e 's/cfg.waitsForConnectivity = false/()/' "$ROOT/$f"; } > "$dst"
  ARGS+=("$dst")
done

# Each test file becomes one XCTMain entry; `@testable import Hey` goes (everything is one module here).
SUITES=(FlipDetectorTests CoreTests UITests ViewOnceTests MessageOrderTests SessionTests SecurityNight3Tests ServerDistrustTests Night3CoreTests MyConnectionsTests VerifyDecisionTests)
{
  echo "import XCTest"
  echo "XCTMain(["
  for s in "${SUITES[@]}"; do
    src="$ROOT/HeyTests/$s.swift"
    sed -e 's/^@testable import Hey$//' "$src" > "$OUT/src/$s.swift"
    ARGS+=("$OUT/src/$s.swift")
    echo "  testCase(["
    for t in $(grep -oE "func (test[A-Za-z0-9]+)\\(" "$src" | sed -E 's/func (test[A-Za-z0-9]+)\(/\1/' | grep -v '^testPinHash'); do
      if grep -qE "func $t\(\) async" "$src"; then echo "    (\"$t\", asyncTest($s.$t)),"; else echo "    (\"$t\", $s.$t),"; fi
    done
    echo "  ]),"
  done
  echo "])"
} > "$OUT/src/main.swift"

"$SWIFTC" -swift-version 5 -I "$MOD" -I "$MOD/Clibsodium" -L "$OUT/lib" -lUIKit -lImageIO -lCoreMedia -lCoreVideo \
  -lSecurity -lLocalAuthentication -lCoreLocation -lCoreMotion -lCryptoKit -lCoreGraphics -lDarwinCompat -lsodium -module-name HeyCore \
  "${ARGS[@]}" "$OUT/src/main.swift" -o "$OUT/run-tests" -suppress-warnings
"$OUT/run-tests"
