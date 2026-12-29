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
import ipaddress
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from urllib.parse import urlsplit

from .config import settings

SHIPPED_SECRET_KEY = "hey-dev-secret-key-change-in-production-2026"
SHIPPED_VERIFY_KEY = "0123456789abcdef" * 4

# The ADMIN_PASSWORD that shipped in earlier copies of Hey's .env, kept as a SHA-256 digest rather than the
# password itself. The other two above announce themselves as placeholders; this one was generated and looks
# like a real password, so printing it in a public repository would hand /admin — and the ID photos waiting
# for review there — to anyone who read this file on a server that has not rotated it yet. The digest detects
# it just as well, which is all this check needs to do.
SHIPPED_ADMIN_PASSWORD_SHA256 = "4e86e62123bcfcadfd01be369f064a17fe475de641083cd8dbf8678ed3fb4be6"

# Night 2: values that are just as public as the shipped defaults, because they are printed in this repository —
# the test suite's keys (tests/conftest.py). A server started with a copy of the test environment has no secrets.
PUBLIC_SECRET_KEYS = {SHIPPED_SECRET_KEY, "test-secret-key-for-unit-tests-only-0123456789"}
PUBLIC_VERIFY_KEYS = {SHIPPED_VERIFY_KEY, "dGVzdC1vbmx5LXZlcmlmeS1rZXktMzItYnl0ZXMhISE="}
# Words that mean a value was copied from documentation rather than generated.
PLACEHOLDER_MARKERS = ("change-me", "changeme", "change_me", "change-in-production", "placeholder", "example",
                       "your-", "your_", "<", ">", "todo", "xxxx")
ADMIN_PASSWORD_MIN = 16
# Passwords a PostgreSQL install is commonly left with, and the ones this project's own docs and CI use.
WELL_KNOWN_DB_PASSWORDS = {"postgres", "password", "devpassword", "admin", "root", "hey", "secret", "changeme",
                           "your_password_url_encoded", "choose-a-strong-one", "x"}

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
            f"  set HEY_ENV=development as well, but never leave both on where anyone else can reach it.\n"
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
        row("Google Play reviewer: the bypass is the first thing they'd find."),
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
        "configured" if have else "not configured, so nobody can receive a sign-in code",
        fix="Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_VERIFY_SID in .env (DEPLOY.md).",
    )


def _sms_caps() -> Check:
    """Night 5 (A8): what a stranger can make the owner pay for sign-in codes, and a list that could not be read."""
    from . import smsguard  # noqa: PLC0415

    d = smsguard.describe()
    where = "every country" if d["all_countries"] else (", ".join(d["countries"]) or "NO country (the list could not be read)")
    detail = (f"codes go to {where}; at most {d['per_minute']} a minute, {d['per_hour']} an hour and {d['per_day']} a day "
              f"for the whole server (0 = no limit)")
    if d["unreadable"]:
        return Check("Sign-in SMS limits", False, f"could not read: {', '.join(d['unreadable'])}. {detail}",
                     fix="SMS_COUNTRIES and SMS_BLOCKED_PREFIXES take country codes (IN), names or number prefixes "
                         "(+91), separated by commas.", level=SHOULD)
    if d["all_countries"]:
        return Check("Sign-in SMS limits", False, detail,
                     fix="Set SMS_COUNTRIES in .env to the countries you serve (for example IN): SMS-pumping fraud "
                         "uses expensive foreign number ranges. docs/RUNBOOK.md, \"The SMS bill\".", level=SHOULD)
    return Check("Sign-in SMS limits", True, detail, level=SHOULD)


def _verify_key() -> Check:
    from .verify import store  # noqa: PLC0415

    raw = settings.verify_key
    if not raw:
        return Check("VERIFY_KEY (face and ID data)", False, "not set, so face and ID verification answers 503",
                     fix="Run tools/make_env.py, or set VERIFY_KEY in .env to 32 random bytes (base64url).")
    if raw in PUBLIC_VERIFY_KEYS:
        what = ("still the shipped default" if raw == SHIPPED_VERIFY_KEY
                else "the test suite's key, which is printed in this public repository")
        return Check("VERIFY_KEY (face and ID data)", False,
                     f"{what}: anyone with the project can decrypt every stored face template",
                     fix="Set VERIFY_KEY in .env to 32 random bytes of your own. NEVER change it once people have "
                         "verified: their templates could no longer be opened.")
    if not store.configured():
        return Check("VERIFY_KEY (face and ID data)", False, "set, but not a valid 32-byte key",
                     fix="VERIFY_KEY must be 32 bytes, as 64 hex characters or base64url.")
    return Check("VERIFY_KEY (face and ID data)", True, "set, 32 bytes, not the shipped default")


def _admin_password() -> Check:
    if not settings.admin_password_hash:
        return Check("Operator review site (/admin)", True,
                     "switched off (no ADMIN_PASSWORD), so /admin answers 404", level=SHOULD)
    # settings keeps only the hash, salted with SECRET_KEY, so the shipped default cannot be recognised from
    # it without the password. The environment variable is still readable here, and hashing it is enough.
    raw = os.getenv("ADMIN_PASSWORD", "").strip()
    if raw and hashlib.sha256(raw.encode()).hexdigest() == SHIPPED_ADMIN_PASSWORD_SHA256:
        return Check("Operator review site (/admin)", False,
                     "ADMIN_PASSWORD is still the shipped default, and whoever has it can see the ID photos under review",
                     fix="Set ADMIN_PASSWORD in .env to a long password of your own, or remove it to switch /admin off.")
    if raw and len(raw) < ADMIN_PASSWORD_MIN:
        return Check("Operator review site (/admin)", False,
                     f"ADMIN_PASSWORD is shorter than {ADMIN_PASSWORD_MIN} characters, and it guards photographs of "
                     "people's identity documents",
                     fix=f"Set ADMIN_PASSWORD in .env to {ADMIN_PASSWORD_MIN}+ characters (a passphrase of four or more "
                         "random words is fine), or remove it to switch /admin off.")
    return Check("Operator review site (/admin)", True, "password set, not the shipped default")


def _admin_cookie() -> Check:
    """ADMIN_INSECURE_COOKIE=true drops `Secure` from the /admin session cookie for every request, not only local
    ones. On a production server that cookie would then travel over plain http if anything ever sent it there.
    A warning rather than a refusal only because a tunnel that terminates TLS elsewhere legitimately needs it."""
    bad = bool(settings.admin_insecure_cookie) and bool(settings.admin_password_hash) and settings.hey_env == "production"
    return Check(
        "Operator session cookie is Secure", not bad,
        "ADMIN_INSECURE_COOKIE=true on a production server: the /admin cookie may be sent over plain http" if bad
        else "Secure (HTTPS only)",
        fix="Remove ADMIN_INSECURE_COOKIE from .env (or set it to false). Behind Caddy or a Cloudflare tunnel it is "
            "never needed: the proxy tells the server the request was HTTPS.",
        level=SHOULD,
    )


def _looks_like_placeholder(value: str) -> bool:
    low = value.lower()
    return any(m in low for m in PLACEHOLDER_MARKERS)


def _secret_key() -> Check:
    key = settings.secret_key or ""
    if key in PUBLIC_SECRET_KEYS:
        detail = ("still the shipped default" if key == SHIPPED_SECRET_KEY
                  else "the test suite's key, which is printed in this public repository")
        detail += ": anyone with the project can forge a sign-in token for any account"
    elif len(key) < 32:
        detail = "missing or too short (everyone is signed out on every restart)"
    elif _looks_like_placeholder(key):
        detail = "looks like a placeholder copied from the documentation, not a random value"
    elif len(set(key)) < 12:
        detail = "long, but made of very few different characters, so not random"
    else:
        return Check("SECRET_KEY is your own", True, "set, long, not the shipped default")
    return Check("SECRET_KEY is your own", False, detail,
                 fix="Set SECRET_KEY in .env to at least 32 random characters of your own, e.g. the output of "
                     "`python -c \"import secrets; print(secrets.token_urlsafe(48))\"`. Changing it signs everyone "
                     "out once.")


def _database() -> list[Check]:
    from sqlalchemy.engine import make_url  # noqa: PLC0415

    url = settings.database_url
    is_pg = url.startswith("postgresql")
    prod = settings.hey_env == "production"
    out = [Check(
        "Database", is_pg,
        "PostgreSQL" if is_pg else ("SQLite on a production server: one file, no concurrent writers, no pg_dump "
                                    "backups" if prod else "SQLite: fine for trying Hey out, not for real users"),
        fix="Point DATABASE_URL at PostgreSQL (deploy/README.md sets it up in Docker) and start again.",
        level=MUST if prod else SHOULD,
    )]
    if is_pg:
        try:
            pw = make_url(url).password or ""
        except Exception:  # noqa: BLE001  (a malformed URL fails at start-up with its own message)
            pw = ""
        weak = (not pw) or pw.lower() in WELL_KNOWN_DB_PASSWORDS or len(pw) < 12
        out.append(Check(
            "Database password", not weak,
            "a well-known or short password" if weak else "set, not a well-known one",
            fix="Give the database user a long random password (deploy/README.md generates one) and put it, "
                "URL-encoded, in DATABASE_URL. Never publish PostgreSQL's port 5432.",
            level=SHOULD,
        ))
    return out


def _host_is_unusable(host: str) -> str:
    """Why a phone could not use this host, or "" when it looks like a real public name."""
    host = host.lower().strip("[]")
    if not host:
        return "has no host name"
    if host == "localhost" or host.endswith((".localhost", ".local", ".lan", ".internal")):
        return "is a name only this machine or this network knows"
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if ip.is_loopback or ip.is_private or ip.is_link_local:
            return "is a private address no phone outside your network can reach"
        return "is a bare IP address. Use a domain name (Let's Encrypt and the stores want one)"
    if host.endswith(".trycloudflare.com"):
        return "is a quick tunnel, which gets a new address every start"
    if "." not in host:
        return "is not a full domain name"
    return ""


def public_url() -> str:
    """PUBLIC_URL: the https:// address the apps are built with (the HEY_SERVER_URL CI secret). Read here only —
    the server itself never needs to know its own address. deploy/docker-compose.yml sets it from HEY_DOMAIN."""
    return os.getenv("PUBLIC_URL", "").strip()


def _public_url() -> Check:
    raw = public_url()
    name = "Public address (PUBLIC_URL)"
    if not raw:
        return Check(name, False, "not set, so this check cannot see the address the apps use",
                     fix="Set PUBLIC_URL in .env to the https:// address the apps are built with, the same value as the "
                         "HEY_SERVER_URL CI secret (deploy/README.md does this from HEY_DOMAIN).", level=SHOULD)
    parts = urlsplit(raw)
    if parts.scheme != "https":
        why = "is plain http: iOS refuses it and sign-in tokens would cross the network in clear" \
            if parts.scheme == "http" else "does not start with https://"
        return Check(name, False, f"PUBLIC_URL {why}",
                     fix="Serve the server over HTTPS (Caddy in deploy/ does it for you) and set PUBLIC_URL=https://hey.<your domain>.")
    why = _host_is_unusable(parts.hostname or "")
    if why:
        return Check(name, False, f"PUBLIC_URL {why}",
                     fix="Use a permanent public domain such as https://hey.<your domain> (deploy/README.md), and build "
                         "the apps with that same address.")
    return Check(name, True, "https:// on a public domain")


def _backup_days() -> Check:
    from .routers.legal import DELETE_DAYS  # noqa: PLC0415

    ok = 0 < settings.backup_days <= DELETE_DAYS
    return Check(
        "Backups kept no longer than the deletion promise", ok,
        f"BACKUP_DAYS={settings.backup_days}" + ("" if ok else f", but the legal pages promise deletion within "
                                                               f"{DELETE_DAYS} days and now carry a 'not ready' banner"),
        fix=f"Set BACKUP_DAYS to 1–{DELETE_DAYS} in .env, and make the backup job keep exactly that many days "
            "(deploy/backup.sh reads the same variable).",
    )


def _probe_write(directory) -> None:
    """Create and delete one file in `directory`; raises OSError when the server could not store a file there."""
    with tempfile.NamedTemporaryFile(dir=directory, prefix=".hey-ready-", delete=True) as f:
        f.write(b"ok")


def _data_dir() -> Check:
    try:
        _probe_write(settings.attachments_dir)
    except OSError as exc:
        return Check("Data folder is writable", False,
                     f"cannot write to DATA_DIR ({exc.__class__.__name__}), so uploads, photos and ID checks will fail",
                     fix="Make DATA_DIR writable by the user the server runs as (in Docker: the hey-data volume belongs "
                         "to uid 10001; deploy/README.md 'Troubleshooting').")
    return Check("Data folder is writable", True, "yes")


def _models() -> Check:
    from .verify.face import FAS, SFACE, YUNET  # noqa: PLC0415

    names = [YUNET, SFACE, *(n for n, _ in FAS)]
    missing = [n for n in names if not (settings.models_dir / n).is_file()]
    return Check(
        "Face models present", not missing,
        "all present" if not missing else f"{len(missing)} of {len(names)} missing from MODELS_DIR",
        fix="Ship the server's models/ folder with it (the Docker image copies it) or point MODELS_DIR at it. "
            "Without them every face check fails.",
    )


def _file_setting(env_key: str, path: str) -> str:
    """"" when unset or present; a sentence when the setting names a file that is not there."""
    from pathlib import Path  # noqa: PLC0415

    if path and not Path(path).is_file():
        return f"{env_key} is set but there is no file at that path"
    return ""


def _aadhaar() -> Check:
    raw = settings.aadhaar_cert_path
    gap = _file_setting("AADHAAR_CERT_PATH", raw)
    return Check(
        "Aadhaar certificate", not gap,
        gap or ("set" if raw else "not set, so every Aadhaar goes to operator review (allowed)"),
        fix="Put UIDAI's public certificate where AADHAAR_CERT_PATH points (in Docker: deploy/secrets/, mounted at "
            "/run/hey-secrets/), or remove the setting.",
        level=SHOULD,
    )


def _ice() -> list[Check]:
    raw = settings.ice_servers.strip()
    if not raw:
        return [Check("Calls: TURN server", False, "none, only Google's public STUN, so calls fail on many mobile "
                      "networks and strict Wi-Fi", fix="Add a TURN server to ICE_SERVERS (JSON list; coturn on the same "
                      "VPS, or a hosted one). deploy/README.md has the line.", level=SHOULD)]
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, list):
            raise ValueError("not a list")
    except ValueError:
        return [Check("Calls: ICE_SERVERS", False,
                      "ICE_SERVERS is not a JSON list, so the server silently ignores it and hands out STUN only",
                      fix='Write it as JSON on one line: ICE_SERVERS=[{"urls":["turn:turn.<domain>:3478"],'
                          '"username":"<user>","credential":"<password>"}]')]
    urls = [u for s in parsed if isinstance(s, dict) for u in
            ((s.get("urls"),) if isinstance(s.get("urls"), str) else (s.get("urls") or ()))]
    has_turn = any(isinstance(u, str) and u.lower().startswith(("turn:", "turns:")) for u in urls)
    return [Check("Calls: TURN server", has_turn, "configured" if has_turn else "ICE_SERVERS has no turn: address",
                  fix="Add a turn: (or turns:) entry with a username and credential to ICE_SERVERS.", level=SHOULD)]


_GUESSABLE_CODES = {"123456", "654321", "000000", "111111", "123123", "121212", "112233", "246810", "135790",
                    "999999", "888888", "777777", "666666", "555555", "444444", "333333", "222222", "012345"}


def _reviewers() -> Check:
    reviewers = settings.review_accounts()
    fix = ("Set REVIEW_PHONE/REVIEW_CODE and REVIEW_PHONE_2/REVIEW_CODE_2 in .env so a reviewer can sign in without "
           "an SMS: +10000000001 and +10000000002 (no real phone has a +1 000 number) and a random 6–8 digit "
           "code. Sign in to both once to fill the profiles. docs/RELEASE.md 'Reviewer accounts'.")
    if len(reviewers) < 2:
        return Check("Store reviewer accounts", False, f"{len(reviewers)} set" if reviewers else "none set",
                     fix=fix, level=SHOULD)
    weak = [c for c in set(reviewers.values())
            if not c.isdigit() or len(c) < 6 or c in _GUESSABLE_CODES or len(set(c)) <= 2]
    if weak:
        return Check("Store reviewer accounts", False,
                     "a reviewer code is short or easy to guess, and anyone who guesses it is signed in as that account",
                     fix="Use a random 6–8 digit code: python -c \"import secrets; print(secrets.randbelow(10**6)"
                         ":06d)\", and put the new one in both stores' review notes.", level=SHOULD)
    return Check("Store reviewer accounts", True, f"{len(reviewers)} set")


def _running_as_root() -> Check:
    root = hasattr(os, "geteuid") and os.geteuid() == 0
    return Check("Not running as root", not root,
                 "the server process runs as root" if root else "yes",
                 fix="Run the server as an unprivileged user (the Docker image runs as uid 10001; the systemd unit in "
                     "docs/DEPLOY.md uses User=hey).", level=SHOULD)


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
    # A path that names no file is the usual Docker mistake (the secrets folder not mounted, or the host path used
    # instead of the container's). Say so rather than "not configured", which sends the owner to the wrong place.
    ios_gap = _file_setting("APNS_KEY_PATH", settings.apns_key_path)
    android_gap = _file_setting("FCM_CREDENTIALS_PATH", settings.fcm_credentials_path)
    return [
        Check("Push notifications: iPhone (APNs)", ios,
              "configured" if ios else (ios_gap + ", so no iPhone notifications" if ios_gap else
                                        "not configured: an iPhone gets no notifications and cannot be rung when closed"),
              fix="Set APNS_KEY_PATH, APNS_KEY_ID, APNS_TEAM_ID in .env (DEPLOY.md).", level=SHOULD),
        Check("Push notifications: Android (FCM)", android,
              "configured" if android else (android_gap + ", so no Android notifications" if android_gap else
                                            "not configured: an Android phone gets no notifications and cannot be rung"),
              fix="Set FCM_CREDENTIALS_PATH (the service-account JSON) and FCM_PROJECT_ID in .env (DEPLOY.md).",
              level=SHOULD),
    ]


def _metrics_token() -> Check:
    """Night 3 (DO4): the Prometheus scrape token (app/metrics.py). Off is fine; on with a weak, public or unreadable
    token is not — /metrics would then be either open to guessing or silently off while the dashboards say "down"."""
    from . import metrics  # noqa: PLC0415

    name = "Monitoring token (/metrics)"
    raw = (os.environ.get("METRICS_TOKEN") or "").strip()
    path = (os.environ.get("METRICS_TOKEN_FILE") or "").strip()
    if not raw and not path:
        return Check(name, True, "off: /metrics answers 404 (no METRICS_TOKEN / METRICS_TOKEN_FILE)", level=SHOULD)
    token = metrics.load_token()
    fix = ("Write a long random token (deploy/make_env.py --metrics-token makes deploy/secrets/metrics-token) and set "
           "METRICS_TOKEN_FILE=/run/hey-secrets/metrics-token; the file must be readable by uid 10001 (docs/RUNBOOK.md).")
    if not token:
        why = "the token file can't be read" if path and not raw else f"the token is shorter than {metrics.TOKEN_MIN} characters"
        return Check(name, False, f"/metrics is OFF: {why}", fix=fix, level=SHOULD)
    if _looks_like_placeholder(token):
        return Check(name, False, "the token looks copied from documentation", fix=fix, level=SHOULD)
    return Check(name, True, "on, with a token of a safe length", level=SHOULD)


def checks() -> list[Check]:
    """Everything that must be true before a real user or a store reviewer touches this server."""
    out: list[Check] = []

    out.append(Check(
        "Demo sign-in codes off", not demo_codes_live(),
        "DEMO_OTP is false" if not demo_codes_live()
        else "DEMO_OTP=true: anyone can ask for any number's sign-in code and sign in as that person",
        fix="Set DEMO_OTP=false in .env and restart the server.",
    ))

    env_set, env_name = hey_env_is_set(), settings.hey_env
    out.append(Check(
        "HEY_ENV says production", env_set and env_name == "production",
        f"HEY_ENV={env_name}" if env_set else "HEY_ENV is not set, so it counts as 'development'",
        fix="Put HEY_ENV=production in .env. It stops sign-in codes ever being returned in a reply and makes the "
            "/admin session cookie Secure.",
    ))

    out.append(_secret_key())

    out.append(_legal())
    out.append(_twilio())
    out.append(_sms_caps())
    out.append(_verify_key())
    out.append(_admin_password())

    out.extend(_database())
    out.append(_public_url())

    origins = list(settings.cors_origins)
    https_ok = bool(origins) and all(o.startswith("https://") for o in origins)
    pub_parts = urlsplit(public_url())
    pub_origin = f"https://{pub_parts.netloc}" if pub_parts.scheme == "https" and pub_parts.netloc else ""
    # Hey for web is served from the same origin as the API, and same-origin requests need no CORS at all, so the
    # public address only appears here as the obvious value to put in place of '*'.
    wanted = f" ({pub_origin})" if pub_origin else ""
    out.append(Check(
        "HTTPS and CORS", https_ok,
        "CORS_ORIGINS are https:// addresses" if https_ok
        else ("CORS_ORIGINS is '*', so any website can call this API from a browser" if "*" in origins
              else "CORS_ORIGINS has a non-https address"),
        fix=f"Set CORS_ORIGINS to your own https:// address{wanted}. The server itself must sit behind HTTPS (a tunnel "
            "or a reverse proxy) and port 8000 must not be reachable from outside. This check cannot see that for you.",
        level=SHOULD,
    ))

    out.append(_reviewers())
    out.append(_admin_cookie())
    out.append(_backup_days())
    out.append(_data_dir())
    out.append(_models())
    out.extend(_ice())
    out.append(_aadhaar())
    out.append(_running_as_root())
    out.append(_metrics_token())

    out.extend(_push())
    return out


def report(argv: list[str] | None = None, out=None) -> int:
    """Prints the checks. Returns 0 when everything that MUST pass passes, 1 otherwise."""
    stream = sys.stdout if out is None else out
    items = checks()
    blocking = [c for c in items if c.blocking]
    warnings = [c for c in items if c.level == SHOULD and not c.ok]

    stream.write("Hey server: readiness check\n")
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
        stream.write(f"NOT READY: {len(blocking)} thing(s) must change before a real user or a store reviewer "
                     f"uses this server:\n")
        for c in blocking:
            stream.write(f"  - {c.name}\n")
    else:
        stream.write("READY: everything that must be true is true.\n")
    if warnings:
        stream.write(f"\n{len(warnings)} warning(s) worth looking at:\n")
        for c in warnings:
            stream.write(f"  - {c.name}: {c.detail}\n")
    stream.write("\nThis checks the server's settings only. It cannot see your backups, your HTTPS certificate or\n"
                 "whether port 8000 is exposed. DEPLOY.md's go-live checklist covers those.\n")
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
