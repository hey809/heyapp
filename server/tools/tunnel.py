"""Starts a free Cloudflare tunnel to the local server and prints its public https address.
Run by START-SERVER.bat. The address changes every time the tunnel starts."""

import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
exe = root / "cloudflared.exe"
if not exe.exists():
    print("cloudflared.exe is missing. Run SETUP.bat again.")
    input("Press Enter to close...")
    sys.exit(1)

proc = subprocess.Popen(
    [str(exe), "tunnel", "--no-autoupdate", "--url", "http://localhost:8000"],
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
    bufsize=1,
)

pattern = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
shown = False
try:
    for line in proc.stdout:  # type: ignore[union-attr]
        m = pattern.search(line)
        if m and not shown:
            shown = True
            url = m.group(0)
            (root / "SERVER-ADDRESS.txt").write_text(url + "\n", encoding="utf-8")
            print()
            print("=" * 64)
            print("  SERVER ADDRESS - type this into the Hey app on both phones:")
            print()
            print("     " + url)
            print()
            print("  (Also saved in SERVER-ADDRESS.txt. Keep this window open.)")
            print("=" * 64)
            print()
        elif "ERR" in line or "error" in line.lower():
            print(line.rstrip())
except KeyboardInterrupt:
    pass
finally:
    proc.terminate()
