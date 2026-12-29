"""Night 5, A8 (N5-A8-1 .. N5-A8-6): how much money can one stranger burn through POST /api/auth/start?

Every code is a paid SMS through Twilio Verify (about 11 rupees). Before tonight the only brakes were 20 requests
per 5 minutes per address (240 an hour) and 5 codes an hour per number. So:

  - one address, a new number each time ........ 240 SMS an hour, about 2,640 rupees an hour, 63,360 a day;
  - a new address each time (a botnet, a proxy pool, or a free IPv6 /48 tunnel: 65,536 separate /64 "addresses")
    and a new number each time ................. no limit at all: as fast as the server answers;
  - numbers in any of 200 countries, including the ranges SMS-pumping fraud collects on, at several times the price.

The tests below are that stranger, with Twilio replaced by a counter (nothing here can reach Twilio). Each one counts
the paid SMS that went out. The caps live in app/smsguard.py and are settings (SMS_MAX_..., SMS_COUNTRIES): the
tests set small ones so a handful of requests shows each cap.
"""

from contextlib import contextmanager

import pytest

from app import sms as sms_mod
from app.config import settings
from app.security import auth_limit, phone_code_limit

RUPEES_PER_SMS = 11

CAPS = ("sms_max_per_ip_hour", "sms_max_per_ip_day", "sms_max_per_net_hour", "sms_max_per_number_day",
        "sms_max_per_prefix_hour", "sms_max_per_country_hour", "sms_max_per_country_day",
        "sms_max_per_minute", "sms_max_per_hour", "sms_max_per_day")


@pytest.fixture
def twilio(monkeypatch):
    """The production path, with Twilio replaced by a list of the numbers a paid SMS went to."""
    sent: list[str] = []

    async def send(phone):
        sent.append(phone)
        return True, "pending"

    async def check(phone, code):
        return code == "123456", "approved" if code == "123456" else "pending"

    monkeypatch.setattr(sms_mod, "sms_enabled", lambda: True)
    monkeypatch.setattr(sms_mod, "send_verification", send)
    monkeypatch.setattr(sms_mod, "check_verification", check)
    return sent


@pytest.fixture(autouse=True)
def _clean_books(client, monkeypatch):
    """Every cap off unless the test turns it on (0 = off), all countries allowed, and empty counters."""
    for name in CAPS:
        monkeypatch.setattr(settings, name, 0, raising=False)
    monkeypatch.setattr(settings, "sms_countries", "", raising=False)
    monkeypatch.setattr(settings, "sms_blocked_prefixes", "", raising=False)
    _reset(client)
    yield
    _reset(client)


def _reset(client):
    try:
        from app import smsguard
    except ImportError:  # before the fix: nothing to reset
        return
    smsguard.reset()
    client.portal.call(_clear_ledger)


async def _clear_ledger():
    from sqlalchemy import delete

    from app.db import SessionLocal
    from app.smsguard import SmsSend

    async with SessionLocal() as s:
        await s.execute(delete(SmsSend))
        await s.commit()


async def _ledger_rows():
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.smsguard import SmsSend

    async with SessionLocal() as s:
        return list((await s.execute(select(SmsSend))).scalars())


async def _age_ledger(seconds: int):
    """Every send so far happened `seconds` earlier: what the passing of that much time does to the budgets."""
    from datetime import timedelta

    from sqlalchemy import select

    from app.db import SessionLocal, as_utc
    from app.smsguard import SmsSend

    async with SessionLocal() as s:
        for row in (await s.execute(select(SmsSend))).scalars():
            row.at = as_utc(row.at) - timedelta(seconds=seconds)
        await s.commit()


def cap(monkeypatch, **caps):
    for name, value in caps.items():
        assert name in CAPS or name in ("sms_countries", "sms_blocked_prefixes"), name
        monkeypatch.setattr(settings, name, value, raising=False)


@contextmanager
def from_address(client, host):
    """The next requests arrive from `host` (what request.client.host is behind Caddy)."""
    transport = client._transport
    old = transport.client
    transport.client = (host, 50000)
    try:
        yield
    finally:
        transport.client = old


def start(client, phone, host=None, **kw):
    if host is None:
        return client.post("/api/auth/start", json={"phone": phone, **kw})
    with from_address(client, host):
        return client.post("/api/auth/start", json={"phone": phone, **kw})


def india(block: int, last: int = 0) -> str:
    """+91 9058 BBB LLL: A8's own range. `block` picks the 1,000-number block, `last` the number inside it."""
    return f"+919058{block:03d}{last:03d}"


def sentence(r) -> str:
    d = r.json().get("detail")
    assert isinstance(d, str) and d.strip(), r.text
    assert "\u2014" not in d, "an em dash in text a person reads"
    return d


def bill(sent) -> str:
    return f"{len(sent)} paid SMS went out (about {len(sent) * RUPEES_PER_SMS} rupees)"


# ---- N5-A8-1: one address, a new number every time ---------------------------------------------------------------------

def test_one_address_rotating_numbers_is_capped_per_hour(client, twilio, monkeypatch):
    """60 requests from one address, each for a different number in a different block, over "an hour" (the 20-per-5-
    minutes request limit is cleared every 20 requests, as three 5-minute waits would). Before: 60 SMS."""
    cap(monkeypatch, sms_max_per_ip_hour=6)
    codes = []
    for i in range(60):
        if i % 20 == 0:
            auth_limit.hits.clear()
        codes.append(start(client, india(i), host="203.0.113.7").status_code)
    assert len(twilio) == 6, bill(twilio)
    assert codes[:6] == [200] * 6 and set(codes[6:]) == {429}, codes


def test_the_per_address_refusal_is_a_sentence_with_a_retry_time(client, twilio, monkeypatch):
    cap(monkeypatch, sms_max_per_ip_hour=1)
    assert start(client, india(100), host="203.0.113.8").status_code == 200
    r = start(client, india(101), host="203.0.113.8")
    assert r.status_code == 429
    assert "network" in sentence(r).lower()
    assert int(r.headers["retry-after"]) > 0


def test_one_address_is_capped_per_day_too(client, twilio, monkeypatch):
    """The hourly cap alone still lets one address send 24 times as much in a day. The hour is rolled by clearing the
    hourly counter; the daily one must remember."""
    from app import smsguard

    cap(monkeypatch, sms_max_per_ip_hour=3, sms_max_per_ip_day=5)
    for hour in range(4):
        smsguard.per_ip_hour.hits.clear()
        auth_limit.hits.clear()
        for i in range(4):
            start(client, india(200 + hour * 10 + i), host="203.0.113.9")
    assert len(twilio) == 5, bill(twilio)


def test_another_address_is_not_affected(client, twilio, monkeypatch):
    cap(monkeypatch, sms_max_per_ip_hour=1)
    assert start(client, india(300), host="203.0.113.10").status_code == 200
    assert start(client, india(301), host="203.0.113.10").status_code == 429
    assert start(client, india(302), host="203.0.113.11").status_code == 200


# ---- N5-A8-2: IPv6, a new /64 every time (one free /48 tunnel is 65,536 of them) ----------------------------------------

def test_rotating_slash64s_inside_one_slash48_is_capped(client, twilio, monkeypatch):
    """Night 3 counted an IPv6 client as its /64. Providers and free tunnel brokers hand one person a /56 or a /48:
    256 or 65,536 separate /64s, each with its own fresh allowance. Before: 40 SMS from 40 "addresses"."""
    cap(monkeypatch, sms_max_per_ip_hour=5, sms_max_per_net_hour=8)
    codes = [start(client, india(400 + i), host=f"2001:db8:77:{i:x}::1").status_code for i in range(40)]
    assert len(twilio) == 8, bill(twilio)
    assert set(codes[8:]) == {429}, codes
    # another /48 is someone else
    assert start(client, india(450), host="2001:db8:78:1::1").status_code == 200


def test_ipv4_addresses_are_not_lumped_together(client, twilio, monkeypatch):
    """A carrier's NAT pool can be a whole /24 of unrelated people: IPv4 stays per address."""
    cap(monkeypatch, sms_max_per_ip_hour=1, sms_max_per_net_hour=2)
    codes = [start(client, india(460 + i), host=f"198.51.100.{i + 1}").status_code for i in range(6)]
    assert codes == [200] * 6, codes


# ---- N5-A8-3: a new address AND a new number every time: nothing but a global budget can stop it -----------------------

def test_rotating_addresses_and_numbers_is_capped_per_minute(client, twilio, monkeypatch):
    """40 requests, 40 addresses, 40 numbers in 40 blocks. Before: 40 SMS, and 4,000 would have been 4,000.
    Numbers with no account get four fifths of a global budget (the rest is the reserve, tested below)."""
    cap(monkeypatch, sms_max_per_minute=10)
    codes = [start(client, india(500 + i), host=f"192.0.2.{i + 1}").status_code for i in range(40)]
    assert len(twilio) == 8, bill(twilio)
    assert codes[:8] == [200] * 8 and set(codes[8:]) == {429}, codes


def test_the_global_refusal_is_a_sentence_with_a_retry_time(client, twilio, monkeypatch):
    cap(monkeypatch, sms_max_per_minute=1)
    assert start(client, india(550), host="192.0.2.60").status_code == 200
    r = start(client, india(551), host="192.0.2.61")
    assert r.status_code == 429
    assert "codes" in sentence(r).lower()
    assert 0 < int(r.headers["retry-after"]) <= 60


def test_the_hourly_and_daily_budgets_hold_when_the_minute_has_passed(client, twilio, monkeypatch):
    """Rows are aged in the ledger (as time passing would): a minute-old send leaves the minute, not the hour; an
    hour-old one leaves the hour, not the day."""
    from app import smsguard

    cap(monkeypatch, sms_max_per_minute=5, sms_max_per_hour=10, sms_max_per_day=15)   # strangers: 4, 8 and 12
    n = iter(range(1000))

    def burst(count):
        return [start(client, india(600 + next(n)), host=f"192.0.2.{100 + next(n) % 100}").status_code for _ in range(count)]

    assert burst(5) == [200] * 4 + [429]                         # the minute is full
    client.portal.call(_age_ledger, 61)                          # ... a minute later
    assert burst(5) == [200] * 4 + [429]                         # the hour is full
    client.portal.call(_age_ledger, 3600)                        # ... an hour later
    assert burst(5) == [200] * 4 + [429]                         # the day is full
    assert len(twilio) == 12, bill(twilio)
    client.portal.call(_age_ledger, 24 * 3600)                   # ... a day later: everything is free again
    assert burst(1) == [200]


def test_the_global_budget_survives_a_restart(client, twilio, monkeypatch):
    """Every other limiter is a dict in memory: a restart (a deploy, a crash, an out-of-memory kill somebody
    provoked) hands the attacker a fresh allowance. The money budget is kept in the database."""
    from app import smsguard

    cap(monkeypatch, sms_max_per_day=3)
    for i in range(3):
        assert start(client, india(700 + i), host=f"192.0.2.{i + 1}").status_code == 200
    smsguard.reset()                                             # what a restart does to memory
    auth_limit.hits.clear()
    phone_code_limit.hits.clear()
    assert start(client, india(710), host="192.0.2.50").status_code == 429
    assert len(twilio) == 3, bill(twilio)


def test_a_refused_request_does_not_use_up_the_number(client, twilio, monkeypatch):
    """While an attacker holds the global budget at its ceiling, a real person who taps "send code" a few times
    must not also lock their own number for an hour (phone_code_limit) with requests that sent nothing."""
    cap(monkeypatch, sms_max_per_minute=1)
    assert start(client, india(720), host="192.0.2.70").status_code == 200
    victim = india(721)
    for _ in range(phone_code_limit.limit + 2):
        assert start(client, victim, host="192.0.2.71").status_code == 429
    assert not phone_code_limit.hits.get(victim), "refused requests were counted against the person's number"


def test_a_request_refused_for_its_address_does_not_use_the_global_budget(client, twilio, monkeypatch):
    """Otherwise one address could drain everyone's budget with requests that never send anything."""
    cap(monkeypatch, sms_max_per_ip_hour=1, sms_max_per_hour=3)
    assert start(client, india(730), host="192.0.2.80").status_code == 200
    for i in range(10):
        assert start(client, india(731 + i), host="192.0.2.80").status_code == 429
    assert start(client, india(745), host="192.0.2.81").status_code == 200
    assert start(client, india(746), host="192.0.2.82").status_code == 200
    assert len(twilio) == 3, bill(twilio)


def test_a_send_twilio_refused_gives_its_place_back(client, monkeypatch):
    """A Twilio outage (or a number Twilio will not text) costs nothing, so it must not eat the day's budget and
    stretch a ten-minute outage into a day without sign-in."""
    failing = {"on": True}
    sent = []

    async def send(phone):
        if failing["on"]:
            return False, "upstream is down"
        sent.append(phone)
        return True, "pending"

    monkeypatch.setattr(sms_mod, "sms_enabled", lambda: True)
    monkeypatch.setattr(sms_mod, "send_verification", send)
    monkeypatch.setattr(settings, "demo_otp", False)             # as in production: no demo code to fall back on
    cap(monkeypatch, sms_max_per_day=2)
    for i in range(5):
        assert start(client, india(750 + i), host=f"192.0.2.{i + 1}").status_code == 502
    failing["on"] = False
    assert start(client, india(760), host="192.0.2.90").status_code == 200
    assert start(client, india(761), host="192.0.2.91").status_code == 200
    assert start(client, india(762), host="192.0.2.92").status_code == 429
    assert len(sent) == 2


def test_people_who_already_have_an_account_keep_a_reserve(client, twilio, monkeypatch):
    """The price of a global budget: whoever fills it switches sign-in codes off for everybody. A fifth of every
    budget is kept for numbers that already have a Hey account, which a number-rotating attacker cannot use."""
    from test_two_phones import sign_in

    member = india(770)
    monkeypatch.setattr(sms_mod, "sms_enabled", lambda: False)   # make the account the ordinary (demo) way
    sign_in(client, member, "N5a8 Member", "n5a8_member_770")
    monkeypatch.setattr(sms_mod, "sms_enabled", lambda: True)

    cap(monkeypatch, sms_max_per_hour=10)
    codes = [start(client, india(780 + i), host=f"192.0.2.{i + 1}").status_code for i in range(12)]
    assert codes.count(200) == 8, codes                          # strangers' numbers: 80% of 10
    assert start(client, member, host="192.0.2.99").status_code == 200
    assert start(client, india(795), host="192.0.2.98").status_code == 429


# ---- N5-A8-4: number ranges (SMS pumping collects on a block of consecutive numbers) ------------------------------------

def test_one_block_of_numbers_is_capped(client, twilio, monkeypatch):
    """30 consecutive numbers, a different address each time. Before: 30 SMS into one block of 1,000."""
    cap(monkeypatch, sms_max_per_prefix_hour=4)
    codes = [start(client, india(800, i), host=f"192.0.2.{i + 1}").status_code for i in range(30)]
    assert len(twilio) == 4, bill(twilio)
    assert set(codes[4:]) == {429}, codes
    assert "numbers" in sentence(start(client, india(800, 99), host="192.0.2.200")).lower()
    assert start(client, india(801, 0), host="192.0.2.201").status_code == 200   # the next block is unaffected


def test_one_number_is_capped_per_day(client, twilio, monkeypatch):
    """5 an hour per number (v8.0) is still 120 texts a day to one person, about 1,320 rupees a day per number."""
    cap(monkeypatch, sms_max_per_number_day=7)
    phone = india(810)
    for hour in range(4):
        phone_code_limit.hits.clear()                            # an hour later
        for i in range(5):
            auth_limit.hits.clear()
            start(client, phone, host=f"192.0.2.{hour * 10 + i + 1}")
    assert len(twilio) == 7, bill(twilio)


# ---- N5-A8-5: countries -----------------------------------------------------------------------------------------------

def test_only_listed_countries_get_an_sms(client, twilio, monkeypatch):
    """SMS_COUNTRIES is the allow-list. Before: any of ~200 dial codes was texted, whatever it costs."""
    cap(monkeypatch, sms_countries="+91")
    r = start(client, "+232000000001", host="192.0.2.1")         # Sierra Leone; a number that cannot exist
    assert r.status_code == 403, r.text
    assert "country" in sentence(r).lower()
    assert start(client, "+12025550101", host="192.0.2.2").status_code == 403
    assert start(client, india(820), host="192.0.2.3").status_code == 200
    assert twilio == [india(820)], bill(twilio)


def test_the_allow_list_takes_country_codes_and_dial_codes(client, twilio, monkeypatch):
    cap(monkeypatch, sms_countries="in, GB ,+1202")
    assert start(client, india(821), host="192.0.2.1").status_code == 200
    assert start(client, "+447700900101", host="192.0.2.2").status_code == 200    # Ofcom's drama range
    assert start(client, "+12025550102", host="192.0.2.3").status_code == 200     # +1202 only ...
    assert start(client, "+14735550103", host="192.0.2.4").status_code == 403     # ... not the rest of +1
    assert start(client, "+33199000001", host="192.0.2.5").status_code == 403
    assert len(twilio) == 3


def test_blocked_prefixes_win_over_the_allow_list(client, twilio, monkeypatch):
    """+1 is the United States and Canada, and also two dozen Caribbean destinations that cost far more."""
    cap(monkeypatch, sms_countries="+1", sms_blocked_prefixes="+1473, 1876")
    assert start(client, "+12025550104", host="192.0.2.1").status_code == 200
    assert start(client, "+14735550105", host="192.0.2.2").status_code == 403
    assert start(client, "+18765550106", host="192.0.2.3").status_code == 403
    assert len(twilio) == 1


def test_a_refused_country_costs_nothing_and_counts_nothing(client, twilio, monkeypatch):
    cap(monkeypatch, sms_countries="+91", sms_max_per_ip_hour=1, sms_max_per_hour=1)
    for i in range(5):
        assert start(client, f"+2320000000{i:02d}", host="192.0.2.9").status_code == 403
    assert start(client, india(822), host="192.0.2.9").status_code == 200
    assert len(twilio) == 1


def test_one_country_cannot_take_the_whole_budget(client, twilio, monkeypatch):
    """With no allow-list (the default), a pumping run into one country stops at that country's cap and the rest
    of the world can still sign in."""
    cap(monkeypatch, sms_max_per_country_hour=3)
    codes = [start(client, f"+2320000001{i:02d}", host=f"192.0.2.{i + 1}").status_code for i in range(8)]
    assert codes == [200] * 3 + [429] * 5, codes
    assert start(client, india(830), host="192.0.2.50").status_code == 200
    assert len(twilio) == 4, bill(twilio)


# ---- what must NOT change ---------------------------------------------------------------------------------------------

def test_review_accounts_are_never_counted(client, twilio, monkeypatch):
    monkeypatch.setattr(settings, "review_phone", "+10000000001")
    monkeypatch.setattr(settings, "review_code", "424242")
    cap(monkeypatch, sms_max_per_ip_hour=1, sms_max_per_minute=1, sms_countries="+91")
    for _ in range(6):
        assert start(client, "+10000000001", host="192.0.2.1").status_code == 200
    assert twilio == []
    assert start(client, india(840), host="192.0.2.1").status_code == 200


def test_demo_codes_cost_nothing_and_are_not_capped(client, monkeypatch):
    """Without Twilio no money is spent, and the whole suite signs in from one address ("testclient")."""
    cap(monkeypatch, sms_max_per_ip_hour=1, sms_max_per_minute=1, sms_max_per_prefix_hour=1, sms_countries="+1")
    for i in range(4):
        r = start(client, india(850, i))
        assert r.status_code == 200 and r.json()["demo_code"], r.text


def test_a_login_for_a_number_with_no_account_costs_nothing(client, twilio, monkeypatch):
    cap(monkeypatch, sms_max_per_minute=1)
    for i in range(3):
        assert start(client, india(860 + i), host="192.0.2.1", intent="login").status_code == 404
    assert twilio == []
    assert start(client, india(865), host="192.0.2.2").status_code == 200


def test_the_ledger_holds_no_number_and_no_address(client, twilio, monkeypatch):
    """Hey keeps no access log on purpose. The budget needs a time, a dial code and "had an account": nothing else."""
    from app import smsguard

    cap(monkeypatch, sms_max_per_day=50)
    assert start(client, india(870), host="192.0.2.33").status_code == 200
    assert set(smsguard.SmsSend.__table__.columns.keys()) == {"id", "at", "dial", "known"}
    rows = client.portal.call(_ledger_rows)
    assert [(r.dial, r.known) for r in rows] == [("+91", False)]


# ---- the defaults a server starts with --------------------------------------------------------------------------------

def test_defaults_bound_the_bill(monkeypatch):
    """What a server with no SMS_... line in its .env allows. The numbers are the ones docs/RUNBOOK.md states."""
    from app.config import Settings

    for name in CAPS:
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.setenv("SECRET_KEY", "test-secret-key-for-unit-tests-only-0123456789")
    s = Settings()
    assert (s.sms_max_per_ip_hour, s.sms_max_per_ip_day, s.sms_max_per_net_hour) == (20, 60, 40)
    assert (s.sms_max_per_number_day, s.sms_max_per_prefix_hour) == (10, 10)
    assert (s.sms_max_per_country_hour, s.sms_max_per_country_day) == (100, 500)
    assert (s.sms_max_per_minute, s.sms_max_per_hour, s.sms_max_per_day) == (20, 200, 1000)
    worst_day = s.sms_max_per_day * RUPEES_PER_SMS
    assert worst_day == 11_000, "the worst day a stranger can cause, in rupees, at the default caps"
    assert s.sms_max_per_ip_day * RUPEES_PER_SMS == 660, "the worst day from ONE address"


def test_a_cap_cannot_be_set_to_nonsense(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("SECRET_KEY", "test-secret-key-for-unit-tests-only-0123456789")
    monkeypatch.setenv("SMS_MAX_PER_DAY", "-5")
    monkeypatch.setenv("SMS_MAX_PER_HOUR", "lots")
    s = Settings()
    assert s.sms_max_per_day == 1000 and s.sms_max_per_hour == 200, "a typo must not switch a cap off"
