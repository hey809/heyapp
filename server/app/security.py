import re
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import timedelta

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .db import get_session, utcnow
from .models import Device, User

_bearer = HTTPBearer(auto_error=False)

SUSPENDED = "This account has been suspended."  # v5.2: every authed request of a banned account, and sign-in


@dataclass
class Auth:
    """Who is calling: the user, and the device the token belongs to (None for a phone token from before v5 —
    such a token works for everything except sending messages)."""

    user: User
    device: Device | None

    @property
    def device_id(self) -> str | None:
        return self.device.id if self.device else None


def normalise_phone(raw: str) -> str:
    """'+91 98765 43210' -> '+919876543210'. Raises 400 if it doesn't look like a phone number."""
    digits = re.sub(r"\D", "", raw or "")
    if not 8 <= len(digits) <= 15:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enter a valid phone number with its country code.")
    return "+" + digits


def new_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def create_token(user: User, device=None) -> str:
    """Phone token, or a linked-device token (carries the device id and its own version so it can be revoked alone)."""
    payload = {"sub": user.id, "ver": user.token_version, "exp": utcnow() + timedelta(days=settings.token_days)}
    if device is not None:
        payload["dev"] = device.id
        payload["dver"] = device.token_version
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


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
    if dev_id:
        device = await session.get(Device, dev_id)
        if not device or device.revoked_at is not None or device.user_id != user.id or device.token_version != payload.get("dver"):
            return None
        device.last_seen = utcnow()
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


class RateLimiter:
    """Small in-memory limiter for sign-in and invite endpoints (one server process)."""

    def __init__(self, limit: int, window_seconds: int) -> None:
        self.limit = limit
        self.window = window_seconds
        self.hits: dict[str, deque] = defaultdict(deque)

    def __call__(self, request: Request) -> None:
        key = f"{request.url.path}:{request.client.host if request.client else 'unknown'}"
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Wait a few minutes and try again.")
        q.append(now)


auth_limit = RateLimiter(limit=20, window_seconds=300)


class UserRateLimiter:
    """Per-user in-memory limiter (v5.2 reports): `limit` calls per `window_seconds` for each user id."""

    def __init__(self, limit: int, window_seconds: int, message: str = "You've sent a lot of reports. Try again later.") -> None:
        self.limit = limit
        self.window = window_seconds
        self.message = message
        self.hits: dict[str, deque] = defaultdict(deque)

    def check(self, user_id: str) -> None:
        now = time.monotonic()
        q = self.hits[user_id]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, self.message)
        q.append(now)


report_limit = UserRateLimiter(limit=10, window_seconds=3600)
# v7.3 D: identity recovery deletes an account. Few people ever do it, and nobody needs to try it ten times an hour;
# a wrong or stale token costs an attempt, so a stolen token cannot be ground against a changing account.
recover_limit = UserRateLimiter(limit=5, window_seconds=3600, message="Too many attempts. Try again later.")
