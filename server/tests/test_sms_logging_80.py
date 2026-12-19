"""Phone numbers in the server log: the last 4 digits, never more.

The Twilio log lines printed the number minus its last 4 digits ("+91987654****") — 9 of 13 characters, enough to
identify a person. And the failure line logged Twilio's exception text verbatim, which usually quotes the whole
number ("The 'To' number +919876543210 is not a valid phone number"). Now every line shows only "…3210".
"""

import logging
from types import SimpleNamespace

import pytest

from app import sms

PHONE = "+919876543210"
LEAKS = ("+919876543210", "919876543210", "+91987654", "987654")


class FakeTwilio:
    def __init__(self, fail: bool = False, status: str = "approved"):
        self.fail, self.status = fail, status

    @property
    def verify(self):
        return self

    @property
    def v2(self):
        return self

    def services(self, _sid):
        return self

    @property
    def verifications(self):
        return self

    @property
    def verification_checks(self):
        return self

    def create(self, to, **_):
        if self.fail:
            raise RuntimeError(f"HTTP 400 error: Unable to create record: The 'To' number {to} is not a valid phone number.")
        return SimpleNamespace(status=self.status)


@pytest.fixture
def logs(caplog):
    caplog.set_level(logging.DEBUG, logger="hey.sms")
    return caplog


def _assert_clean(caplog):
    text = caplog.text
    assert text, "nothing was logged at all"
    for leak in LEAKS:
        assert leak not in text, f"{leak!r} of the phone number reached the log:\n{text}"
    assert "3210" in text, "the last digits should still be there, to tell numbers apart"


def test_mask_shows_only_the_last_four_digits():
    assert sms.mask_phone(PHONE) == "…3210"
    assert sms.mask_phone("") == "…"


@pytest.mark.parametrize("fail, status", [(False, "pending"), (True, "")])
def test_sending_a_code_logs_no_more_than_the_last_digits(monkeypatch, logs, fail, status):
    import asyncio

    monkeypatch.setattr(sms, "_twilio_client", lambda: FakeTwilio(fail=fail, status=status))
    asyncio.run(sms.send_verification(PHONE))
    if fail:  # the failure path logs too now, so the owner can see a failed send
        assert "…3210" in logs.text
    _assert_clean(logs)


@pytest.mark.parametrize("fail, status", [(False, "approved"), (False, "pending"), (True, "")])
def test_checking_a_code_logs_no_more_than_the_last_digits(monkeypatch, logs, fail, status):
    import asyncio

    monkeypatch.setattr(sms, "_twilio_client", lambda: FakeTwilio(fail=fail, status=status))
    asyncio.run(sms.check_verification(PHONE, "123456"))
    _assert_clean(logs)
