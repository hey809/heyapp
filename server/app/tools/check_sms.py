"""Find out why the sign-in code is not arriving.

Run it from the hey-server folder:
    .venv\\Scripts\\python.exe -m app.tools.check_sms            (just check the setup)
    .venv\\Scripts\\python.exe -m app.tools.check_sms +919876543210   (also send a real code)

It prints plain sentences, never the Auth Token.
"""

import sys

from ..config import settings
from ..sms import diagnose, sms_enabled

OK = "  OK   "
BAD = " FAIL  "
WARN = " WARN  "


def _mask(value: str | None) -> str:
    if not value:
        return "(not set)"
    return f"{value[:6]}…{value[-4:]} ({len(value)} characters)"


def main() -> int:
    print()
    print("=== Hey: checking the SMS setup ===")
    print()

    # 1. Settings present?
    print("1. Settings in .env")
    print(f"   TWILIO_ACCOUNT_SID  {_mask(settings.twilio_account_sid)}")
    print(f"   TWILIO_VERIFY_SID   {_mask(settings.twilio_verify_sid)}")
    print(f"   TWILIO_AUTH_TOKEN   {_mask(settings.twilio_auth_token)}")
    if not sms_enabled():
        print(f"{BAD} One of the three is missing, so the server cannot send real SMS.")
        print("       Add the missing line to .env and start the server again.")
        return 1
    if not settings.twilio_account_sid.startswith("AC"):
        print(f"{BAD} TWILIO_ACCOUNT_SID should start with AC.")
        return 1
    if not settings.twilio_verify_sid.startswith("VA"):
        print(f"{BAD} TWILIO_VERIFY_SID should start with VA. The one starting with AC is the account, not the service.")
        return 1
    print(f"{OK} All three are set and look like Twilio ids.")
    print()

    # 2. Package installed?
    print("2. Twilio package")
    try:
        from twilio.rest import Client  # noqa: PLC0415
    except ImportError as e:
        d = diagnose(e)
        print(f"{BAD} {d.what}")
        print(f"       {d.fix}")
        return 1
    print(f"{OK} Installed.")
    print()

    client = Client(settings.twilio_account_sid, settings.twilio_auth_token)

    # 3. Credentials + account type
    print("3. Twilio account")
    try:
        account = client.api.v2010.accounts(settings.twilio_account_sid).fetch()
    except Exception as e:  # noqa: BLE001
        d = diagnose(e)
        print(f"{BAD} {d.what}")
        print(f"       {d.fix}")
        print(f"       Twilio said: {d.detail}")
        return 1
    print(f"{OK} Reached Twilio. Account '{account.friendly_name}', status {account.status}.")

    is_trial = str(account.type).lower().startswith("trial")
    if is_trial:
        print(f"{BAD} This is a TRIAL account. It can only text numbers you added as Verified Caller IDs.")
        print("       This is the usual reason a code never arrives.")
        print("       Fix: Twilio console -> Billing -> Upgrade, or add the number under")
        print("            Phone Numbers -> Manage -> Verified Caller IDs.")
    else:
        print(f"{OK} Account type: {account.type} (not a trial).")

    try:
        balance = client.api.v2010.accounts(settings.twilio_account_sid).balance.fetch()
        print(f"{OK} Balance: {balance.balance} {balance.currency}")
        if float(balance.balance) <= 0:
            print(f"{BAD} No balance left, so Twilio will refuse to send.")
    except Exception as e:  # noqa: BLE001
        print(f"{WARN} Could not read the balance: {e}")
    print()

    # 4. Verify service
    print("4. Verify service")
    try:
        service = client.verify.v2.services(settings.twilio_verify_sid).fetch()
    except Exception as e:  # noqa: BLE001
        d = diagnose(e)
        print(f"{BAD} {d.what}")
        print(f"       {d.fix}")
        print(f"       Twilio said: {d.detail}")
        return 1
    print(f"{OK} Service '{service.friendly_name}', code length {service.code_length}.")
    print()

    # 5. Recent attempts
    print("5. Recent code attempts on this account")
    try:
        attempts = list(client.verify.v2.verification_attempts.list(limit=5))
        if not attempts:
            print("       None yet. The app has never reached Twilio, or they are older than the window.")
        for a in attempts:
            country = (a.channel_data or {}).get("country_code", "?")
            print(f"       {a.date_created:%Y-%m-%d %H:%M}  {a.channel}  to {country}  -> {a.conversion_status}")
    except Exception as e:  # noqa: BLE001
        print(f"{WARN} Could not read the attempts: {e}")
    print()

    # 6. Optional live send
    phone = sys.argv[1] if len(sys.argv) > 1 else None
    if not phone:
        print("To send a real code now, run it again with your number:")
        print("   .venv\\Scripts\\python.exe -m app.tools.check_sms +919876543210")
        print()
        return 0

    print(f"6. Sending a real code to {phone}")
    try:
        v = client.verify.v2.services(settings.twilio_verify_sid).verifications.create(to=phone, channel="sms")
    except Exception as e:  # noqa: BLE001
        d = diagnose(e)
        print(f"{BAD} {d.what}")
        print(f"       {d.fix}")
        print(f"       Twilio said: {d.detail}")
        return 1
    print(f"{OK} Twilio accepted it. Status: {v.status}.")
    print("       If the SMS still does not arrive in a minute, the carrier dropped it.")
    print("       Look at Twilio console -> Monitor -> Logs -> Errors for the reason.")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
