#!/usr/bin/env bash
# The three platforms each keep their own copy of PROTOCOL-vectors.json, because each one's test
# runner needs it on its own classpath/bundle. They MUST be byte-identical: the whole value of the
# vector tests is that a message sealed by one platform opens on the other two. Three copies that
# have quietly drifted apart would each pass their own suite and fail in the real world.
#
# Run from the repository root:  ./tools/check-vectors.sh
set -euo pipefail

cd "$(dirname "$0")/.."

CANONICAL="server/PROTOCOL-vectors.json"
COPIES=(
  "ios/HeyTests/Resources/PROTOCOL-vectors.json"
  "android/app/src/sharedTest/resources/PROTOCOL-vectors.json"
)

missing=0
for f in "$CANONICAL" "${COPIES[@]}"; do
  if [ ! -f "$f" ]; then
    echo "MISSING: $f"
    missing=1
  fi
done
[ "$missing" -eq 0 ] || { echo; echo "A platform has lost its copy of the protocol vectors."; exit 1; }

fail=0
for f in "${COPIES[@]}"; do
  if cmp -s "$CANONICAL" "$f"; then
    printf 'ok   %s\n' "$f"
  else
    printf 'DIFF %s\n' "$f"
    echo "     ---- differs from $CANONICAL ----"
    diff <(sed 's/,/,\n/g' "$CANONICAL") <(sed 's/,/,\n/g' "$f") | head -20 || true
    fail=1
  fi
done

if [ "$fail" -ne 0 ]; then
  cat <<'MSG'

The protocol vectors have drifted apart.

The server's copy is the canonical one. If the change was deliberate (the protocol itself changed),
copy the server's file over the other two and re-run every platform's vector tests:

    cp server/PROTOCOL-vectors.json ios/HeyTests/Resources/PROTOCOL-vectors.json
    cp server/PROTOCOL-vectors.json android/app/src/sharedTest/resources/PROTOCOL-vectors.json

If it was not deliberate, work out which copy was edited before you overwrite anything — the vectors
are the only thing pinning the three implementations to the same bytes.
MSG
  exit 1
fi

echo
echo "All three copies identical ($(md5sum "$CANONICAL" | cut -c1-12)…)."
