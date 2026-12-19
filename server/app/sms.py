"""Sends the sign-in code by SMS through Twilio Verify.

Needs in .env:
  TWILIO_ACCOUNT_SID=...     (Twilio console -> Account SID)
  TWILIO_AUTH_TOKEN=...      (Twilio console -> Auth Token)
  TWILIO_VERIFY_SID=...     (Twilio console -> Verify -> Service SID)
Optional:
  DEMO_OTP=false             (stop showing the code in the app once SMS works)

Legacy MSG91 settings (MSG91_AUTHKEY, MSG91_TEMPLATE_ID) are ignored if present.
"""

import logging
from dataclasses import dataclass

from .config import settings

log = logging.getLogger("hey.sms")

_client = None


def mask_phone(phone: str) -> str:
    """v8.0: how a phone number may appear in the log — its last 4 digits ("…3210"), never more. The old form,
    "+91987654****", kept 9 of 13 characters, which is enough to identify a person."""
    digits = "".join(ch for ch in phone or "" if ch.isdigit())
    return "…" + digits[-4:]


def _scrub(text: object, phone: str) -> str:
    """Twilio's error text usually quotes the whole number ("The 'To' number +91… is not valid"): mask it out,
    with and without its +, before the text goes anywhere near a log line."""
    out = str(text)
    digits = "".join(ch for ch in phone or "" if ch.isdigit())
    if digits:
        out = out.replace("+" + digits, mask_phone(phone)).replace(digits, mask_phone(phone))
    return out


def _twilio_client():
    """Lazy singleton: the Twilio client is created on first use."""
    global _client
    if _client is None:
        from twilio.rest import Client  # noqa: PLC0415

        _client = Client(settings.twilio_account_sid, settings.twilio_auth_token)
    return _client


def sms_enabled() -> bool:
    """True when Twilio Verify is configured and real SMS can be sent."""
    return bool(
        settings.twilio_account_sid
        and settings.twilio_auth_token
        and settings.twilio_verify_sid
    )


def sms_provider() -> str:
    """For /api/health: 'twilio' when configured, 'demo' otherwise."""
    return "twilio" if sms_enabled() else "demo"


async def send_verification(phone: str) -> tuple[bool, str]:
    """Ask Twilio Verify to send a code to `phone`. Twilio generates, sends and stores the code.
    Returns (ok, info). The code is NOT returned -- Twilio manages it."""
    try:
        client = _twilio_client()
        verification = client.verify.v2.services(
            settings.twilio_verify_sid
        ).verifications.create(to=phone, channel="sms")
        log.info("Twilio verification sent to %s, status=%s", mask_phone(phone), verification.status)
        clear_last_failure()
        return True, verification.status
    except Exception as e:
        log.warning("Twilio could not send a code to %s: %s", mask_phone(phone), _scrub(e, phone))
        # diagnose() keys on ImportError by type; that one never carries a number, so it keeps its type.
        remember_failure(e if isinstance(e, ImportError) else _scrub(e, phone))
        return False, _scrub(e, phone)


async def check_verification(phone: str, code: str) -> tuple[bool, str]:
    """Check a code with Twilio Verify. Returns (approved, info)."""
    try:
        client = _twilio_client()
        check = client.verify.v2.services(
            settings.twilio_verify_sid
        ).verification_checks.create(to=phone, code=code)
        approved = check.status == "approved"
        if approved:
            log.info("Twilio verification approved for %s", mask_phone(phone))
        else:
            log.info("Twilio verification NOT approved for %s (status=%s)", mask_phone(phone), check.status)
        return approved, check.status
    except Exception as e:
        log.warning("Twilio check for %s failed: %s", mask_phone(phone), _scrub(e, phone))
        return False, _scrub(e, phone)

# ---------------------------------------------------------------- diagnosis
# When Twilio refuses, the owner needs a sentence they can act on, not a stack trace.

@dataclass
class Diagnosis:
    cause: str          # package_missing | trial_account | geo_blocked | bad_credentials |
                        # bad_service_sid | account_inactive | unknown
    what: str           # one line: what went wrong
    fix: str            # one line: what to do about it
    detail: str         # the original text from Twilio, kept verbatim


def diagnose(err: BaseException | str) -> Diagnosis:
    """Turn a Twilio failure into something the owner can act on."""
    detail = str(err)
    low = detail.lower()

    if isinstance(err, ImportError) or "no module named 'twilio'" in low:
        return Diagnosis(
            "package_missing",
            "The Twilio package is not installed on this computer.",
            "Run SETUP.bat again in the hey-server folder, then start the server.",
            detail,
        )
    if "compliance profile" in low or "21608" in detail:
        return Diagnosis(
            "no_compliance_profile",
            "Twilio will only text numbers you have verified until your account has an approved "
            "Primary Compliance Profile.",
            "To test today: add the number as a Verified Caller ID "
            "(console.twilio.com -> Phone Numbers -> Manage -> Verified Caller IDs). "
            "Before real users: finish the Primary Compliance Profile under Trust Hub in the Twilio console "
            "(identity details and an ID document); after it is approved, any number in your allowed countries works.",
            detail,
        )
    if "unverified" in low and "trial" in low:
        return Diagnosis(
            "trial_account",
            "This Twilio account is still a trial account, so it can only text numbers you verified in the console.",
            "Upgrade the Twilio account (Billing -> Upgrade), or add this number under Phone Numbers -> Verified Caller IDs.",
            detail,
        )
    if "permission to send" in low or "not been enabled for the region" in low or "geo" in low:
        return Diagnosis(
            "geo_blocked",
            "Twilio is not allowed to text this country from your account.",
            "In the Twilio console open Verify -> Fraud & Geo permissions and tick this country.",
            detail,
        )
    if "401" in detail or "authenticate" in low or "username" in low:
        return Diagnosis(
            "bad_credentials",
            "Twilio rejected the account details.",
            "Check TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN in .env. If the Auth Token was rotated, paste the new one.",
            detail,
        )
    if "404" in detail or "was not found" in low:
        return Diagnosis(
            "bad_service_sid",
            "Twilio could not find that Verify service.",
            "Check TWILIO_VERIFY_SID in .env. It starts with VA and is shown under Verify -> Services.",
            detail,
        )
    if "not active" in low or "insufficient funds" in low or "suspended" in low:
        return Diagnosis(
            "account_inactive",
            "The Twilio account is not active or has no balance.",
            "Add funds in the Twilio console under Billing.",
            detail,
        )
    return Diagnosis(
        "unknown",
        "Twilio refused to send the code.",
        "Open Twilio console -> Monitor -> Logs -> Errors for the full reason.",
        detail,
    )


_last_failure: dict | None = None


def remember_failure(err: BaseException | str) -> dict:
    """Keep the last SMS failure so /api/health and CHECK-SMS.bat can show it in plain words."""
    global _last_failure
    d = diagnose(err)
    _last_failure = {"cause": d.cause, "what": d.what, "fix": d.fix, "detail": d.detail}
    log.error("SMS NOT SENT (%s): %s  ->  %s", d.cause, d.what, d.fix)
    return _last_failure


def clear_last_failure() -> None:
    global _last_failure
    _last_failure = None


def last_failure() -> dict | None:
    return _last_failure
