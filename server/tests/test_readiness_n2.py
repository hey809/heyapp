"""Night 2 — the readiness check (app/readiness.py) flags every launch blocker a deployed server can have.

`python -m app.tools.ready` is what docs/DEPLOY.md and deploy/README.md tell the owner to run before a real user or a
store reviewer touches the server. Each test below starts from a configuration that passes, breaks one thing that would
hurt on launch day, and checks that the report names it, says how to fix it, and (for blockers) exits 1.
"""

import io
import os
import stat
import sys

import pytest

from app import readiness
from app.config import hash_admin_password, settings

GOOD_SECRET = "a-real-secret-key-that-nobody-else-has-0123456789"


@pytest.fixture
def env(monkeypatch, tmp_path):
    """A server that is ready to launch (the same baseline as test_production_safety_80.py's fixture, plus the
    settings the new checks look at)."""
    monkeypatch.setattr(settings, "demo_otp", False)
    monkeypatch.setattr(settings, "hey_env", "production")
    monkeypatch.setattr(settings, "secret_key", GOOD_SECRET)
    monkeypatch.setattr(settings, "legal_company", "Example Labs Private Limited")
    monkeypatch.setattr(settings, "legal_address", "12 Example Road, Pune 411001")
    monkeypatch.setattr(settings, "contact_email", "privacy@example.com")
    monkeypatch.setattr(settings, "legal_jurisdiction", "India")
    monkeypatch.setattr(settings, "twilio_account_sid", "AC" + "1" * 32)
    monkeypatch.setattr(settings, "twilio_auth_token", "2" * 32)
    monkeypatch.setattr(settings, "twilio_verify_sid", "VA" + "3" * 32)
    monkeypatch.setattr(settings, "verify_key", "9f" * 32)
    monkeypatch.setattr(settings, "admin_password_hash", hash_admin_password("a-real-operator-password", GOOD_SECRET))
    monkeypatch.setattr(settings, "admin_insecure_cookie", False)
    monkeypatch.setattr(settings, "database_url", "postgresql+asyncpg://hey:Zq81kd02mxPq77aa@db:5432/hey")
    monkeypatch.setattr(settings, "cors_origins", ["https://hey.example.com"])
    monkeypatch.setattr(settings, "backup_days", 14)
    monkeypatch.setattr(settings, "ice_servers", "")
    monkeypatch.setattr(settings, "aadhaar_cert_path", "")
    monkeypatch.setattr(settings, "review_phone", "+10000000001")
    monkeypatch.setattr(settings, "review_code", "583920")
    monkeypatch.setattr(settings, "review_phone_2", "+10000000002")
    monkeypatch.setattr(settings, "review_code_2", "583920")
    data = tmp_path / "data"
    (data / "attachments").mkdir(parents=True)
    monkeypatch.setattr(settings, "data_dir", data)
    monkeypatch.setattr(settings, "attachments_dir", data / "attachments")
    monkeypatch.setenv("HEY_ENV", "production")
    monkeypatch.setenv("PUBLIC_URL", "https://hey.example.com")
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    return monkeypatch


def _run():
    out = io.StringIO()
    code = readiness.report([], out)
    return code, out.getvalue()


def _check(name_part):
    found = [c for c in readiness.checks() if name_part.lower() in c.name.lower()]
    assert found, f"no check named like {name_part!r}: {[c.name for c in readiness.checks()]}"
    return found[0]


def test_the_baseline_is_ready(env):
    code, out = _run()
    assert code == 0, out
    assert "NOT READY" not in out


# ---- SQLite is a blocker once HEY_ENV=production ------------------------------------------------------------------

def test_sqlite_in_production_is_a_blocker(env):
    env.setattr(settings, "database_url", "sqlite+aiosqlite:///./hey.db")
    code, out = _run()
    assert code == 1, out
    assert "SQLite" in out and "DATABASE_URL" in out


def test_sqlite_on_a_development_machine_is_only_a_warning(env):
    env.setattr(settings, "database_url", "sqlite+aiosqlite:///./hey.db")
    env.setattr(settings, "hey_env", "development")
    assert _check("Database").level == readiness.SHOULD


# ---- the public address ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "http://hey.example.com",                  # plain http: iOS refuses it, and tokens would travel in clear
    "https://localhost:8000",                  # not reachable from a phone
    "https://127.0.0.1",
    "https://192.168.1.20",                    # a LAN address
    "https://203.0.113.7",                     # a bare IP: no certificate from Let's Encrypt for it
    "https://random-words-here.trycloudflare.com",  # a quick tunnel: a new address every start
    "hey.example.com",                         # no scheme at all
])
def test_a_public_url_the_apps_cannot_use_is_a_blocker(env, url):
    env.setenv("PUBLIC_URL", url)
    code, out = _run()
    assert code == 1, out
    assert "PUBLIC_URL" in out


def test_an_unset_public_url_is_a_warning_naming_the_setting(env):
    env.delenv("PUBLIC_URL", raising=False)
    code, out = _run()
    assert code == 0, out
    c = _check("Public address")
    assert not c.ok and c.level == readiness.SHOULD
    assert "PUBLIC_URL" in c.fix


def test_a_good_public_url_passes_and_is_not_followed_by_a_path_complaint(env):
    env.setenv("PUBLIC_URL", "https://hey.example.com/")
    assert _check("Public address").ok


def test_cors_star_suggests_the_public_address_as_the_fix(env):
    env.setattr(settings, "cors_origins", ["*"])
    c = _check("HTTPS and CORS")
    assert not c.ok
    assert "https://hey.example.com" in c.fix


# ---- weak secrets ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("key", [
    "change-me-change-me-change-me-change-me",    # a placeholder, however long
    "<long random, never change it>-----------",  # copied from the docs
    "a" * 48,                                     # long but no randomness
    "abababababababababababababababababababab",
    "test-secret-key-for-unit-tests-only-0123456789",  # the test suite's key: public in this repository
])
def test_a_weak_or_public_secret_key_is_a_blocker(env, key):
    env.setattr(settings, "secret_key", key)
    code, out = _run()
    assert code == 1, out
    assert "SECRET_KEY" in out
    assert key not in out, "the report must never print the key itself"


def test_the_test_suites_verify_key_is_a_blocker(env):
    env.setattr(settings, "verify_key", "dGVzdC1vbmx5LXZlcmlmeS1rZXktMzItYnl0ZXMhISE=")
    code, out = _run()
    assert code == 1, out
    assert "VERIFY_KEY" in out


@pytest.mark.parametrize("pw", ["letmein", "password1", "short-pw"])
def test_a_short_admin_password_is_a_blocker(env, pw):
    env.setenv("ADMIN_PASSWORD", pw)
    env.setattr(settings, "admin_password_hash", hash_admin_password(pw, GOOD_SECRET))
    code, out = _run()
    assert code == 1, out
    assert "ADMIN_PASSWORD" in out
    assert pw not in out.replace("ADMIN_PASSWORD", "")


def test_a_long_admin_password_passes(env):
    pw = "correct horse battery staple 9"
    env.setenv("ADMIN_PASSWORD", pw)
    env.setattr(settings, "admin_password_hash", hash_admin_password(pw, GOOD_SECRET))
    assert _check("Operator review site").ok


def test_an_insecure_admin_cookie_in_production_is_called_out(env):
    env.setattr(settings, "admin_insecure_cookie", True)
    c = _check("cookie")
    assert not c.ok
    assert "ADMIN_INSECURE_COOKIE" in c.fix


def test_a_well_known_database_password_is_called_out(env):
    env.setattr(settings, "database_url", "postgresql+asyncpg://postgres:postgres@localhost:5432/hey")
    c = _check("Database password")
    assert not c.ok
    assert "postgres:postgres" not in c.detail + c.fix


# ---- the privacy policy's promises ----------------------------------------------------------------------------

def test_backups_kept_longer_than_the_deletion_promise_are_a_blocker(env):
    env.setattr(settings, "backup_days", 45)
    code, out = _run()
    assert code == 1, out
    assert "BACKUP_DAYS" in out


# ---- things a container gets wrong -----------------------------------------------------------------------------

def test_missing_face_models_are_a_blocker(env, tmp_path):
    env.setattr(settings, "models_dir", tmp_path / "no-models-here")
    code, out = _run()
    assert code == 1, out
    assert "MODELS_DIR" in out


@pytest.mark.skipif(sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="root can write anywhere; POSIX permissions only")
def test_an_unwritable_data_dir_is_a_blocker(env):
    att = settings.attachments_dir
    att.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        code, out = _run()
    finally:
        att.chmod(stat.S_IRWXU)
    assert code == 1, out
    assert "DATA_DIR" in out


def test_an_unwritable_data_dir_is_a_blocker_whoever_runs_the_tests(env, monkeypatch):
    """The same check, without depending on file permissions (CI and this machine run as root)."""
    def refuse(*_a, **_k):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(readiness, "_probe_write", refuse)
    code, out = _run()
    assert code == 1, out
    assert "DATA_DIR" in out


def test_a_push_key_path_with_no_file_says_so(env, tmp_path):
    env.setattr(settings, "apns_key_path", str(tmp_path / "AuthKey_MISSING.p8"))
    env.setattr(settings, "apns_key_id", "ABCDE12345")
    env.setattr(settings, "apns_team_id", "TEAM123456")
    env.setattr(settings, "fcm_credentials_path", str(tmp_path / "missing-service-account.json"))
    env.setattr(settings, "fcm_project_id", "hey-test")
    code, out = _run()
    assert code == 0, "push is still a warning, not a refusal"
    assert "no file" in _check("iPhone").detail
    assert "no file" in _check("Android").detail


def test_an_aadhaar_certificate_path_with_no_file_says_so(env, tmp_path):
    env.setattr(settings, "aadhaar_cert_path", str(tmp_path / "uidai.cer"))
    c = _check("Aadhaar")
    assert not c.ok and "no file" in c.detail


# ---- calls ---------------------------------------------------------------------------------------------------

def test_ice_servers_that_are_not_json_are_a_blocker(env):
    env.setattr(settings, "ice_servers", "turn:turn.example.com:3478")
    code, out = _run()
    assert code == 1, out
    assert "ICE_SERVERS" in out


def test_no_turn_server_is_a_warning(env):
    c = _check("TURN")
    assert not c.ok and c.level == readiness.SHOULD


def test_a_turn_server_passes_and_its_password_is_not_printed(env):
    env.setattr(settings, "ice_servers",
                '[{"urls":["turn:turn.example.com:3478"],"username":"u","credential":"turn-pass-zz9"}]')
    assert _check("TURN").ok
    _, out = _run()
    assert "turn-pass-zz9" not in out


# ---- reviewer accounts ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("code", ["1234", "000000", "123456", "111111"])
def test_a_guessable_reviewer_code_is_called_out(env, code):
    env.setattr(settings, "review_code", code)
    env.setattr(settings, "review_code_2", code)
    c = _check("Store reviewer accounts")
    assert not c.ok
    assert code not in c.detail + c.fix


# ---- the whole report -------------------------------------------------------------------------------------------

def test_every_failing_check_still_says_how_to_fix_it(env, tmp_path):
    env.setattr(settings, "database_url", "sqlite+aiosqlite:///./hey.db")
    env.setenv("PUBLIC_URL", "http://localhost:8000")
    env.setattr(settings, "secret_key", "x" * 40)
    env.setattr(settings, "backup_days", 60)
    env.setattr(settings, "models_dir", tmp_path / "nothing")
    env.setattr(settings, "ice_servers", "not json")
    env.setattr(settings, "admin_insecure_cookie", True)
    for c in readiness.checks():
        assert c.name and c.detail
        if not c.ok:
            assert c.fix, f"{c.name} fails without saying what to do"


# ---- SECURITY-AUDIT.md B2: the templates must be production-safe -------------------------------------------------

def _template_values(path):
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


@pytest.mark.parametrize("rel", ["server/.env.example", "deploy/.env.example"])
def test_env_templates_copied_as_they_are_never_hand_out_codes(rel):
    """`cp .env.example .env` and deploy must not switch on the sign-in bypass (DEMO_OTP=true + development)."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    v = _template_values(root / rel)
    assert v.get("HEY_ENV") == "production", rel
    assert v.get("DEMO_OTP", "false").lower() in {"false", "0", "no", "off", ""}, rel


def test_local_setup_still_writes_an_explicit_development_env():
    """SETUP.bat -> tools/make_env.py is the laptop path: it writes demo codes ON for development, on purpose and
    explicitly, rather than inheriting them from the template."""
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "tools" / "make_env.py").read_text(encoding="utf-8")
    assert '"DEMO_OTP=true"' in src and '"HEY_ENV=development"' in src


def test_demo_codes_with_hey_env_production_fail_readiness_and_refuse_to_start(env):
    env.setattr(settings, "demo_otp", True)
    code, out = _run()
    assert code == 1 and "DEMO_OTP" in out
    assert readiness.startup_refusal() is not None
