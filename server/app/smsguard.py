"""Night 5 (A8, N5-A8-1 .. N5-A8-6): the SMS bill.

Every sign-in code is a paid SMS through Twilio Verify (about 11 rupees), and POST /api/auth/start needs no account.
Before tonight its only brakes were 20 requests per 5 minutes per address and 5 codes an hour per number. One address
with a new number each time: 240 SMS an hour. A new address each time (a botnet, a proxy pool, or the 65,536 /64s of
one free IPv6 /48 tunnel): no limit at all. And any of 200 countries, including the number ranges that SMS-pumping
fraud collects on. These are the caps, narrowest first. All are settings (app/config.py), 0 switches one off:

  what is counted                         setting                              default   kept in
  a country that is not allowed           SMS_COUNTRIES, SMS_BLOCKED_PREFIXES  all       (nothing)
  one address (IPv6: its /64)             SMS_MAX_PER_IP_HOUR / _DAY           20 / 60   memory
  one IPv6 /48                            SMS_MAX_PER_NET_HOUR                 40        memory
  one number, per hour                    (security.phone_code_limit, v8.0)    5         memory
  one number, per day                     SMS_MAX_PER_NUMBER_DAY               10        memory
  one block of 1,000 consecutive numbers  SMS_MAX_PER_PREFIX_HOUR              10        memory
  one country (dial code)                 SMS_MAX_PER_COUNTRY_HOUR / _DAY      100 / 500 database
  the whole server                        SMS_MAX_PER_MINUTE / _HOUR / _DAY    20 / 200 / 1000  database

Only real sends are counted: a demo code or a review account costs nothing and never comes here.

The last two rows are the ones that bound the bill whatever the attacker rotates, so they are counted in the
database (table `sms_sends`: a time, a dial code, and whether the number already had an account; no number and no
address, Hey keeps no access log). A restart, a crash somebody provoked or a second worker process therefore does
not hand out a fresh allowance, which every in-memory limiter does. "memory" rows are the ordinary limiters of
app/security.py (shared through Redis when REDIS_URL is set).

The price of a global budget is that whoever fills it switches sign-in codes off for everyone. Two things soften
that: a fifth of each global budget is kept for numbers that already have a Hey account (RESERVED), which an
attacker rotating numbers cannot use; and a request that is refused counts against nothing but its own address, so
real people retrying do not lock their own number.

Used by app/routers/auth.py `start`, in this order:
    await smsguard.check(request, phone, session)   # country, budgets (looked at, not taken), the address
    await phone_code_limit.acheck(phone)            # v8.0: 5 an hour per number
    ticket = await smsguard.book(phone, session)    # the number's day, its block, then a place in the budgets
    ... send ...                                    # Twilio refused: await smsguard.refund(session, ticket)
"""

from __future__ import annotations

import asyncio
import functools
import ipaddress
import logging
import re
import time
import weakref
from datetime import datetime, timedelta

from fastapi import HTTPException, Request, status
from sqlalchemy import Boolean, DateTime, String, and_, case, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from .config import settings
from .countries import COUNTRIES, dial_code
from .db import Base, utcnow
from .models import User, new_id
from .security import UserRateLimiter, client_key

log = logging.getLogger("hey.smsguard")

HOUR, DAY = 3600, 86400
RESERVED = 5  # one part in five of each global budget is for numbers that already have an account

NOT_HERE = "Hey can't send sign-in codes to numbers in this country yet."
BUSY = "Hey is sending a lot of sign-in codes right now. Try again in a few minutes."
BUSY_DAY = "Hey has sent as many sign-in codes as it can for now. Try again in a few hours."
NETWORK = ("Too many codes have been asked for from your network. Try again in an hour, or switch between Wi-Fi "
           "and mobile data.")
NETWORK_DAY = ("Too many codes have been asked for from your network today. Try again tomorrow, or switch between "
               "Wi-Fi and mobile data.")
NUMBER_DAY = "Too many codes have been asked for this number today. Try again tomorrow."
PREFIX = "Too many codes are being asked for numbers close to this one. Wait an hour and try again."


class SmsSend(Base):
    """One paid SMS that was asked of Twilio. Deliberately nothing that identifies a person or a device."""

    __tablename__ = "sms_sends"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    dial: Mapped[str] = mapped_column(String(8), default="")  # "+91"
    known: Mapped[bool] = mapped_column(Boolean, default=False)  # the number already had a Hey account


# The limit of each is read from the settings at every call (tests and .env change them), so the 1 is a placeholder.
per_ip_hour = UserRateLimiter(1, HOUR, NETWORK, name="sms_ip_h")
per_ip_day = UserRateLimiter(1, DAY, NETWORK_DAY, name="sms_ip_d")
per_net_hour = UserRateLimiter(1, HOUR, NETWORK, name="sms_net_h")
per_number_day = UserRateLimiter(1, DAY, NUMBER_DAY, name="sms_num_d")
per_prefix_hour = UserRateLimiter(1, HOUR, PREFIX, name="sms_pfx_h")
_WINDOWS = (per_ip_hour, per_ip_day, per_net_hour, per_number_day, per_prefix_hour)

# For /metrics and the log: how many sends were booked, and how many requests each cap refused, since start.
booked = 0
refused: dict[str, int] = {}
_warned: dict[str, float] = {}
_last_prune = 0.0


def reset() -> None:
    """Forget everything held in memory (what a restart does). The database ledger is not touched. For tests."""
    global booked, _last_prune
    for w in _WINDOWS:
        w.hits.clear()
    refused.clear()
    _warned.clear()
    booked = 0
    _last_prune = 0.0


# ---- countries ---------------------------------------------------------------------------------------------------------

_ISO = {c["code"].upper(): c["dial_code"] for c in COUNTRIES}
_NAMES = {c["name"].lower(): c["dial_code"] for c in COUNTRIES}


@functools.lru_cache(maxsize=16)
def parse_prefixes(raw: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """"IN, +971, United Kingdom, +1202" -> (("91", "971", "44", "1202"), ()). The second tuple is what could not
    be read, for app/readiness.py to show. An entry is a country code (IN), a country name, or a number prefix."""
    good: list[str] = []
    bad: list[str] = []
    for item in re.split(r"[,;]", raw or ""):
        item = item.strip()
        if not item:
            continue
        digits = re.sub(r"[\s+()\-]", "", item)
        if digits.isdigit():
            good.append(digits)
        elif item.upper() in _ISO:
            good.append(_ISO[item.upper()].lstrip("+"))
        elif item.lower() in _NAMES:
            good.append(_NAMES[item.lower()].lstrip("+"))
        else:
            bad.append(item)
    return tuple(dict.fromkeys(good)), tuple(bad)


def country_allowed(phone: str) -> bool:
    digits = re.sub(r"\D", "", phone or "")
    blocked, _ = parse_prefixes(settings.sms_blocked_prefixes)
    if any(digits.startswith(p) for p in blocked):
        return False
    if not settings.sms_countries.strip():
        return True
    allowed, _ = parse_prefixes(settings.sms_countries)
    # A list that was written but holds nothing readable allows nobody: a typo must not open every country.
    return any(digits.startswith(p) for p in allowed)


# ---- addresses and number blocks ---------------------------------------------------------------------------------------

def net_key(host: str | None) -> str | None:
    """The /48 an IPv6 client sits in, or None. Night 3 counted an IPv6 client as its /64, which is what one home
    or phone gets. But providers hand out /56s and /48s, and a free tunnel broker gives anyone a /48: 65,536 /64s,
    each of which was a new "address" with a full allowance. IPv4 is left per address: one /24 is often a carrier's
    NAT pool with thousands of unrelated people behind it."""
    try:
        ip = ipaddress.ip_address((host or "").strip().strip("[]"))
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is None:
        return str(ipaddress.IPv6Network((int(ip), 48), strict=False))
    return None


def block_of(phone: str) -> str:
    """The 1,000 consecutive numbers this one is in: "+919876543210" -> "+919876543". SMS pumping is paid per
    message that reaches a range the fraudster shares revenue on, so it walks blocks of consecutive numbers."""
    return phone[:-3]


# ---- refusing ----------------------------------------------------------------------------------------------------------

def _refuse(cap: str, message: str, retry_after: int, code: int = status.HTTP_429_TOO_MANY_REQUESTS,
            limit: int | None = None) -> HTTPException:
    refused[cap] = refused.get(cap, 0) + 1
    if limit is not None:
        # A server-wide or country budget is full: that is either growth or an attack, and the owner must hear of
        # it. Once every five minutes per budget, not once per refused request.
        now = time.monotonic()
        if now - _warned.get(cap, -1e9) > 300:
            _warned[cap] = now
            log.error("SMS budget reached: %s (limit %d). Sign-in codes are being refused until it frees. Real growth: "
                      "raise the limit in .env. Not growth: someone is running up the SMS bill, see docs/RUNBOOK.md "
                      "\"The SMS bill\".", cap, limit)
    headers = {"Retry-After": str(retry_after)} if retry_after else None
    return HTTPException(code, message, headers=headers)


async def _hit(window: UserRateLimiter, limit: int, key: str | None, retry_after: int) -> None:
    if limit <= 0 or not key:
        return
    window.limit = limit
    try:
        await window.acheck(key)
    except HTTPException:
        raise _refuse(window.name, window.message, retry_after) from None


# ---- the ledger --------------------------------------------------------------------------------------------------------

def _budget(limit: int, known: bool) -> int:
    """How much of a global budget this number may use: all of it for a number with an account, four fifths for
    any other (so the last fifth cannot be taken by someone rotating numbers)."""
    return limit if known else limit - limit // RESERVED


async def _over(session: AsyncSession, dial: str, known: bool) -> HTTPException | None:
    """Looks at the ledger; takes nothing. The refusal for the first budget that is full, or None."""
    s = settings
    if not any((s.sms_max_per_minute, s.sms_max_per_hour, s.sms_max_per_day, s.sms_max_per_country_hour,
                s.sms_max_per_country_day)):
        return None
    now = utcnow()
    hour, minute = now - timedelta(hours=1), now - timedelta(minutes=1)
    mine = SmsSend.known.is_(False)  # what counts against a stranger's share

    def n(*conds):
        return func.coalesce(func.sum(case((and_(*conds), 1), else_=0)), 0)

    row = (await session.execute(select(
        func.count(), n(SmsSend.at > hour), n(SmsSend.at > minute),
        n(mine), n(mine, SmsSend.at > hour), n(mine, SmsSend.at > minute),
        n(SmsSend.dial == dial), n(SmsSend.dial == dial, SmsSend.at > hour),
    ).where(SmsSend.at > now - timedelta(days=1)))).one()
    day_all, hour_all, minute_all, day_new, hour_new, minute_new, day_cc, hour_cc = (int(v or 0) for v in row)

    for cap, limit, used_all, used_new, message, retry in (
        ("global per minute", s.sms_max_per_minute, minute_all, minute_new, BUSY, 60),
        ("global per hour", s.sms_max_per_hour, hour_all, hour_new, BUSY, 600),
        ("global per day", s.sms_max_per_day, day_all, day_new, BUSY_DAY, 3600),
    ):
        if limit > 0 and (used_all >= limit or (not known and used_new >= _budget(limit, False))):
            return _refuse(cap, message, retry, limit=limit)
    for cap, limit, used, message, retry in (
        (f"country {dial} per hour", s.sms_max_per_country_hour, hour_cc, BUSY, 600),
        (f"country {dial} per day", s.sms_max_per_country_day, day_cc, BUSY_DAY, 3600),
    ):
        if limit > 0 and used >= limit:
            return _refuse(cap, message, retry, limit=limit)
    return None


async def _known(session: AsyncSession, phone: str) -> bool:
    return (await session.execute(select(User.id).where(User.phone == phone))).scalar_one_or_none() is not None


_locks: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock]" = weakref.WeakKeyDictionary()


def _book_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _locks.get(loop)
    if lock is None:
        lock = _locks[loop] = asyncio.Lock()
    return lock


async def _prune(session: AsyncSession) -> None:
    """Rows older than two days are of no use to any cap. At most once every ten minutes, with the next booking."""
    global _last_prune
    now = time.monotonic()
    if now - _last_prune < 600:
        return
    _last_prune = now
    await session.execute(delete(SmsSend).where(SmsSend.at < utcnow() - timedelta(days=2)))


# ---- what the sign-in route calls --------------------------------------------------------------------------------------

async def check(request: Request, phone: str, session: AsyncSession) -> None:
    """Before anything is counted against the number: is its country allowed, is there room in the budgets (looked
    at only), and has this address had its share? Raises 403 / 429 with a sentence."""
    if not country_allowed(phone):
        raise _refuse("country not allowed", NOT_HERE, 0, status.HTTP_403_FORBIDDEN)
    full = await _over(session, dial_code(phone) or "", await _known(session, phone))
    if full is not None:
        raise full
    host = request.client.host if request.client else None
    key = client_key(host)
    await _hit(per_ip_hour, settings.sms_max_per_ip_hour, key, HOUR)
    await _hit(per_ip_day, settings.sms_max_per_ip_day, key, HOUR)
    await _hit(per_net_hour, settings.sms_max_per_net_hour, net_key(host), HOUR)


async def book(phone: str, session: AsyncSession) -> str:
    """Takes this number's place for the day and in its block, then a place in the country and global budgets
    (counted again under a lock, so requests arriving together cannot all take the last place). Returns the ticket
    to hand to `refund` if Twilio then refuses the send. Raises 429 with a sentence."""
    global booked
    await _hit(per_number_day, settings.sms_max_per_number_day, phone, HOUR)
    await _hit(per_prefix_hour, settings.sms_max_per_prefix_hour, block_of(phone), HOUR)
    dial, known = dial_code(phone) or "", await _known(session, phone)
    async with _book_lock():
        full = await _over(session, dial, known)
        if full is not None:
            raise full
        await _prune(session)
        row = SmsSend(id=new_id(), at=utcnow(), dial=dial[:8], known=known)
        session.add(row)
        await session.commit()
    booked += 1
    return row.id


async def refund(session: AsyncSession, ticket: str | None) -> None:
    """Twilio refused the send, so nothing was paid: give the place in the budgets back. (The address, the number
    and its block stay counted: they did ask.)"""
    global booked
    if not ticket:
        return
    await session.execute(delete(SmsSend).where(SmsSend.id == ticket))
    await session.commit()
    booked = max(0, booked - 1)


def describe() -> dict:
    """The caps in force, for app/readiness.py and the runbook's arithmetic."""
    s = settings
    allowed, bad = parse_prefixes(s.sms_countries)
    blocked, bad_blocked = parse_prefixes(s.sms_blocked_prefixes)
    return {
        "countries": ["+" + p for p in allowed], "unreadable": list(bad + bad_blocked),
        "blocked": ["+" + p for p in blocked], "all_countries": not s.sms_countries.strip(),
        "per_ip_hour": s.sms_max_per_ip_hour, "per_ip_day": s.sms_max_per_ip_day, "per_net_hour": s.sms_max_per_net_hour,
        "per_number_day": s.sms_max_per_number_day, "per_prefix_hour": s.sms_max_per_prefix_hour,
        "per_country_hour": s.sms_max_per_country_hour, "per_country_day": s.sms_max_per_country_day,
        "per_minute": s.sms_max_per_minute, "per_hour": s.sms_max_per_hour, "per_day": s.sms_max_per_day,
    }
