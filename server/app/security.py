import hashlib
import ipaddress
import secrets
import time
import unicodedata
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import timedelta

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .db import as_utc, get_session, utcnow
from .models import Device, User

_bearer = HTTPBearer(auto_error=False)

SUSPENDED = "This account has been suspended."  # v5.2: every authed request of a banned account, and sign-in
LAST_SEEN_EVERY = timedelta(minutes=1)  # v8.0: see auth_from_token


@dataclass
class Auth:
    """Who is calling: the user, and the device the token belongs to (None for a phone token from before v5 —
    such a token works for everything except sending messages)."""

    user: User
    device: Device | None

    @property
    def device_id(self) -> str | None:
        return self.device.id if self.device else None


# Night 3 (N3-15): countries whose numbers, written internationally, never start with 0 after the country code — the
# 0 is a trunk prefix dialled only at home. "+91 09876543210" was a DIFFERENT account from "+91 9876543210", for the
# same SIM: a suspended number signed up again with one extra 0, a blocked person came back, and the per-number
# code and guess limits counted each spelling apart. Deliberately a short, certain list: in Italy (+39), Côte
# d'Ivoire (+225) and a few others the 0 is part of the number and must stay.
_TRUNK_ZERO = ("20", "27", "33", "44", "49", "52", "55", "61", "62", "63", "64", "65", "66", "81", "82", "84",
               "86", "90", "91", "92", "94", "234", "254", "880", "966", "971", "977")


def normalise_phone(raw: str) -> str:
    """'+91 98765 43210' -> '+919876543210'. Raises 400 if it doesn't look like a phone number.
    A trunk 0 after the country code is dropped where it is never part of the number (N3-15): '+91 098…' -> '+9198…'."""
    # Night 5 (N5-A1-2): digits of any script become 0-9. `\D` is Unicode-aware, so "+٩١٩٨…" (Arabic-Indic, also
    # Devanagari, full-width …) used to stay as typed: a different limiter key and a different account for one SIM.
    digits = "".join(str(unicodedata.decimal(ch)) for ch in (raw or "") if ch.isdecimal())
    for code in sorted(_TRUNK_ZERO, key=len, reverse=True):
        if digits.startswith(code) and digits[len(code):len(code) + 1] == "0":
            digits = code + digits[len(code):].lstrip("0")
            break
    if not 8 <= len(digits) <= 15:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enter a valid phone number with its country code.")
    return "+" + digits


def new_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


NO_PHONE = -1  # `pv` of a device-less token issued while the account had no registered phone
# Night 3 (N2-V2's second half, still open): a device-less token exists only to carry the app from /auth/verify to
# POST /api/keys/device, which both apps call straight away (and again on every start until it succeeds). It used to
# last TOKEN_DAYS (30) with full API access, so a code read off a lock screen gave a month of contacts, groups and
# profile — and the identity takeover — for as long as the owner's phone never re-registered. A day is ample.
DEVICELESS_LIFE = timedelta(hours=24)


def create_token(user: User, device=None, *, phone_version: int = NO_PHONE) -> str:
    """Phone token, or a linked-device token (carries the device id and its own version so it can be revoked alone).

    N2-H1 (docs/SECURITY-AUDIT.md, Night 2): a device-less token — what /auth/verify returns, before the app registers
    its keys — carries `pv`, the phone device's token_version at the time (NO_PHONE if there was none). Registering a
    new identity key bumps that version, so every device-less token issued before it stops working."""
    life = timedelta(days=settings.token_days) if device is not None else DEVICELESS_LIFE
    payload = {"sub": user.id, "ver": user.token_version, "exp": utcnow() + life}
    if device is not None:
        payload["dev"] = device.id
        payload["dver"] = device.token_version
    else:
        payload["pv"] = phone_version
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


async def phone_version(session: AsyncSession, user_id: str) -> int:
    """The `pv` a device-less token issued now carries (see create_token). The phone's device id is the user's id."""
    phone = await session.get(Device, user_id)
    return phone.token_version if phone is not None else NO_PHONE


def _deviceless_ok(payload: dict, current: int) -> bool:
    pv = payload.get("pv")
    if pv is None:
        # Issued before night 2 (no `pv`): good only while the account has no phone yet (N2-V2). An app past
        # onboarding uses a device token, so this costs a real person at most one more sign-in.
        return current == NO_PHONE
    return pv == current


async def auth_from_token(token: str, session: AsyncSession) -> Auth | None:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    if not isinstance(payload.get("sub"), str):
        return None  # something else of ours, signed with the same key (e.g. a 7.3 recovery token): not a sign-in
    user = await session.get(User, payload["sub"])
    if not user or user.token_version != payload.get("ver"):
        return None
    dev_id = payload.get("dev")
    device = None
    if not dev_id and not _deviceless_ok(payload, await phone_version(session, user.id)):
        return None
    if dev_id:
        device = await session.get(Device, dev_id)
        if not device or device.revoked_at is not None or device.user_id != user.id or device.token_version != payload.get("dver"):
            return None
        # v8.0: at most once a minute, and committed on its own. Before, every request set this: on a read-only
        # request nothing committed it, so it was never even saved — but autoflush still sent the UPDATE, which
        # held a row lock on the device for the whole request and made one phone's parallel requests queue behind
        # each other. Now a request inside the minute leaves the row alone, and a due write is a tiny transaction
        # of its own whose lock is gone before the endpoint starts.
        now = utcnow()
        seen = as_utc(device.last_seen)
        if seen is None or now - seen >= LAST_SEEN_EVERY:
            device.last_seen = now
            await session.commit()
    return Auth(user=user, device=device)


async def user_from_token(token: str, session: AsyncSession) -> User | None:
    auth = await auth_from_token(token, session)
    return auth.user if auth else None


async def current_auth(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    session: AsyncSession = Depends(get_session),
) -> Auth:
    if not creds:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue.")
    auth = await auth_from_token(creds.credentials, session)
    if not auth:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has ended. Sign in again.")
    if auth.user.banned_at is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, SUSPENDED)
    return auth


async def current_user(auth: Auth = Depends(current_auth)) -> User:
    return auth.user


async def current_device(auth: Auth = Depends(current_auth)) -> Device | None:
    """The device this token belongs to (None for a pre-v5 phone token)."""
    return auth.device


async def sending_device(auth: Auth = Depends(current_auth)) -> Device:
    """The device that may send messages: it must carry keys and a cert from the account identity (PROTOCOL.md
    §5.2, §5.4). Checked as a dependency so an old client gets this 400 before its body shape is rejected."""
    d = auth.device
    if d is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Update Hey to keep messaging.")
    if not (d.active and d.has_keys and d.cert):
        if d.kind == "phone":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Update Hey to keep messaging.")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This device isn't certified for encrypted messaging yet. Link it again from your phone.")
    return d


class _Window:
    """A sliding-window counter per key, in memory (one server process).

    v8.0: idle keys are forgotten. Before, every key ever seen — an IP address, an account, a phone number — kept
    its entry for the life of the process, so months of uptime (or an attacker cycling addresses) grew the dict
    without bound. Every PRUNE_EVERY seconds, a call sweeps out keys whose newest hit has left the window; a key
    still inside its window is never dropped, so forgetting can never reset a limit early."""

    PRUNE_EVERY = 60.0

    def __init__(self, limit: int, window_seconds: int, message: str, name: str | None = None) -> None:
        self.limit = limit
        self.window = window_seconds
        self.message = message
        # Night 3 (DO2 request 1): the limiter's name in the shared counter (app/scale). Stable across processes;
        # every limiter below passes its own, so two with the same numbers never share a count.
        self.name = name or hashlib.sha1(f"{limit}/{window_seconds}/{message}".encode()).hexdigest()[:10]
        self.hits: dict[str, deque] = defaultdict(deque)
        self._pruned = time.monotonic()

    def _prune(self, now: float) -> None:
        if now - self._pruned < self.PRUNE_EVERY:
            return
        self._pruned = now
        for key in [k for k, q in self.hits.items() if not q or now - q[-1] > self.window]:
            del self.hits[key]

    def _hit(self, key: str) -> None:
        now = time.monotonic()
        self._prune(now)
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, self.message)
        q.append(now)

    async def _ahit(self, key: str) -> None:
        """Night 3 (DO2 request 1): with several workers (HEY_REPLICAS > 1, REDIS_URL set) every worker counts in one
        shared window, so a limit is not N times as generous with N workers. One process, or the shared store
        unreachable: counted here, exactly as before (app/scale.shared_hit answers None)."""
        from . import scale  # noqa: PLC0415  (app.scale imports nothing from here; kept lazy all the same)

        shared = await scale.shared_hit(f"{self.name}:{key}", self.limit, self.window)
        if shared is None:
            self._hit(key)
            return
        if not shared:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, self.message)


def client_key(host: str | None) -> str:
    """The "address" a per-address limit counts. Night 3 (N3-8): an IPv6 client is its /64 — the block every home
    and mobile connection is given, and can pick any address from (2^64 of them), so counting single IPv6 addresses
    let one person past every per-address limit by changing the last bits. An IPv4-mapped IPv6 address
    (::ffff:a.b.c.d) is that IPv4 address. Anything that isn't an IP address (a test client's name) is used as is."""
    if not host:
        return "unknown"
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return host
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return str(ip.ipv4_mapped)
        return str(ipaddress.IPv6Network((ip, 64), strict=False))
    return str(ip)


class RateLimiter(_Window):
    """Per IP address and path, for sign-in and the other endpoints that work without an account."""

    def __init__(self, limit: int, window_seconds: int,
                 message: str = "Too many attempts. Wait a few minutes and try again.", name: str | None = None) -> None:
        super().__init__(limit, window_seconds, message, name)

    @staticmethod
    def key_for(request: Request) -> str:
        return f"{request.url.path}:{client_key(request.client.host if request.client else None)}"

    async def __call__(self, request: Request) -> None:
        """A FastAPI dependency (`Depends(auth_limit)`), or `await login_limit(request)`."""
        await self._ahit(self.key_for(request))


auth_limit = RateLimiter(limit=20, window_seconds=300, name="auth")


class UserRateLimiter(_Window):
    """Per key — an account id, or a phone number — `limit` calls per `window_seconds` (v5.2 reports and since)."""

    def __init__(self, limit: int, window_seconds: int, message: str = "You've sent a lot of reports. Try again later.",
                 name: str | None = None) -> None:
        super().__init__(limit, window_seconds, message, name)

    def check(self, key: str) -> None:
        """This process only. Every call site in the app uses `acheck`; this stays for tools and old tests."""
        self._hit(key)

    async def acheck(self, key: str) -> None:
        await self._ahit(key)


report_limit = UserRateLimiter(limit=10, window_seconds=3600, name="report")
# v8.0: sign-in codes, keyed on the PHONE NUMBER. `auth_limit` above is per IP address, and an attacker with a handful
# of addresses could send one person paid SMS codes without end (a bill for the owner, harassment for the victim).
# 5 an hour is what a person who mistyped or lost signal needs; Twilio Verify's own default is 5 per 10 minutes.
# Review accounts are exempt (they send no SMS). Known trade-off, as in every app that does this: someone who
# triggers 5 codes for YOUR number delays your next code by up to an hour — but cannot sign in as you.
phone_code_limit = UserRateLimiter(limit=5, window_seconds=3600,
                                   message="Too many codes have been asked for this number. Wait an hour and try again.",
                                   name="phone_code")
# Guesses per number, whoever holds the code. Twilio bounds attempts per verification, but every /auth/start makes a
# new verification, so without this the number of guesses was bounded only by the code-request limit above.
phone_verify_limit = UserRateLimiter(limit=10, window_seconds=900,
                                     message="Too many tries for this number. Wait 15 minutes, then ask for a new code.",
                                     name="phone_verify")
# v7.3 D: identity recovery deletes an account. Few people ever do it, and nobody needs to try it ten times an hour;
# a wrong or stale token costs an attempt, so a stolen token cannot be ground against a changing account.
recover_limit = UserRateLimiter(limit=5, window_seconds=3600, message="Too many attempts. Try again later.", name="recover")
