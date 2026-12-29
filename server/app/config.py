"""Settings, read from environment variables or a .env file next to the app folder."""

import os
import secrets
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _cap(name: str, default: int) -> int:
    """Night 5 (A8): a limit that guards money. 0 switches it off on purpose; a typo or a negative number must not,
    so anything that is not a whole number of 0 or more counts as the default."""
    try:
        value = int(os.getenv(name, "").strip() or default)
    except ValueError:
        return default
    return value if value >= 0 else default


ADMIN_HASH_ROUNDS = 120_000


def hash_admin_password(password: str, salt: str = "") -> str:
    """v7.2 operator review site (/admin): ADMIN_PASSWORD is turned into this hash when the server starts and the
    typed-in password is hashed the same way at every login, so the password itself is never held in memory after
    start-up and never compared as text. PBKDF2-HMAC-SHA256, SECRET_KEY as the salt (so the hash is useless on another
    server). No password -> "" : the review site answers 404 and does not exist."""
    import hashlib  # noqa: PLC0415

    if not password:
        return ""
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), (salt or settings.secret_key).encode("utf-8"), ADMIN_HASH_ROUNDS).hex()


class Settings:
    def __init__(self) -> None:
        self.database_url = os.getenv("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/hey")
        # Night 3 (DO1): the connection pool of ONE server process (PostgreSQL only; SQLite ignores these). One process
        # is CPU-bound long before it runs out of connections: measured with 50 concurrent clients, 5 + 10, 10 + 10 and
        # 20 + 20 gave the same throughput (within noise), so the default stays SQLAlchemy's 5 + 10 — which is also what
        # deploy/docker-compose.yml sizes PG_MAX_CONNECTIONS by (HEY_REPLICAS x (DB_POOL_SIZE + DB_MAX_OVERFLOW), plus
        # a few for backups and psql). DB_POOL_TIMEOUT: how long a request waits for a free connection before it fails
        # with 503 (app/errors.py) — 10 s rather than 30, so an overloaded server sheds load instead of piling it up.
        self.db_pool_size = max(1, int(os.getenv("DB_POOL_SIZE", "5")))
        self.db_max_overflow = max(0, int(os.getenv("DB_MAX_OVERFLOW", "10")))
        self.db_pool_timeout = max(1.0, float(os.getenv("DB_POOL_TIMEOUT", "10")))

        self.secret_key = os.getenv("SECRET_KEY", "")
        if not self.secret_key:
            self.secret_key = secrets.token_urlsafe(48)
            warnings.warn("SECRET_KEY is not set; using a random key. Everyone is signed out on restart.")

        # Environment: "development" shows codes in responses; "production" never does.
        self.hey_env = os.getenv("HEY_ENV", "development").strip().lower() or "development"
        # Demo mode: the sign-in code is sent back to the app instead of by SMS.
        self.demo_otp = _bool("DEMO_OTP", False)
        # Real SMS through Twilio Verify (see app/sms.py). Leave empty to keep demo codes only.
        self.twilio_account_sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        self.twilio_auth_token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        self.twilio_verify_sid = os.getenv("TWILIO_VERIFY_SID", "").strip()
        # Legacy MSG91 settings (ignored; kept so old .env files don't crash on startup).
        self.msg91_authkey = os.getenv("MSG91_AUTHKEY", "").strip()
        self.msg91_template_id = os.getenv("MSG91_TEMPLATE_ID", "").strip()
        # Night 5 (N5-A8-1..6, app/smsguard.py): every sign-in code is a paid SMS, and POST /api/auth/start needs no
        # account. These bound what a stranger can make the owner pay; they count only real (Twilio) sends, never
        # demo codes or review accounts. 0 switches one cap off. docs/RUNBOOK.md "The SMS bill" has the arithmetic.
        # SMS_COUNTRIES: the allow-list, e.g. "IN" or "+91,+971,GB". Country codes (IN) or number prefixes (+91,
        # +1202). Empty = every country (as before night 5). SMS_BLOCKED_PREFIXES: never texted, even inside an
        # allowed country (e.g. "+1473,+1876": +1 is also two dozen expensive Caribbean destinations).
        self.sms_countries = os.getenv("SMS_COUNTRIES", "").strip()
        self.sms_blocked_prefixes = os.getenv("SMS_BLOCKED_PREFIXES", "").strip()
        # Per address (an IPv6 client is its /64), and per IPv6 /48 (one free tunnel is 65,536 /64s).
        self.sms_max_per_ip_hour = _cap("SMS_MAX_PER_IP_HOUR", 20)
        self.sms_max_per_ip_day = _cap("SMS_MAX_PER_IP_DAY", 60)
        self.sms_max_per_net_hour = _cap("SMS_MAX_PER_NET_HOUR", 40)
        # Per number per day (per hour is security.phone_code_limit, 5), and per block of 1,000 consecutive numbers.
        self.sms_max_per_number_day = _cap("SMS_MAX_PER_NUMBER_DAY", 10)
        self.sms_max_per_prefix_hour = _cap("SMS_MAX_PER_PREFIX_HOUR", 10)
        # Per country (dial code), and for the whole server. These five are counted in the database, so a restart
        # or a second worker does not hand out a fresh allowance. Worst day at the defaults: 1,000 SMS.
        self.sms_max_per_country_hour = _cap("SMS_MAX_PER_COUNTRY_HOUR", 100)
        self.sms_max_per_country_day = _cap("SMS_MAX_PER_COUNTRY_DAY", 500)
        self.sms_max_per_minute = _cap("SMS_MAX_PER_MINUTE", 20)
        self.sms_max_per_hour = _cap("SMS_MAX_PER_HOUR", 200)
        self.sms_max_per_day = _cap("SMS_MAX_PER_DAY", 1000)

        self.data_dir = Path(os.getenv("DATA_DIR", str(ROOT / "data"))).resolve()
        self.attachments_dir = self.data_dir / "attachments"
        self.attachments_dir.mkdir(parents=True, exist_ok=True)

        self.max_upload_mb = int(os.getenv("MAX_UPLOAD_MB", "60"))
        # v8.0 storage limits per account (chat files only: profile and group photos are not counted).
        # PENDING = uploaded but not yet sent in any message. That is the disk-filling abuse — upload 60 MB to
        # "Message yourself" over and over, never send — so it gets a tight ceiling; a real person waiting to send a
        # few videos is far below it. TOTAL = everything the account has sent and not deleted; generous, and deleting
        # a message for everyone frees its space. 0 switches a limit off.
        self.max_pending_upload_bytes = int(os.getenv("MAX_PENDING_UPLOAD_MB", "500")) * 1024 * 1024
        self.max_account_storage_bytes = int(os.getenv("MAX_ACCOUNT_STORAGE_MB", "5120")) * 1024 * 1024
        # JSON list of ICE servers for calls, e.g. [{"urls":["turn:turn.example.com:3478"],"username":"u","credential":"p"}]
        self.ice_servers = os.getenv("ICE_SERVERS", "")
        self.token_days = int(os.getenv("TOKEN_DAYS", "30"))
        self.cors_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]

        # v5.2 Apple push notifications (app/push.py). Token-based auth with a .p8 key from the Apple developer portal.
        # Leave APNS_KEY_PATH empty to switch push off (every push call is then a no-op).
        self.apns_key_path = os.getenv("APNS_KEY_PATH", "").strip()
        self.apns_key_id = os.getenv("APNS_KEY_ID", "").strip()
        self.apns_team_id = os.getenv("APNS_TEAM_ID", "").strip()
        self.apns_bundle_id = os.getenv("APNS_BUNDLE_ID", "co.peacehaven.hey").strip() or "co.peacehaven.hey"
        # "production" (App Store / TestFlight builds) or "sandbox" (builds run from Xcode). A device that registers
        # with "sandbox": true always uses the sandbox, whatever this says.
        self.apns_env = os.getenv("APNS_ENV", "production").strip().lower() or "production"

        # v8.0 Firebase Cloud Messaging (app/fcm.py) — Android push, alongside APNs. FCM_CREDENTIALS_PATH is the
        # service-account JSON downloaded from the Firebase console (Project settings → Service accounts → Generate
        # new private key); FCM_PROJECT_ID is the Firebase project id. Leave either empty and Android push is a
        # complete no-op, exactly as APNs is without a .p8 key. The file holds a PRIVATE KEY: keep it out of
        # backups that travel, and off any machine that doesn't run the server.
        self.fcm_credentials_path = os.getenv("FCM_CREDENTIALS_PATH", "").strip()
        self.fcm_project_id = os.getenv("FCM_PROJECT_ID", "").strip()

        # v5.2 App Store review accounts: this phone always accepts this code (no SMS is ever sent for it), even with
        # DEMO_OTP=false and MSG91 configured. Use numbers that can't belong to a real person, e.g. +10000000001.
        self.review_phone = os.getenv("REVIEW_PHONE", "").strip()
        self.review_code = os.getenv("REVIEW_CODE", "").strip()
        # A second review account, so the reviewer can test messages and calls between two people.
        self.review_phone_2 = os.getenv("REVIEW_PHONE_2", "").strip()
        self.review_code_2 = os.getenv("REVIEW_CODE_2", "").strip() or self.review_code

        # v5.2 public pages (/legal/privacy, /legal/terms, /legal/support; 8.0 adds /legal/delete-account, the web
        # page Google Play requires). Unset values render as "TODO: [placeholder]" and put a banner on the page
        # naming the keys that are still missing, so an unfinished page cannot be submitted to a store by accident.
        self.legal_company = os.getenv("LEGAL_COMPANY", "").strip()
        self.legal_address = os.getenv("LEGAL_ADDRESS", "").strip()
        self.contact_email = os.getenv("CONTACT_EMAIL", "").strip()
        self.legal_jurisdiction = os.getenv("LEGAL_JURISDICTION", "").strip()  # governing law in the terms, e.g. "India"
        # NO LONGER USED (v8.0). The privacy policy and the terms now print the version they declare in
        # app/routers/legal.py (LEGAL_VERSIONS) — the same string GET /api/legal/version serves and the apps record —
        # so there is only one date and it cannot drift. Kept so an old .env file doesn't look broken.
        self.legal_updated = os.getenv("LEGAL_UPDATED", "28 November 2026").strip()
        # How long the operator keeps PostgreSQL backups (days), stated in the privacy policy.
        self.backup_days = int(os.getenv("BACKUP_DAYS", "14"))

        # v6.0 face + ID verification (VERIFICATION.md). VERIFY_KEY: 32 random bytes, base64url (tools/make_env.py makes
        # it). It seals face templates and the ID images kept for operator review. Without it verification answers 503.
        # NEVER change it once people have enrolled: their templates could no longer be opened.
        self.verify_key = os.getenv("VERIFY_KEY", "").strip()
        # UIDAI's public certificate (.cer / .pem) for the Aadhaar Secure QR signature. Without it an Aadhaar is never
        # auto-verified: it goes to operator review.
        self.aadhaar_cert_path = os.getenv("AADHAAR_CERT_PATH", "").strip()
        self.models_dir = Path(os.getenv("MODELS_DIR", str(ROOT / "models"))).resolve()
        self.verify_dir = self.data_dir / "verify"  # encrypted review images only
        # Day 4 (owner: "don't be too strict on the face in the ID ... but make sure the name and DOB are right").
        # The ID portrait is only a light sanity check against the live face; the name and the birth date are the
        # strict checks (app/verify/decide.py). Values are SFace cosine scores (docs/VERIFICATION.md §4.1).
        # VERIFY_ID_FACE_FLOOR: below this the card's portrait is "clearly a different person" and the check fails.
        #   0.30 (default): on LFW 99.2% of same-person pairs pass, 0.67% of different-person pairs get past it.
        #   0.25 is gentler still (about 3% of different-person pairs get past). Clamped to 0.15 .. 0.60.
        self.verify_id_face_floor = min(0.60, max(0.15, float(os.getenv("VERIFY_ID_FACE_FLOOR", "0.30"))))
        # VERIFY_ID_REQUIRE_PORTRAIT: a card on which no face can be found is a retry ("take the photo again"), not a
        # pass. Without it, covering the photo on a stolen card with a thumb would skip the face check altogether.
        self.verify_id_require_portrait = _bool("VERIFY_ID_REQUIRE_PORTRAIT", True)
        # VERIFY_NOD_MIN: how far the head must move in the nod step (live guidance), in "affine nose units"
        # (app/verify/liveness.py; about 0.0073 per degree, so 0.045 is roughly 6 degrees). Either direction counts.
        # The final check of a guided session needs half of it. Clamped to 0.02 .. 0.15.
        self.verify_nod_min = min(0.15, max(0.02, float(os.getenv("VERIFY_NOD_MIN", "0.045"))))

        # v7.2 the operator review site (app/routers/admin.py): one password, no username. Set ADMIN_PASSWORD in .env
        # to switch the site on; leave it out and /admin answers 404. Only the hash is kept (hash_admin_password
        # above), so the password is not in memory and cannot be read out of the process.
        self.admin_password_hash = hash_admin_password(os.getenv("ADMIN_PASSWORD", "").strip(), self.secret_key)
        # v8.0 (SECURITY-AUDIT.md M2): the operator session cookie carries `Secure` by default — it opens a site
        # holding photographs of government ID, and it used to depend on HEY_ENV, which defaults to "development"
        # when unset, so a deployed-but-unconfigured server sent it in clear. A request that arrived over loopback
        # HTTP is exempt automatically (the owner's own laptop); set this only for another local setup that serves
        # /admin over plain HTTP, such as a tunnel that terminates TLS elsewhere without forwarding the scheme.
        self.admin_insecure_cookie = _bool("ADMIN_INSECURE_COOKIE", False)

    def review_accounts(self) -> dict[str, str]:
        """{normalised phone: code} for the App Store review accounts that are set up (phone and code both given)."""
        import re  # noqa: PLC0415

        out: dict[str, str] = {}
        for phone, code in ((self.review_phone, self.review_code), (self.review_phone_2, self.review_code_2)):
            digits = re.sub(r"\D", "", phone)
            if digits and code:
                out["+" + digits] = code
        return out


settings = Settings()
