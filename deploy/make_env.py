#!/usr/bin/env python3
"""Write deploy/.env for docker-compose.yml, with every secret generated on this machine.

    python3 make_env.py --domain hey.example.com --email you@example.com

Fills HEY_DOMAIN, ACME_EMAIL, POSTGRES_PASSWORD, SECRET_KEY, VERIFY_KEY, ADMIN_PASSWORD and the two store reviewer
accounts; copies everything else from .env.example as it is; then lists the blanks still to fill (Twilio, legal
details). Refuses to overwrite an existing .env — the keys in it can never be regenerated without signing everyone
out (SECRET_KEY) or losing every face template (VERIFY_KEY).

Standard library only, so it runs on a fresh Ubuntu before anything is installed. Prints no secret.
"""

import argparse
import base64
import os
import re
import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOMAIN_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def generated(domain: str, email: str) -> dict[str, str]:
    code = f"{secrets.randbelow(10**6):06d}"
    while len(set(code)) <= 2:  # readiness.py calls 111111-style codes guessable
        code = f"{secrets.randbelow(10**6):06d}"
    return {
        "HEY_DOMAIN": domain,
        "ACME_EMAIL": email,
        "POSTGRES_PASSWORD": secrets.token_hex(24),
        "SECRET_KEY": secrets.token_urlsafe(48),
        "VERIFY_KEY": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
        "ADMIN_PASSWORD": secrets.token_urlsafe(24),
        # The pair docs/store/REVIEW-NOTES.md settled on for both stores: no real phone has +1 000 numbers.
        "REVIEW_PHONE": "+10000000001",
        "REVIEW_CODE": code,
        "REVIEW_PHONE_2": "+10000000002",
        "REVIEW_CODE_2": code,
        # night 3 (docs/RUNBOOK.md): monitoring and the optional Redis, generated so they are never left empty
        "GRAFANA_ADMIN_PASSWORD": secrets.token_urlsafe(18),
        "REDIS_PASSWORD": secrets.token_hex(24),
    }


def write_metrics_token(secrets_dir: Path) -> bool:
    """deploy/secrets/metrics-token: the /metrics scrape token, never printed. root:10001 0440 when run as root (the
    server, uid 10001, and Prometheus, group 10001, can read it); otherwise 0400 and RUNBOOK says how to fix it.
    Returns False when a token is already there (it is kept)."""
    path = secrets_dir / "metrics-token"
    if path.exists():
        return False
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(secrets.token_urlsafe(36) + "\n")
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        os.chown(path, 0, 10001)
        os.chmod(path, 0o440)
    return True


def render(template: str, values: dict[str, str]) -> str:
    out = []
    for line in template.splitlines():
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else ""
        out.append(f"{key}={values[key]}" if key in values else line)
    return "\n".join(out) + "\n"


def blanks(text: str) -> list[str]:
    return [line.split("=", 1)[0] for line in text.splitlines()
            if "=" in line and not line.startswith("#") and not line.split("=", 1)[1].strip()]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--domain", required=True, help="the DNS name pointing at this server, e.g. hey.example.com")
    p.add_argument("--email", required=True, help="where Let's Encrypt writes about certificates")
    p.add_argument("--out", default=str(HERE / ".env"), help=argparse.SUPPRESS)
    args = p.parse_args(argv)

    domain = args.domain.strip().lower().removeprefix("https://").removeprefix("http://").rstrip("/")
    if not DOMAIN_RE.match(domain):
        print(f"'{args.domain}' is not a domain name like hey.example.com.", file=sys.stderr)
        return 2
    if "@" not in args.email:
        print(f"'{args.email}' is not an email address.", file=sys.stderr)
        return 2
    out = Path(args.out)
    if out.exists():
        print(f"{out} already exists — not touching it. Its SECRET_KEY and VERIFY_KEY must never be regenerated.\n"
              "Edit it by hand, or move it away first if you really mean to start from scratch.", file=sys.stderr)
        return 1

    text = render((HERE / ".env.example").read_text(encoding="utf-8"), generated(domain, args.email))
    # Created 0600 from the start: the file never exists world-readable, not even for a moment.
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)

    token_note = ""
    if args.out == str(HERE / ".env") and (HERE / "secrets").is_dir() and write_metrics_token(HERE / "secrets"):
        token_note = ", secrets/metrics-token"
        if not (hasattr(os, "geteuid") and os.geteuid() == 0):
            print("Not root: run `sudo chown 0:10001 secrets/metrics-token && sudo chmod 440 secrets/metrics-token`")
            print("so the server can read its /metrics token (or run monitoring/setup.sh with sudo).")
    print(f"Wrote {out} (readable by you only). Secrets generated: POSTGRES_PASSWORD, SECRET_KEY, VERIFY_KEY,")
    print(f"ADMIN_PASSWORD, GRAFANA_ADMIN_PASSWORD, REDIS_PASSWORD{token_note}, reviewer accounts.")
    print("Keep a copy of this file somewhere safe and OFF this server —")
    print("without VERIFY_KEY a restored backup cannot open anyone's face template.")
    todo = blanks(text)
    if todo:
        print("\nStill to fill in before going live:")
        for key in todo:
            print(f"  {key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
