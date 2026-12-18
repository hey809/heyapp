"""v7.0 tests: Twilio Verify mock, country detection, phone validation, ID expiry fixes, date disambiguation."""

from datetime import date

import pytest
from test_two_phones import sign_in

from app import sms as sms_mod
from app.config import settings
from app.countries import COUNTRIES, valid_phone, country_for_iso
from app.verify import national_id


# ---- Twilio Verify mock ------------------------------------------------------------------

class TestTwilioVerify:
    """Mock Twilio client, verify the right methods are called."""

    def test_twilio_send_and_check(self, client, monkeypatch):
        sent = []
        checked = []

        async def fake_send(phone):
            sent.append(phone)
            return True, "pending"

        async def fake_check(phone, code):
            checked.append((phone, code))
            return code == "123456", "approved" if code == "123456" else "pending"

        monkeypatch.setattr(settings, "twilio_account_sid", "ACtest")
        monkeypatch.setattr(settings, "twilio_auth_token", "token")
        monkeypatch.setattr(settings, "twilio_verify_sid", "VAtest")
        monkeypatch.setattr(sms_mod, "send_verification", fake_send)
        monkeypatch.setattr(sms_mod, "check_verification", fake_check)
        monkeypatch.setattr(settings, "demo_otp", False)

        # Send
        r = client.post("/api/auth/start", json={"phone": "+919000070001"})
        assert r.status_code == 200
        assert sent == ["+919000070001"]
        data = r.json()
        assert data.get("demo_code") is None  # no code returned when Twilio is configured

        # Check wrong code
        r = client.post("/api/auth/verify", json={"phone": "+919000070001", "code": "000000"})
        assert r.status_code == 400
        assert checked == [("+919000070001", "000000")]

        # Check correct code
        r = client.post("/api/auth/verify", json={"phone": "+919000070001", "code": "123456"})
        assert r.status_code == 200
        assert checked[-1] == ("+919000070001", "123456")

    def test_demo_fallback_when_twilio_fails(self, client, monkeypatch):
        """When Twilio is configured but fails, and demo_otp is true, fall back to local code."""
        async def fail_send(phone):
            return False, "Network error"

        monkeypatch.setattr(settings, "twilio_account_sid", "ACtest")
        monkeypatch.setattr(settings, "twilio_auth_token", "token")
        monkeypatch.setattr(settings, "twilio_verify_sid", "VAtest")
        monkeypatch.setattr(sms_mod, "send_verification", fail_send)
        monkeypatch.setattr(settings, "demo_otp", True)
        monkeypatch.setattr(settings, "hey_env", "development")

        r = client.post("/api/auth/start", json={"phone": "+919000070002"})
        assert r.status_code == 200
        code = r.json()["demo_code"]
        assert code and len(code) == 6

        # Verify with the local code
        r = client.post("/api/auth/verify", json={"phone": "+919000070002", "code": code})
        assert r.status_code == 200

    def test_review_account_bypasses_twilio(self, client, monkeypatch):
        sent = []

        async def fake_send(phone):
            sent.append(phone)
            return True, "pending"

        monkeypatch.setattr(settings, "twilio_account_sid", "ACtest")
        monkeypatch.setattr(settings, "twilio_auth_token", "token")
        monkeypatch.setattr(settings, "twilio_verify_sid", "VAtest")
        monkeypatch.setattr(sms_mod, "send_verification", fake_send)
        monkeypatch.setattr(settings, "demo_otp", False)
        monkeypatch.setattr(settings, "review_phone", "+10000070001")
        monkeypatch.setattr(settings, "review_code", "112233")

        r = client.post("/api/auth/start", json={"phone": "+10000070001"})
        assert r.status_code == 200
        assert sent == []  # no Twilio call

        r = client.post("/api/auth/verify", json={"phone": "+10000070001", "code": "112233"})
        assert r.status_code == 200
        assert sent == []  # still no Twilio call

    def test_health_sms_field(self, client, monkeypatch):
        """Health reports 'twilio' or 'demo' for the sms field."""
        h = client.get("/api/health").json()
        assert h["sms"] == "demo"  # no Twilio configured in test env
        assert "demo_otp" not in h  # SEC-001: removed from health

        monkeypatch.setattr(settings, "twilio_account_sid", "ACtest")
        monkeypatch.setattr(settings, "twilio_auth_token", "token")
        monkeypatch.setattr(settings, "twilio_verify_sid", "VAtest")
        h = client.get("/api/health").json()
        assert h["sms"] == "twilio"

    def test_demo_code_not_sent_in_production(self, client, monkeypatch):
        """In production mode (HEY_ENV=production), demo_code is not shown even when DEMO_OTP=true."""
        monkeypatch.setattr(settings, "demo_otp", True)
        monkeypatch.setattr(settings, "hey_env", "production")

        r = client.post("/api/auth/start", json={"phone": "+919000070003"})
        assert r.status_code == 200
        assert r.json().get("demo_code") is None


# ---- Country detection + countries list --------------------------------------------------

class TestGeo:
    def test_countries_list(self, client):
        r = client.get("/api/countries")
        assert r.status_code == 200
        data = r.json()
        assert len(data) > 190  # ~200 countries
        # Sorted alphabetically
        names = [c["name"] for c in data]
        assert names == sorted(names)
        # Spot check
        india = next(c for c in data if c["code"] == "IN")
        assert india["name"] == "India" and india["dial_code"] == "+91"

    def test_geo_without_header(self, client):
        r = client.get("/api/geo")
        assert r.status_code == 200
        assert r.json() == {"country": None, "dial_code": None}

    def test_geo_with_cf_header(self, client):
        r = client.get("/api/geo", headers={"CF-IPCountry": "IN"})
        assert r.status_code == 200
        assert r.json() == {"country": "IN", "dial_code": "+91"}

    def test_geo_unknown_country(self, client):
        r = client.get("/api/geo", headers={"CF-IPCountry": "XX"})
        assert r.status_code == 200
        assert r.json() == {"country": None, "dial_code": None}


# ---- Phone number validation -------------------------------------------------------------

class TestPhoneValidation:
    def test_valid_phones(self):
        assert valid_phone("+919876543210") == "+919876543210"
        assert valid_phone("+1 (234) 567-8901") == "+12345678901"
        assert valid_phone("+44 20 7946 0958") == "+442079460958"

    def test_invalid_phones(self):
        assert valid_phone("not a number") is None
        assert valid_phone("919876543210") is None  # missing +
        assert valid_phone("+123") is None  # too short
        assert valid_phone("+1234567890123456") is None  # too long (16 digits)

    def test_unknown_country_code(self):
        # +999 is not a valid country code
        assert valid_phone("+999123456789") is None

    def test_auth_start_rejects_bad_phone(self, client):
        r = client.post("/api/auth/start", json={"phone": "not-a-phone"})
        assert r.status_code == 422 or r.status_code == 400

    def test_auth_start_rejects_garbage(self, client):
        """Phone numbers with unknown country codes are rejected."""
        r = client.post("/api/auth/start", json={"phone": "+9991234567"})
        assert r.status_code in (400, 422)


# ---- ID expiry fixes ---------------------------------------------------------------------

TODAY = date(2026, 11, 28)


class TestExpiryFixes:
    def test_valid_from_not_treated_as_expiry(self):
        """'Valid From 13-03-2014' is a start date, not expiry. Must NOT be treated as expired."""
        _, state = national_id.find_expiry(["Valid From 13-03-2014"], TODAY)
        assert state == "unknown"

    def test_valid_till_treated_as_expiry(self):
        """'Valid Till 13-03-2046' is an end date. Must be treated as valid."""
        exp, state = national_id.find_expiry(["Valid Till 13-03-2046"], TODAY)
        assert state == "valid"

    def test_dual_validity_uses_later_date(self):
        """'Validity(NT) 13-03-2046 Validity(TR) 01-05-2022': the later date (2046) decides, so valid."""
        _, state = national_id.find_expiry(["Validity(NT) 13-03-2046 Validity(TR) 01-05-2022"], TODAY)
        assert state == "valid"

    def test_only_valid_from_no_end_means_unknown(self):
        """A card with ONLY 'Valid From' and no validity end: expiry 'unknown' (does not block)."""
        _, state = national_id.find_expiry(["Valid From 13-03-2014", "DOB: 01-01-1990"], TODAY)
        assert state == "unknown"

    def test_valid_from_to_pattern(self):
        """'Valid from 02-05-2019 to 01-05-2039' should use the 'to' date."""
        _, state = national_id.find_expiry(["Valid from 02-05-2019 to 01-05-2039"], TODAY)
        assert state == "valid"

    def test_indian_licence_valid_from_does_not_expire(self):
        """An Indian DL with 'Valid From 13-03-2014' and 'Valid Till 12-03-2034' should not say expired."""
        card = national_id.extract([
            "GOVERNMENT OF INDIA", "DRIVING LICENCE",
            "1. KUMAR", "2. RAVI",
            "Valid From 13-03-2014", "Valid Till 12-03-2034",
        ], TODAY)
        assert card.expiry_state == "valid"


# ---- Date disambiguation -----------------------------------------------------------------

class TestDateDisambiguation:
    def test_ambiguous_date_one_future_one_past(self):
        """13-03-2046 could be dd-mm or mm-dd. If one reading is future and one past, prefer future for expiry."""
        # 13-03-2046: only dd-mm-yyyy is valid (month 13 doesn't exist), so it's unambiguous -> valid
        _, state = national_id.find_expiry(["Expiry 13-03-2046"], TODAY)
        assert state == "valid"

    def test_ambiguous_date_both_future(self):
        """05/06/2030: both readings are future -> should be valid."""
        _, state = national_id.find_expiry(["Expiry 05/06/2030"], TODAY)
        assert state == "valid"

    def test_ambiguous_date_both_past(self):
        """05/06/2020: both readings (May 6 or Jun 5, 2020) are in the past -> expired."""
        _, state = national_id.find_expiry(["Expiry 05/06/2020"], TODAY)
        assert state == "expired"

    def test_disambiguation_prefers_future(self):
        """05/12/2026 (TODAY=Nov 28, 2026): May 12 is past, Dec 5 is future -> pick future -> valid."""
        _, state = national_id.find_expiry(["Expiry 05/12/2026"], TODAY)
        assert state == "valid"
