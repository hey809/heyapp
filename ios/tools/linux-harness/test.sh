#!/usr/bin/env bash
# Builds and RUNS the platform-independent HeyTests/CoreTests on Linux (JSON models incl. the 6.0 verification
# answers, request shapes, Retry-After, dates, live events, address cleaning, and the E2EE round trips with the real
# libsodium). Skipped: the PIN hash test (CryptoKit is only a stand-in here). Run run.sh first (it builds the stubs).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
SWIFTC="${SWIFTC:-$(command -v swiftc || echo /opt/swift/usr/bin/swiftc)}"
OUT="$HERE/build/tests"; MOD="$HERE/build/modules"
rm -rf "$OUT"; mkdir -p "$OUT/src" "$OUT/lib"
for m in DarwinCompat CoreGraphics CoreVideo CoreMedia ImageIO UIKit Security LocalAuthentication CoreLocation CoreMotion CryptoKit; do
  "$SWIFTC" -parse-as-library -emit-library -static -module-name "$m" -I "$MOD" -o "$OUT/lib/lib$m.a" "$HERE/stubs/$m.swift" -swift-version 5 -suppress-warnings
done
FILES=(Hey/Core/Net/Api.swift Hey/Core/Net/Models.swift Hey/Core/Net/JSONValue.swift Hey/Core/Net/HeyTime.swift
  Hey/Core/Net/Defaults.swift Hey/Core/Net/Live.swift Hey/Core/ImageTools.swift Hey/Core/Crypto/HeyCrypto.swift
  Hey/Core/Crypto/KeyStore.swift Hey/Core/Crypto/Keychain.swift Hey/Core/Crypto/LibSodium.swift Hey/Core/E2ee.swift
  Hey/Core/Security/AppLock.swift
  Hey/Core/Security/LocalStores.swift
  Hey/Core/Onboarding.swift Hey/Core/Legal.swift Hey/Media/ViewOnceGuard.swift)
ARGS=()
for f in "${FILES[@]}"; do
  dst="$OUT/src/$(echo "$f" | tr / _)"
  { echo "import FoundationNetworking; import DarwinCompat"; sed -e 's/cfg.waitsForConnectivity = false/()/' "$ROOT/$f"; } > "$dst"
  ARGS+=("$dst")
done
sed -e 's/^@testable import Hey$//' "$ROOT/HeyTests/CoreTests.swift" > "$OUT/src/CoreTests.swift"
TESTS=$(grep -oE "func (test[A-Za-z0-9]+)\\(" "$ROOT/HeyTests/CoreTests.swift" | sed -E 's/func (test[A-Za-z0-9]+)\(/\1/' | grep -v testPinHash)
{
  echo "import XCTest"
  echo "XCTMain([testCase(["
  for t in $TESTS; do
    if grep -qE "func $t\(\) async" "$ROOT/HeyTests/CoreTests.swift"; then echo "  (\"$t\", asyncTest(CoreTests.$t)),"; else echo "  (\"$t\", CoreTests.$t),"; fi
  done
  echo "])])"
} > "$OUT/src/main.swift"
"$SWIFTC" -swift-version 5 -I "$MOD" -I "$MOD/Clibsodium" -L "$OUT/lib" -lUIKit -lImageIO -lCoreMedia -lCoreVideo \
  -lSecurity -lLocalAuthentication -lCoreLocation -lCoreMotion -lCryptoKit -lCoreGraphics -lDarwinCompat -lsodium -module-name HeyCore \
  "${ARGS[@]}" "$OUT/src/CoreTests.swift" "$OUT/src/main.swift" -o "$OUT/run-tests" -suppress-warnings
"$OUT/run-tests"
