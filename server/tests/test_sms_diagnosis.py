import os

"""Plain-language diagnosis of why a Twilio SMS did not arrive.
Each case maps a real Twilio failure to something the owner can act on."""
from app.sms import diagnose


def test_missing_package_is_named_as_the_problem():
    d = diagnose(ImportError("No module named 'twilio'"))
    assert d.cause == "package_missing"
    assert "SETUP.bat" in d.fix


def test_trial_account_unverified_number_is_named():
    d = diagnose(Exception("HTTP 400 error: Unable to create record: The number +919876543210 is unverified. "
                           "Trial accounts cannot send messages to unverified numbers"))
    assert d.cause == "trial_account"
    assert "Upgrade" in d.fix


def test_geo_permission_block_is_named():
    d = diagnose(Exception("HTTP 403 error: Permission to send an SMS has not been enabled for the region "
                           "indicated by the 'To' number: +919876543210."))
    assert d.cause == "geo_blocked"
    assert "Geo permissions" in d.fix


def test_wrong_credentials_are_named():
    d = diagnose(Exception("HTTP 401 error: Authenticate"))
    assert d.cause == "bad_credentials"
    assert "Auth Token" in d.fix


def test_wrong_verify_service_sid_is_named():
    d = diagnose(Exception("HTTP 404 error: The requested resource /Services/VAxxxx/Verifications was not found"))
    assert d.cause == "bad_service_sid"
    assert "TWILIO_VERIFY_SID" in d.fix


def test_no_balance_is_named():
    d = diagnose(Exception("HTTP 400 error: Account not active / insufficient funds"))
    assert d.cause == "account_inactive"


def test_unknown_error_keeps_the_original_text():
    d = diagnose(Exception("something nobody has seen before"))
    assert d.cause == "unknown"
    assert "something nobody has seen before" in d.detail


def test_last_failure_is_remembered_so_health_can_show_it(monkeypatch):
    """A silent fall back to demo codes hid the real reason for days. The server must keep the last one."""
    import app.sms as sms

    sms.clear_last_failure()
    assert sms.last_failure() is None

    sms.remember_failure(Exception("HTTP 401 error: Authenticate"))
    f = sms.last_failure()
    assert f is not None and f["cause"] == "bad_credentials" and "Auth Token" in f["fix"]


def test_health_shows_the_last_sms_failure(client):
    """So the owner can see the reason without reading the server window."""
    import app.sms as sms

    sms.clear_last_failure()
    assert "sms_error" not in client.get("/api/health").json()

    sms.remember_failure(Exception("HTTP 403 error: Permission to send an SMS has not been enabled for the region"))
    h = client.get("/api/health").json()
    assert h["sms_error"]["cause"] == "geo_blocked"
    assert "Geo permissions" in h["sms_error"]["fix"]
    assert "detail" not in h["sms_error"]  # the raw Twilio text stays in the log, not on a public page
    sms.clear_last_failure()


def test_privacy_and_terms_say_the_same_minimum_age_as_the_server_enforces(client):
    """The server lets 13-year-olds sign up, so the public pages must not say 18."""
    privacy = client.get("/legal/privacy").text
    terms = client.get("/legal/terms").text
    assert "at least 13" in terms
    assert "under 18" not in privacy
    assert "at least 18" not in terms
    assert "under 13" in privacy


def test_a_password_with_dollar_signs_survives_the_env_file_and_the_url(tmp_path, monkeypatch):
    """The owner's PostgreSQL password ends in $$. A naive .env loader or URL parse eats those."""
    from sqlalchemy.engine import make_url

    from app import config

    env = tmp_path / ".env"
    env.write_text("DATABASE_URL=postgresql+asyncpg://postgres:Hunter2Example%24%24@localhost:5432/hey\n",
                   encoding="utf-8")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    config._load_dotenv()

    url = make_url(os.environ["DATABASE_URL"])
    assert url.password == "Hunter2Example$$"
    assert url.host == "localhost" and url.port == 5432 and url.database == "hey"


def test_missing_compliance_profile_is_named_with_both_ways_out():
    """Twilio error 21608 on a FULL account: the owner hit this and the tool said 'unknown'."""
    d = diagnose(Exception(
        "Unable to create record: To send messages or make calls to unverified numbers, you must have an "
        "approved Primary Compliance Profile. Alternatively, you can add recipient numbers as verified caller "
        "IDs to continue testing. https://www.twilio.com/docs/errors/21608"))
    assert d.cause == "no_compliance_profile"
    assert "Verified Caller ID" in d.fix       # the quick way, for testing today
    assert "compliance profile" in d.fix.lower()  # the real way, before launch
