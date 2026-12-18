"""Creates the server's .env file. Run by SETUP.bat."""

import base64
import secrets
from pathlib import Path
from urllib.parse import quote_plus

env = Path(__file__).resolve().parents[1] / ".env"


def new_verify_key() -> str:
    """32 random bytes, base64url: seals face templates and ID images kept for review (v6.0)."""
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()


VERIFY_LINES = [
    "# v6.0 face + ID verification. VERIFY_KEY locks the stored face templates: NEVER change or lose it",
    "# (everyone would have to verify their face again). Keep a copy of this file somewhere safe.",
]


def admin_lines() -> list[str]:
    """v7.2: the operator review site at /admin (README.md, "Operator review site"). Left commented out, so the site
    is off until the owner wants it — with a strong password already written out, ready to uncomment."""
    return [
        "# v7.2 review ID checks in a browser instead of the command line: http://<this server>/admin",
        "# Uncomment the line below (or put your own password in it) to switch the site on. Without ADMIN_PASSWORD",
        "# /admin answers 404. Whoever has this password can see the ID photos of the people waiting for review,",
        "# so use a long one, keep it out of chat messages, and serve the site over HTTPS (DEPLOY.md).",
        f"# ADMIN_PASSWORD={secrets.token_urlsafe(18)}",
    ]


if env.exists():
    text = env.read_text(encoding="utf-8")
    lines = [line.strip() for line in text.splitlines()]
    added: list[str] = []
    note = ".env already exists - keeping it."
    if not any(line.startswith("VERIFY_KEY=") for line in lines):
        # an .env from before 6.0: add the one new secret, touch nothing else
        added += [*VERIFY_LINES, f"VERIFY_KEY={new_verify_key()}", "# AADHAAR_CERT_PATH=C:\\hey-secrets\\uidai-certificate.cer"]
        note = ".env already exists - kept it and added VERIFY_KEY (new in 6.0)."
    if not any(line.lstrip("# ").startswith("ADMIN_PASSWORD=") for line in lines):
        added += admin_lines()
        note = ".env already exists - kept it and added the settings that are new in this version."
    if added:
        with env.open("a", encoding="utf-8") as f:
            f.write(("" if text.endswith("\n") else "\n") + "\n".join([*added, ""]))
    print(note)
    raise SystemExit(0)

print()
print("PostgreSQL password")
print("-------------------")
password = ""
while not password:
    # No default. A password baked in here would end up in this public repository, and every copy of Hey
    # would share it.
    password = input("Type the password you chose when installing PostgreSQL: ").strip()
    if not password:
        print("  The database needs its password — there is no default.")
port = input("PostgreSQL port (just press Enter for 5432): ").strip() or "5432"

env.write_text(
    "\n".join(
        [
            "# Hey server settings",
            f"DATABASE_URL=postgresql+asyncpg://postgres:{quote_plus(password)}@localhost:{port}/hey",
            f"SECRET_KEY={secrets.token_urlsafe(48)}",
            *VERIFY_LINES,
            f"VERIFY_KEY={new_verify_key()}",
            "# Aadhaar Secure QR: UIDAI's public certificate, downloaded from UIDAI's official website (README.md)",
            "# AADHAAR_CERT_PATH=C:\\hey-secrets\\uidai-certificate.cer",
            *admin_lines(),
            "# Demo mode: the 6-digit sign-in code is shown in the app instead of sent by SMS",
            "DEMO_OTP=true",
            "HEY_ENV=development",
            "# SMS through Twilio Verify (app/sms.py). Copy these three from console.twilio.com — your",
            "# auth token is a password: it belongs here in .env and never in the repository.",
            "# Diagnose SMS problems with CHECK-SMS.bat.",
            "TWILIO_ACCOUNT_SID=",
            "TWILIO_AUTH_TOKEN=",
            "TWILIO_VERIFY_SID=",
            "# App Store launch (see DEPLOY.md): fill these in when you have them",
            "# APNS_KEY_PATH=C:\\hey-secrets\\AuthKey_XXXXXXXXXX.p8",
            "# APNS_KEY_ID=XXXXXXXXXX",
            "# APNS_TEAM_ID=XXXXXXXXXX",
            "# APNS_BUNDLE_ID=co.peacehaven.hey",
            "# REVIEW_PHONE=+10000000001",
            "# REVIEW_CODE=246810",
            "# REVIEW_PHONE_2=+10000000002",
            "# LEGAL_COMPANY=",
            "# LEGAL_ADDRESS=",
            "# CONTACT_EMAIL=",
            "",
        ]
    ),
    encoding="utf-8",
)
print("Saved settings to .env")
