"""Sends the sign-in code by SMS through Twilio Verify.

Needs in .env:
  TWILIO_ACCOUNT_SID=...     (Twilio console -> Account SID)
  TWILIO_AUTH_TOKEN=...      (Twilio console -> Auth Token)
  TWILIO_VERIFY_SID=...     (Twilio console -> Verify -> Service SID)
Optional:
  DEMO_OTP=false             (stop showing the code in the app once SMS works)

Legacy MSG91 settings (MSG91_AUTHKEY, MSG91_TEMPLATE_ID) are ignored if present.
"""

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from .config import settings

log = logging.getLogger("hey.sms")

_client = None

# Night 5 (N5-A1-6). The Twilio SDK is blocking (it uses `requests`). It used to be called straight from the event
# loop, so for as long as Twilio took to answer ONE /auth/start or /auth/verify, nothing else on the server ran: no
# other request, no socket, no health check. Both endpoints work without an account. And the SDK has no time limit
# unless given one, so a stalled connection held everything until TCP gave up.
#   TWILIO_TIMEOUT_SECONDS  the limit on one call to Twilio (connect and read).
#   SMS_THREADS             calls to Twilio running at once, on threads of their own (not the shared pool that file
#                           and face work use, so a slow Twilio cannot starve those either).
#   SMS_WAITING_MAX         running plus waiting. Beyond it a call is refused at once with BUSY instead of queueing:
#                           a waiting sign-in holds a database connection, and an endless queue of them would take
#                           the whole pool (DB_POOL_SIZE + DB_MAX_OVERFLOW) away from everyone who is signed in.
TWILIO_TIMEOUT_SECONDS = 10
SMS_THREADS = 4
SMS_WAITING_MAX = 8
BUSY = "busy"  # the `info` of a call refused because SMS_WAITING_MAX calls are already under way
_pool: ThreadPoolExecutor | None = None
_under_way = 0


class _Busy(Exception):
    pass


async def _off_loop(fn, *args):
    """Runs a blocking Twilio call on one of the SMS threads. Raises _Busy when too many are already under way."""
    global _pool, _under_way
    if _under_way >= SMS_WAITING_MAX:
        raise _Busy()
    if _pool is None:
        _pool = ThreadPoolExecutor(max_workers=SMS_THREADS, thread_name_prefix="hey-sms")
    _under_way += 1
    try:
        return await asyncio.get_running_loop().run_in_executor(_pool, fn, *args)
    finally:
        _under_way -= 1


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
        from twilio.http.http_client import TwilioHttpClient  # noqa: PLC0415
        from twilio.rest import Client  # noqa: PLC0415

        _client = Client(settings.twilio_account_sid, settings.twilio_auth_token,
                         http_client=TwilioHttpClient(timeout=TWILIO_TIMEOUT_SECONDS))  # N5-A1-6: never wait for ever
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


def _send_blocking(phone: str) -> str:
    """The blocking SDK call behind send_verification. Runs on an SMS thread (see _off_loop), never on the loop."""
    client = _twilio_client()
    return client.verify.v2.services(
        settings.twilio_verify_sid
    ).verifications.create(to=phone, channel="sms").status


def _check_blocking(phone: str, code: str) -> str:
    """The blocking SDK call behind check_verification. Runs on an SMS thread, never on the loop."""
    client = _twilio_client()
    return client.verify.v2.services(
        settings.twilio_verify_sid
    ).verification_checks.create(to=phone, code=code).status


async def send_verification(phone: str) -> tuple[bool, str]:
    """Ask Twilio Verify to send a code to `phone`. Twilio generates, sends and stores the code.
    Returns (ok, info). The code is NOT returned -- Twilio manages it. `info` is for the log and the operator, never
    for the caller of the API (N5-A1-5); it is BUSY when the call was not made because too many are under way."""
    try:
        sent_status = await _off_loop(_send_blocking, phone)
        log.info("Twilio verification sent to %s, status=%s", mask_phone(phone), sent_status)
        clear_last_failure()
        return True, sent_status
    except _Busy:
        log.warning("SMS provider busy: no code sent to %s (%d calls under way)", mask_phone(phone), _under_way)
        return False, BUSY
    except Exception as e:
        log.warning("Twilio could not send a code to %s: %s", mask_phone(phone), _scrub(e, phone))
        # diagnose() keys on ImportError by type; that one never carries a number, so it keeps its type.
        remember_failure(e if isinstance(e, ImportError) else _scrub(e, phone))
        return False, _scrub(e, phone)


async def check_verification(phone: str, code: str) -> tuple[bool, str]:
    """Check a code with Twilio Verify. Returns (approved, info); info is BUSY when the check was not made because
    too many calls to Twilio are already under way (the caller should say "try again", not "wrong code")."""
    try:
        check_status = await _off_loop(_check_blocking, phone, code)
        approved = check_status == "approved"
        if approved:
            log.info("Twilio verification approved for %s", mask_phone(phone))
        else:
            log.info("Twilio verification NOT approved for %s (status=%s)", mask_phone(phone), check_status)
        return approved, check_status
    except _Busy:
        log.warning("SMS provider busy: code for %s not checked (%d calls under way)", mask_phone(phone), _under_way)
        return False, BUSY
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
