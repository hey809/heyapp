import os
import sys
import tempfile
from pathlib import Path

import pytest

# Uses TEST_DATABASE_URL if set (PostgreSQL), otherwise a temporary SQLite file.
_tmp = tempfile.mkdtemp(prefix="hey-test-")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", f"sqlite+aiosqlite:///{_tmp}/test.db")
os.environ.update(DATA_DIR=f"{_tmp}/data", SECRET_KEY="test-secret-key-for-unit-tests-only-0123456789", DEMO_OTP="true",
                  HEY_ENV="development",
                  # v8.0 (SECURITY-AUDIT.md M2): /admin's session cookie is `Secure` by default now, and TestClient
                  # talks plain HTTP to a host called "testserver", so the cookie jar would drop it and every
                  # /admin test would see a signed-out browser. This is the opt-out the fix provides for exactly
                  # that case. tests/test_admin_session_80.py turns it back off to prove the default itself.
                  ADMIN_INSECURE_COOKIE="true",
                  VERIFY_KEY="dGVzdC1vbmx5LXZlcmlmeS1rZXktMzItYnl0ZXMhISE=")  # base64 of "test-only-verify-key-32-bytes!!!"
# The server folder may hold the owner's working .env (real SMS provider, reviewer phones). Tests never use it: these
# are set (empty) BEFORE the app reads .env, and .env never overrides what is already in the environment.
for _k in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_VERIFY_SID", "REVIEW_PHONE", "REVIEW_CODE", "REVIEW_PHONE_2", "REVIEW_CODE_2"):
    os.environ[_k] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.security import auth_limit, phone_code_limit, phone_verify_limit, recover_limit, report_limit  # noqa: E402


# Night 5 (A8): the server-wide SMS budgets are counted in the database (table sms_sends), so that a restart does not
# hand out a fresh allowance. The test database lives for the whole run, so without this the 21st test that takes the
# paid-SMS path inside one minute would be refused by the budget of the 20 before it. A booking is noticed here (no
# test-only switch inside the app), and the ledger is emptied before the next test, on a connection of its own.
_sms_booked = False


def _watch_sms_bookings():
    from app import smsguard  # noqa: PLC0415

    real_book = smsguard.book

    async def book(phone, session):
        global _sms_booked
        _sms_booked = True
        return await real_book(phone, session)

    smsguard.book = book


def _forget_sms_ledger():
    global _sms_booked
    if not _sms_booked:
        return
    _sms_booked = False
    import asyncio  # noqa: PLC0415

    from sqlalchemy import delete  # noqa: PLC0415
    from sqlalchemy.ext.asyncio import create_async_engine  # noqa: PLC0415
    from sqlalchemy.pool import NullPool  # noqa: PLC0415

    from app.smsguard import SmsSend  # noqa: PLC0415

    async def go():
        engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
        async with engine.begin() as conn:
            await conn.execute(delete(SmsSend))
        await engine.dispose()

    asyncio.run(go())


_watch_sms_bookings()


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _no_rate_limit():
    auth_limit.hits.clear()
    report_limit.hits.clear()
    recover_limit.hits.clear()
    phone_code_limit.hits.clear()  # v8.0: sign-in limits per phone number
    phone_verify_limit.hits.clear()
    from app.routers.attachments import upload_limit  # noqa: PLC0415  (v8.0: chat uploads per account)

    upload_limit.hits.clear()
    from app import smsguard  # noqa: PLC0415  (night 5, A8: the in-memory SMS cost caps; the ledger is the database's)

    _forget_sms_ledger()
    smsguard.reset()
    from app.routers import admin  # noqa: PLC0415  (night 5: /admin's sign-in attempts, counted per address)

    admin.login_limit.hits.clear()
    yield
