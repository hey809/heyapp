"""v8.0 — is this server safe to point a stranger at?

The sharpest edge in Hey's configuration is `DEMO_OTP=true`. With it on, `POST /api/auth/start` hands the caller
the sign-in code for ANY phone number (`demo_code` in the reply, whenever `HEY_ENV` is `development`). That is not
a debugging convenience, it is a complete authentication bypass: anyone can sign in as anyone. The .env the owner
was given ships with `DEMO_OTP=true` AND `HEY_ENV=development`, so a server started as it came out of the box has
the bypass live — and a store reviewer pointed at it would be able to screenshot it.

Three layers, so no single forgotten line can expose it:
  1. `enforce_startup_safety()` — the server REFUSES to start when demo codes are on and HEY_ENV says anything but
     development. Called from the lifespan in app/main.py.
  2. `print_startup_banner()` — when it does start with demo codes on, it shouts on stderr, every start.
  3. `checks()` / `report()` — `python -m app.tools.ready` (and READY-CHECK.bat), the one command to run before a
     store review or a real user.

`/api/health` deliberately says nothing about any of this (SEC-001): it is public. The operator sees it on /admin.

THE SHIPPED DEFAULTS below are the values in the .env the owner was handed. They are in source control, in chat
logs and in anybody's copy of the project, so a server still using them has no secrets at all: the SECRET_KEY
forges sign-in tokens for any account, the VERIFY_KEY decrypts every stored face template, and the ADMIN_PASSWORD
opens the review site with its ID photos. They are listed here so the readiness check can recognise them — knowing
them grants nothing that reading the .env would not.
"""

import hashlib
import os
import sys
from dataclasses import dataclass

from .config import settings

SHIPPED_SECRET_KEY = "hey-dev-secret-key-change-in-production-2026"
SHIPPED_VERIFY_KEY = "0123456789abcdef" * 4

# The ADMIN_PASSWORD that shipped in earlier copies of Hey's .env, kept as a SHA-256 digest rather than the
# password itself. The other two above announce themselves as placeholders; this one was generated and looks
# like a real password, so printing it in a public repository would hand /admin — and the ID photos waiting
# for review there — to anyone who read this file on a server that has not rotated it yet. The digest detects
# it just as well, which is all this check needs to do.
SHIPPED_ADMIN_PASSWORD_SHA256 = "4e86e62123bcfcadfd01be369f064a17fe475de641083cd8dbf8678ed3fb4be6"

MUST = "must"
SHOULD = "should"


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    fix: str = ""
    level: str = MUST

    @property
    def blocking(self) -> bool:
        return self.level == MUST and not self.ok


# ---- the state of the dangerous switches ------------------------------------------------------------------------

def hey_env_is_set() -> bool:
    """Whether HEY_ENV is actually in the environment. Unset means `settings.hey_env` fell back to "development",
    which is the most likely accident there is: deploy the server, forget the variable, and demo codes are handed
    out to anyone who asks."""
    return bool(os.getenv("HEY_ENV", "").strip())


def demo_codes_live() -> bool:
    """Local sign-in codes are generated instead of (or as a fallback for) real SMS."""
    return bool(settings.demo_otp)


def demo_codes_returned() -> bool:
    """The code is actually put in the API reply — the full bypass."""
    return demo_codes_live() and settings.hey_env == "development"


def startup_refusal() -> str | None:
    """The one configuration the server will not start with: demo codes on, and HEY_ENV saying this is not a
    developer's machine. Returns the message to die with, or None to carry on."""
    if demo_codes_live() and settings.hey_env != "development":
        return (
            f"Hey will not start.\n"
            f"\n"
            f"  DEMO_OTP=true gives out sign-in codes for any phone number, and HEY_ENV={settings.hey_env!r}\n"
            f"  says this server is not a developer's machine.\n"
            f"\n"
            f"  Set DEMO_OTP=false in .env and start again. If this really is a development machine,\n"
            f"  set HEY_ENV=development as well — but never leave both on where anyone else can reach it.\n"
        )
    return None


def enforce_startup_safety() -> None:
    """Called at startup. Exits the process rather than serve a configuration that gives accounts away."""
    why = startup_refusal()
    if why:
        raise SystemExit(why)


# ---- the banner --------------------------------------------------------------------------------------------------

def demo_banner() -> str:
    """The boxed stderr warning, or "" when there is nothing wrong. Deliberately several lines: a single line
    scrolls past in a server log and nobody ever sees it."""
    if not demo_codes_live():
        return ""
    width = 78
    rule = "!" * width

    def row(text: str = "") -> str:
        return "!!  " + text.ljust(width - 6) + "!!"

    env_line = (f"HEY_ENV is not set, so it counts as 'development'"
                if not hey_env_is_set() else f"HEY_ENV={settings.hey_env}")
    lines = [
        "",
        rule,
        row(),
        row("DEMO SIGN-IN CODES ARE SWITCHED ON  (DEMO_OTP=true)"),
        row(),
        row("Anyone who can reach this server can ask for the sign-in code of ANY"),
        row("phone number and get it back in the reply. They can sign in as anyone:"),
        row("read their chats, send messages as them, delete their account."),
        row(),
        row(f"  {env_line}"),
        row(f"  Codes are returned to callers: {'YES' if demo_codes_returned() else 'no (HEY_ENV is not development)'}"),
        row(),
        row("This is for a developer's own machine ONLY. It must never be used"),
        row("with real users, and never be the server shown to an App Store or"),
        row("Google Play reviewer — the bypass is the first thing they'd find."),
        row(),
        row("To switch it off: set  DEMO_OTP=false  in .env and restart the server."),
        row("To check everything else: python -m app.tools.ready   (READY-CHECK.bat)"),
        row(),
        rule,
        "",
    ]
    return "\n".join(lines)


def print_startup_banner(stream=None) -> None:
    """Writes the banner to stderr (every start, never once-only). No-op when demo codes are off."""
    banner = demo_banner()
    if not banner:
        return
    out = sys.stderr if stream is None else stream
    out.write(banner + "\n")
    try:
        out.flush()
    except Exception:  # noqa: BLE001  (a StringIO in a test, a closed pipe in production)
        pass


def admin_warning() -> str:
    """One sentence for the red banner on /admin, where the operator actually looks. "" when there is nothing."""
    if not demo_codes_live():
        return ""
    extra = "Codes are handed back to callers." if demo_codes_returned() else "HEY_ENV is not development, so codes are not returned."
    return ("Demo sign-in codes are on (DEMO_OTP=true): anyone who can reach this server can sign in as anyone. "
            + extra + " Set DEMO_OTP=false in .env and restart before any real user or store reviewer uses it.")


# ---- the readiness check -----------------------------------------------------------------------------------------

def _twilio() -> Check:
    have = all((settings.twilio_account_sid, settings.twilio_auth_token, settings.twilio_verify_sid))
    return Check(
        "Real SMS (Twilio Verify)", have,
        "configured" if have else "not configured — nobody can receive a sign-in code",
        fix="Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_VERIFY_SID in .env (DEPLOY.md).",
    )


def _verify_key() -> Check:
    from .verify import store  # noqa: PLC0415

    raw = settings.verify_key
    if not raw:
        return Check("VERIFY_KEY (face and ID data)", False, "not set — face and ID verification answers 503",
                     fix="Run tools/make_env.py, or set VERIFY_KEY in .env to 32 random bytes (base64url).")
    if raw == SHIPPED_VERIFY_KEY:
        return Check("VERIFY_KEY (face and ID data)", False,
                     "still the shipped default — anyone with the project can decrypt every stored face template",
                     fix="Set VERIFY_KEY in .env to 32 random bytes of your own. NEVER change it once people have "
                         "verified: their templates could no longer be opened.")
    if not store.configured():
        return Check("VERIFY_KEY (face and ID data)", False, "set, but not a valid 32-byte key",
                     fix="VERIFY_KEY must be 32 bytes, as 64 hex characters or base64url.")
    return Check("VERIFY_KEY (face and ID data)", True, "set, 32 bytes, not the shipped default")


def _admin_password() -> Check:
    if not settings.admin_password_hash:
        return Check("Operator review site (/admin)", True,
                     "switched off (no ADMIN_PASSWORD) — /admin answers 404", level=SHOULD)
    # settings keeps only the hash, salted with SECRET_KEY, so the shipped default cannot be recognised from
    # it without the password. The environment variable is still readable here, and hashing it is enough.
    raw = os.getenv("ADMIN_PASSWORD", "").strip()
    if raw and hashlib.sha256(raw.encode()).hexdigest() == SHIPPED_ADMIN_PASSWORD_SHA256:
        return Check("Operator review site (/admin)", False,
                     "ADMIN_PASSWORD is still the shipped default — whoever has it can see the ID photos under review",
                     fix="Set ADMIN_PASSWORD in .env to a long password of your own, or remove it to switch /admin off.")
    return Check("Operator review site (/admin)", True, "password set, not the shipped default")


def _legal() -> Check:
    missing = [k for k, v in (("LEGAL_COMPANY", settings.legal_company), ("LEGAL_ADDRESS", settings.legal_address),
                              ("CONTACT_EMAIL", settings.contact_email),
                              ("LEGAL_JURISDICTION", settings.legal_jurisdiction)) if not v]
    return Check(
        "Legal pages filled in", not missing,
        "every operator detail is set" if not missing else "missing: " + ", ".join(missing),
        fix="Set them in .env. Until then /legal/privacy, /legal/terms and /legal/delete-account show TODO markers, "
            "and both stores reject an app whose policy pages are unfinished.",
    )


def _push() -> list[Check]:
    from .fcm import fcm  # noqa: PLC0415
    from .push import configured as apns_configured  # noqa: PLC0415

    ios = apns_configured()
    android = fcm.configured()
    return [
        Check("Push notifications — iPhone (APNs)", ios,
              "configured" if ios else "not configured — an iPhone gets no notifications and cannot be rung when closed",
              fix="Set APNS_KEY_PATH, APNS_KEY_ID, APNS_TEAM_ID in .env (DEPLOY.md).", level=SHOULD),
        Check("Push notifications — Android (FCM)", android,
              "configured" if android else "not configured — an Android phone gets no notifications and cannot be rung",
              fix="Set FCM_CREDENTIALS_PATH (the service-account JSON) and FCM_PROJECT_ID in .env (DEPLOY.md).",
              level=SHOULD),
    ]


def checks() -> list[Check]:
    """Everything that must be true before a real user or a store reviewer touches this server."""
    out: list[Check] = []

    out.append(Check(
        "Demo sign-in codes off", not demo_codes_live(),
        "DEMO_OTP is false" if not demo_codes_live()
        else "DEMO_OTP=true — anyone can ask for any number's sign-in code and sign in as that person",
        fix="Set DEMO_OTP=false in .env and restart the server.",
    ))

    env_set, env_name = hey_env_is_set(), settings.hey_env
    out.append(Check(
        "HEY_ENV says production", env_set and env_name == "production",
        f"HEY_ENV={env_name}" if env_set else "HEY_ENV is not set, so it counts as 'development'",
        fix="Put HEY_ENV=production in .env. It stops sign-in codes ever being returned in a reply and makes the "
            "/admin session cookie Secure.",
    ))

    key_ok = bool(settings.secret_key) and settings.secret_key != SHIPPED_SECRET_KEY and len(settings.secret_key) >= 32
    out.append(Check(
        "SECRET_KEY is your own", key_ok,
        "set, long, not the shipped default" if key_ok
        else ("still the shipped default — anyone with the project can forge a sign-in token for any account"
              if settings.secret_key == SHIPPED_SECRET_KEY
              else "missing or too short (everyone is signed out on every restart)"),
        fix="Set SECRET_KEY in .env to at least 32 random characters of your own. Changing it signs everyone out once.",
    ))

    out.append(_legal())
    out.append(_twilio())
    out.append(_verify_key())
    out.append(_admin_password())

    is_pg = settings.database_url.startswith("postgresql")
    out.append(Check(
        "Database", is_pg, "PostgreSQL" if is_pg else "SQLite — fine for trying Hey out, not for real users",
        fix="Point DATABASE_URL at PostgreSQL (DEPLOY.md) and start again.", level=SHOULD,
    ))

    origins = list(settings.cors_origins)
    https_ok = bool(origins) and all(o.startswith("https://") for o in origins)
    out.append(Check(
        "HTTPS and CORS", https_ok,
        "CORS_ORIGINS are https:// addresses" if https_ok
        else ("CORS_ORIGINS is '*' — any website can call this API from a browser" if "*" in origins
              else "CORS_ORIGINS has a non-https address"),
        fix="Set CORS_ORIGINS to your own https:// address. The server itself must sit behind HTTPS (a tunnel or a "
            "reverse proxy) and port 8000 must not be reachable from outside — this check cannot see that for you.",
        level=SHOULD,
    ))

    reviewers = settings.review_accounts()
    out.append(Check(
        "Store reviewer accounts", len(reviewers) >= 2,
        f"{len(reviewers)} set" if reviewers else "none set",
        fix="Set REVIEW_PHONE/REVIEW_CODE and REVIEW_PHONE_2/REVIEW_CODE_2 in .env so a reviewer can sign in without "
            "an SMS, and sign in to both once to fill the profiles.",
        level=SHOULD,
    ))

    out.extend(_push())
    return out


def report(argv: list[str] | None = None, out=None) -> int:
    """Prints the checks. Returns 0 when everything that MUST pass passes, 1 otherwise."""
    stream = sys.stdout if out is None else out
    items = checks()
    blocking = [c for c in items if c.blocking]
    warnings = [c for c in items if c.level == SHOULD and not c.ok]

    stream.write("Hey server — readiness check\n")
    stream.write("=" * 72 + "\n\n")
    for c in items:
        mark = "OK  " if c.ok else ("FAIL" if c.level == MUST else "WARN")
        stream.write(f"[{mark}] {c.name}\n")
        stream.write(f"        {c.detail}\n")
        if not c.ok and c.fix:
            for line in _wrap(c.fix, 64):
                stream.write(f"        -> {line}\n")
        stream.write("\n")

    stream.write("=" * 72 + "\n")
    if blocking:
        stream.write(f"NOT READY — {len(blocking)} thing(s) must change before a real user or a store reviewer "
                     f"uses this server:\n")
        for c in blocking:
            stream.write(f"  - {c.name}\n")
    else:
        stream.write("READY — everything that must be true is true.\n")
    if warnings:
        stream.write(f"\n{len(warnings)} warning(s) worth looking at:\n")
        for c in warnings:
            stream.write(f"  - {c.name}: {c.detail}\n")
    stream.write("\nThis checks the server's settings only. It cannot see your backups, your HTTPS certificate or\n"
                 "whether port 8000 is exposed — DEPLOY.md's go-live checklist covers those.\n")
    return 1 if blocking else 0


def _wrap(text: str, width: int) -> list[str]:
    words, lines, line = text.split(), [], ""
    for w in words:
        if line and len(line) + 1 + len(w) > width:
            lines.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    if line:
        lines.append(line)
    return lines
