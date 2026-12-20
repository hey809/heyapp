"""8.0 — the server protects itself from being run with demo sign-in codes.

`DEMO_OTP=true` with `HEY_ENV=development` makes POST /api/auth/start hand the caller the sign-in code for ANY
phone number. That is a complete authentication bypass: anyone can sign in as anyone. The shipped .env has both
switched on, so until now the only thing between a store reviewer (or a real user) and that bypass was the owner
remembering to edit two lines.

What this pins down:
  - the server REFUSES to start when demo codes are on and HEY_ENV says anything but development;
  - when it does start with demo codes on it shouts, on stderr, on every start, and says what is wrong;
  - an unset HEY_ENV is treated as development — so it starts, but it is called out by name;
  - /api/health still says nothing (SEC-001), and the operator sees a red banner where they actually look (/admin);
  - `python -m app.tools.ready` answers the one question that matters before a store review: is this server safe to
    point a stranger at?
"""

import hashlib
import io
import os

import pytest
from test_verify_72_admin import HASH, _get, _login, site  # noqa: F401  (site is a fixture)

from app import readiness
from app.config import hash_admin_password, settings


@pytest.fixture
def env(monkeypatch):
    """A clean, fully production-ready configuration; each test spoils the one thing it is about."""
    monkeypatch.setattr(settings, "demo_otp", False)
    monkeypatch.setattr(settings, "hey_env", "production")
    # conftest sets ADMIN_INSECURE_COOKIE=true for the test client; production readiness must see the real default
    monkeypatch.setattr(settings, "admin_insecure_cookie", False)
    monkeypatch.setattr(settings, "secret_key", "a-real-secret-key-that-nobody-else-has-0123456789")
    monkeypatch.setattr(settings, "legal_company", "Peacehaven Labs Private Limited")
    monkeypatch.setattr(settings, "legal_address", "12 Example Road, Pune 411001")
    monkeypatch.setattr(settings, "contact_email", "privacy@example.com")
    monkeypatch.setattr(settings, "legal_jurisdiction", "India")
    monkeypatch.setattr(settings, "twilio_account_sid", "AC" + "1" * 32)
    monkeypatch.setattr(settings, "twilio_auth_token", "2" * 32)
    monkeypatch.setattr(settings, "twilio_verify_sid", "VA" + "3" * 32)
    monkeypatch.setattr(settings, "verify_key", "9f" * 32)
    monkeypatch.setattr(settings, "admin_password_hash",
                        hash_admin_password("a-real-operator-password", "a-real-secret-key-that-nobody-else-has-0123456789"))
    monkeypatch.setattr(settings, "database_url", "postgresql+asyncpg://postgres:x@localhost:5432/hey")
    monkeypatch.setattr(settings, "cors_origins", ["https://hey.example.com"])
    monkeypatch.setenv("HEY_ENV", "production")
    return monkeypatch


def _run_ready(argv=()):
    out = io.StringIO()
    code = readiness.report(list(argv), out)
    return code, out.getvalue()


# ---- 3. refusing to start ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("hey_env", ["production", "staging", "prod", "live", "PRODUCTION"])
def test_the_server_refuses_to_start_with_demo_codes_outside_development(env, hey_env):
    env.setattr(settings, "demo_otp", True)
    env.setattr(settings, "hey_env", hey_env.lower())
    env.setenv("HEY_ENV", hey_env)
    why = readiness.startup_refusal()
    assert why, f"HEY_ENV={hey_env} with DEMO_OTP=true must not be allowed to start"
    assert "DEMO_OTP" in why and "HEY_ENV" in why
    with pytest.raises(SystemExit) as raised:
        readiness.enforce_startup_safety()
    assert "DEMO_OTP" in str(raised.value)


def test_development_with_demo_codes_still_starts(env):
    env.setattr(settings, "demo_otp", True)
    env.setattr(settings, "hey_env", "development")
    env.setenv("HEY_ENV", "development")
    assert readiness.startup_refusal() is None
    readiness.enforce_startup_safety()  # does not raise


def test_an_unset_hey_env_is_development_and_is_called_out_by_name(env):
    """HEY_ENV unset defaults to development, so demo codes ARE handed out — the most likely accident of all:
    deploy, forget the variable, and the bypass is live. It starts (a laptop has no HEY_ENV either), but the
    banner and the readiness check both name it."""
    env.setattr(settings, "demo_otp", True)
    env.setattr(settings, "hey_env", "development")
    env.delenv("HEY_ENV", raising=False)
    assert readiness.hey_env_is_set() is False
    assert readiness.startup_refusal() is None
    banner = readiness.demo_banner()
    assert "HEY_ENV" in banner and "not set" in banner
    code, out = _run_ready()
    assert code == 1 and "HEY_ENV" in out


def test_no_demo_codes_means_nothing_to_refuse_or_shout_about(env):
    assert readiness.startup_refusal() is None
    assert readiness.demo_banner() == ""
    stream = io.StringIO()
    readiness.print_startup_banner(stream)
    assert stream.getvalue() == ""


# ---- 1. the banner -----------------------------------------------------------------------------------------------

def test_the_banner_is_loud_and_says_exactly_what_is_wrong(env):
    env.setattr(settings, "demo_otp", True)
    env.setattr(settings, "hey_env", "development")
    env.setenv("HEY_ENV", "development")
    banner = readiness.demo_banner()
    lines = [ln for ln in banner.splitlines() if ln.strip()]
    assert len(lines) >= 6, "a one-line warning is a warning nobody reads"
    assert any(set(ln.strip()) <= {"!", "*", "=", "#", "─", "━"} or ln.strip().startswith(("!!!", "***", "===", "###"))
               for ln in lines) or banner.count("!") > 10, "the banner must be boxed / visually loud"
    low = banner.lower()
    for needle in ("demo_otp", "sign in as anyone", "real users", "store"):
        assert needle in low, needle
    assert "DEMO_OTP=false" in banner  # it says what to do, not just what is wrong


def test_the_banner_goes_to_stderr_on_every_start(env, capsys):
    env.setattr(settings, "demo_otp", True)
    env.setattr(settings, "hey_env", "development")
    readiness.print_startup_banner()
    readiness.print_startup_banner()
    captured = capsys.readouterr()
    assert captured.out == "", "the banner must not be lost in ordinary stdout logging"
    assert captured.err.lower().count("sign in as anyone") == 2, "it must shout on every start, not once"


def test_the_running_server_prints_the_banner_at_startup(client):
    """Wired into the lifespan, not only available as a function."""
    import inspect

    from app import main

    source = inspect.getsource(main)
    assert "print_startup_banner" in source and "enforce_startup_safety" in source
    assert client.get("/api/health").status_code == 200


# ---- 2. /api/health stays quiet, /admin shows it -----------------------------------------------------------------

def test_health_never_says_whether_demo_codes_are_on(client, monkeypatch):
    """SEC-001: the public endpoint must not advertise the bypass. The precise property is that the body does not
    change at all when DEMO_OTP flips — `sms` reports whether Twilio is configured, which is a different thing."""
    monkeypatch.setattr(settings, "demo_otp", False)
    off = client.get("/api/health").json()
    monkeypatch.setattr(settings, "demo_otp", True)
    on = client.get("/api/health").json()
    # `sweeper` reports the background sweeper's last pass, which can tick over between the two calls (flaky)
    off.pop("sweeper", None)
    on.pop("sweeper", None)
    assert on == off, "the health endpoint changed when demo codes were switched on"
    assert "demo_otp" not in on and "demo_code" not in on


def test_the_admin_queue_shows_a_red_demo_banner(client, site, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "demo_otp", True)
    monkeypatch.setattr(settings, "hey_env", "development")
    assert _login(client).status_code == 303
    page = _get(client, "/admin")
    assert page.status_code == 200
    assert "banner bad" in page.text
    assert "DEMO_OTP" in page.text
    assert "sign in as anyone" in page.text.lower()


def test_the_admin_queue_has_no_demo_banner_when_it_is_off(client, site, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "demo_otp", False)
    assert _login(client).status_code == 303
    page = _get(client, "/admin")
    assert page.status_code == 200 and "DEMO_OTP" not in page.text


# ---- 4. the readiness command ------------------------------------------------------------------------------------

MUST_ITEMS = ["demo sign-in codes", "hey_env", "secret_key", "legal pages", "real sms",
              "verify_key", "operator review site", "database", "https and cors", "reviewer accounts"]


def test_a_ready_server_passes_everything_that_must_pass(env):
    code, out = _run_ready()
    assert code == 0, out
    assert "NOT READY" not in out
    assert "READY" in out
    low = out.lower()
    for item in MUST_ITEMS:
        assert item in low, item


def test_every_check_has_a_name_a_verdict_and_a_fix(env):
    env.setattr(settings, "demo_otp", True)
    env.setattr(settings, "hey_env", "development")
    code, out = _run_ready()
    assert code == 1
    for check in readiness.checks():
        assert check.name and check.detail
        if not check.ok:
            assert check.fix, f"{check.name} fails without telling the owner what to do"


@pytest.mark.parametrize("attr,value,needle", [
    ("demo_otp", True, "DEMO_OTP"),
    ("secret_key", readiness.SHIPPED_SECRET_KEY, "SECRET_KEY"),
    ("verify_key", readiness.SHIPPED_VERIFY_KEY, "VERIFY_KEY"),
    ("legal_company", "", "LEGAL_COMPANY"),
    ("contact_email", "", "CONTACT_EMAIL"),
    ("twilio_auth_token", "", "SMS"),
    ("database_url", "sqlite+aiosqlite:///./hey.db", "SQLite"),
    ("cors_origins", ["*"], "CORS_ORIGINS"),
])
def test_each_thing_that_is_wrong_is_reported(env, attr, value, needle):
    env.setattr(settings, attr, value)
    code, out = _run_ready()
    assert needle in out, out
    if attr not in ("database_url", "cors_origins"):
        assert code == 1, out


def test_the_three_shipped_defaults_are_recognised(env, monkeypatch):
    """The .env earlier copies of Hey were given carries a known SECRET_KEY, VERIFY_KEY and ADMIN_PASSWORD. Anyone
    who has seen that file can forge a sign-in token, decrypt every face template, and open the review site.

    The admin password is matched by SHA-256 digest, so neither this test nor readiness.py has to contain it —
    the repository is public. The digest constant is swapped for one of a stand-in password here, which checks
    the mechanism rather than hard-coding the real default in a second place.
    """
    stand_in = "a-stand-in-for-the-shipped-admin-password"
    monkeypatch.setenv("ADMIN_PASSWORD", stand_in)
    monkeypatch.setattr(readiness, "SHIPPED_ADMIN_PASSWORD_SHA256",
                        hashlib.sha256(stand_in.encode()).hexdigest())
    env.setattr(settings, "secret_key", readiness.SHIPPED_SECRET_KEY)
    env.setattr(settings, "verify_key", readiness.SHIPPED_VERIFY_KEY)
    env.setattr(settings, "admin_password_hash", hash_admin_password(stand_in, readiness.SHIPPED_SECRET_KEY))
    code, out = _run_ready()
    assert code == 1
    assert out.lower().count("shipped") >= 3, out
    for needle in ("SECRET_KEY", "VERIFY_KEY", "ADMIN_PASSWORD"):
        assert needle in out, needle


def test_the_real_shipped_admin_password_is_not_in_the_source(env):
    """Guard against the digest being 'helpfully' replaced by the password again. The point of storing a digest
    is that a public repository never carries the password of a server that has not rotated it yet."""
    import pathlib
    src = pathlib.Path(readiness.__file__).read_text(encoding="utf-8")
    assert "SHIPPED_ADMIN_PASSWORD_SHA256" in src
    # a 64-character hex digest, not a password
    import re
    m = re.search(r'SHIPPED_ADMIN_PASSWORD_SHA256\s*=\s*"([^"]+)"', src)
    assert m and re.fullmatch(r"[0-9a-f]{64}", m.group(1)), "the digest must be 64 hex characters"


def test_an_unset_admin_password_is_fine_because_the_site_is_off(env):
    env.setattr(settings, "admin_password_hash", "")
    code, out = _run_ready()
    assert code == 0, out
    assert "switched off" in out


def test_the_readiness_output_never_prints_a_secret(env):
    secrets_in_play = ["a-real-secret-key-that-nobody-else-has-0123456789", "9f" * 32,
                       "AC" + "1" * 32, "2" * 32, "VA" + "3" * 32, "a-real-operator-password"]
    env.setattr(settings, "demo_otp", True)  # make it fail, so every fix line is printed too
    _, out = _run_ready()
    for secret in secrets_in_play:
        assert secret not in out, f"a secret was printed: {secret[:8]}…"


def test_push_is_reported_per_platform(env, monkeypatch):
    from app.fcm import fcm

    monkeypatch.setattr(settings, "apns_key_path", "")
    monkeypatch.setattr(settings, "fcm_credentials_path", "")
    code, out = _run_ready()
    assert "iPhone" in out and "Android" in out
    assert code == 0, "missing push is a warning, not a refusal — the owner may be shipping one platform first"
    assert "APNS_KEY_PATH" in out and "FCM_CREDENTIALS_PATH" in out
    assert fcm.configured() is False


def test_ready_can_be_run_as_a_command():
    import subprocess
    import sys

    r = subprocess.run([sys.executable, "-m", "app.tools.ready"], cwd=os.path.dirname(os.path.dirname(__file__)),
                       capture_output=True, text=True, timeout=120,
                       env={**os.environ, "DATABASE_URL": "sqlite+aiosqlite:///:memory:"})
    assert r.returncode in (0, 1), r.stderr
    assert "READY" in r.stdout or "NOT READY" in r.stdout


def test_the_owner_can_double_click_it():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    bat = os.path.join(root, "READY-CHECK.bat")
    assert os.path.isfile(bat), "READY-CHECK.bat is how the owner actually runs this"
    raw = open(bat, "rb").read()
    assert b"\r\n" in raw, "a .bat file needs CRLF line endings on Windows"
    assert b"\n" not in raw.replace(b"\r\n", b""), "every line must be CRLF, not a mix"
    text = raw.decode("utf-8")
    assert "app.tools.ready" in text
    assert "pause" in text.lower(), "without pause the window closes before the owner can read it"


# ---- the owner's double-click entry points ----------------------------------------------------------------------

def test_every_bat_file_has_windows_line_endings():
    """These are how the owner actually runs Hey: double-click, not a terminal. cmd.exe tolerates LF for simple
    one-line commands but breaks on a multi-line `if not exist (...)` block, which every one of these uses — and a
    start script that does not run makes everything else in a release unreachable. SETUP.bat and START-SERVER.bat
    were LF-only, so this test exists to stop it coming back (an editor or a copy through git can undo it)."""
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[1]
    bats = sorted(root.glob("*.bat"))
    names = {b.name for b in bats}
    assert {"SETUP.bat", "START-SERVER.bat", "CHECK-SMS.bat", "RESET-DATABASE.bat", "READY-CHECK.bat"} <= names, names
    for bat in bats:
        raw = bat.read_bytes()
        crlf = raw.count(b"\r\n")
        bare_lf = raw.count(b"\n") - crlf
        assert crlf > 0, f"{bat.name} has no CRLF line endings at all"
        assert bare_lf == 0, f"{bat.name} has {bare_lf} bare LF line ending(s): cmd.exe can break on multi-line blocks"
        assert raw.count(b"\r") == crlf, f"{bat.name} has a stray CR that is not part of a CRLF"
        text = raw.decode("utf-8")
        assert text.startswith("@echo off"), f"{bat.name} should start with @echo off"
        assert text.endswith("\r\n"), f"{bat.name} should end with a newline"
