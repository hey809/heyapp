"""v8.0 — the one command to run before real users or a store review:

    python -m app.tools.ready

Checks everything the server's own settings can tell you: demo sign-in codes, HEY_ENV, SECRET_KEY, the legal
pages' details, real SMS, VERIFY_KEY, the operator review site's password, the database, HTTPS/CORS, the store
reviewer accounts and push on both platforms. Prints a line per item with what to do about each failure, and
exits 1 if anything that MUST change has not been changed (0 otherwise), so it can be used in a script.

Double-click READY-CHECK.bat to run it on Windows. The checks themselves live in app/readiness.py.
"""

import sys

from ..readiness import report


def main() -> None:
    raise SystemExit(report(sys.argv[1:]))


if __name__ == "__main__":
    main()
