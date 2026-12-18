"""v8.0 Firebase Cloud Messaging (HTTP v1) — Android push, alongside APNs (app/push.py).

What is pushed — never any message content, sender name or user id in a message push. Every message is
**data-only**: there is no `notification` block anywhere, so Google never builds a notification itself and the app
decides what to show. Mirrors the APNs payloads one for one:
  - a delivered 1:1 or group message →
    {"token":T,"data":{"type":"message","title":"Hey","body":"New message","thread_id":TID,"badge":"3"},
     "android":{"priority":"high","collapse_key":TID}}
    TID is the same opaque per-chat hash as the APNs `thread-id` / `apns-collapse-id`, so one chat shows one
    notification at a time and `GET /api/push/threads` maps it back. `badge` is the number of conversations with
    unread messages, as a string (every FCM data value is a string).
  - an incoming call →
    {"token":T,"data":{"type":"call","call_id":…,"from":…,"name":…,"kind":"audio"|"video"},
     "android":{"priority":"high","ttl":"0s"}}
    and, when it is cancelled, times out or is declined before anyone answers →
    {"token":T,"data":{"type":"call_end","call_id":…},"android":{"priority":"high","ttl":"0s"}}
    `ttl:"0s"` is FCM's "deliver now or not at all", the same intent as `apns-expiration: 0`.

Authentication is the ordinary service-account JWT grant: a short RS256 assertion signed with the private key from
FCM_CREDENTIALS_PATH is exchanged at the account's `token_uri` for an OAuth2 access token, which is cached for
~50 minutes (Google issues them for 60). PyJWT and httpx do all of it — both are already dependencies of the
server, so Android push adds nothing to install.

With FCM_CREDENTIALS_PATH or FCM_PROJECT_ID unset, every function here is a no-op, exactly as APNs is without a
.p8 key. Sends run as background tasks with short timeouts, after the request's own work is done, so Google can
never slow a request down or fail one.

A token Google reports as dead (`UNREGISTERED`, or `INVALID_ARGUMENT` naming the token) is cleared, like an APNs
410."""

import asyncio
import json
import logging
import time
from pathlib import Path

import httpx
import jwt

from .config import settings

log = logging.getLogger("hey.fcm")

FCM_HOST = "https://fcm.googleapis.com"
SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
DEFAULT_TOKEN_URI = "https://oauth2.googleapis.com/token"
ASSERTION_SECONDS = 3600  # Google's maximum for the grant assertion
# How long a minted access token is reused. Google tells us in `expires_in` (an hour today, but it is free to say
# less), and we drop it this many seconds EARLY: enough that a few minutes of clock drift on the server, or a token
# Google retires a little sooner than promised, cannot make us send one that is already dead. A token is reused for
# every push until then — minting one per notification would be slow and would eventually be rate-limited.
TOKEN_SKEW_SECONDS = 300
MAX_TOKEN_SECONDS = 3600
MIN_TOKEN_SECONDS = 30
TIMEOUT = httpx.Timeout(10.0, connect=5.0)
# Errors that mean "this token will never work again" (FcmError.errorCode in the response details).
DEAD_TOKEN_CODES = {"UNREGISTERED", "INVALID_ARGUMENT"}


class FCM:
    def __init__(self) -> None:
        self._access: str | None = None
        self._access_at = 0.0
        self._access_for = 0.0  # how long this token may be reused (Google's expires_in, less the skew margin)
        self._creds: tuple[str, dict] | None = None  # (path, parsed service account)
        self._client: httpx.AsyncClient | None = None
        self._lock = asyncio.Lock()  # one access token at a time, however many pushes start at once
        self.transport: httpx.AsyncBaseTransport | None = None  # tests put an httpx.MockTransport here

    # ---- configuration ----

    def configured(self) -> bool:
        return bool(settings.fcm_credentials_path and settings.fcm_project_id
                    and Path(settings.fcm_credentials_path).is_file())

    def credentials(self) -> dict:
        """The service-account JSON, read once and cached by path. Never logged, never put in a payload."""
        path = settings.fcm_credentials_path
        if self._creds is None or self._creds[0] != path:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            for key in ("client_email", "private_key"):
                if not data.get(key):
                    raise ValueError(f"FCM_CREDENTIALS_PATH is not a service-account key file: no {key}")
            self._creds = (path, data)
        return self._creds[1]

    def reset(self) -> None:
        """Forget the cached access token and credentials (settings changed, or Google rejected the token)."""
        self._access, self._access_at, self._access_for, self._creds = None, 0.0, 0.0, None

    # ---- OAuth2 ----

    def _http(self) -> httpx.AsyncClient:
        # One client for both hosts (oauth2.googleapis.com and fcm.googleapis.com); every call passes a full URL,
        # so one mock transport in tests stands in for both.
        if self._client is None or self._client.is_closed:
            extra = {"transport": self.transport} if self.transport is not None else {}
            self._client = httpx.AsyncClient(timeout=TIMEOUT, **extra)
        return self._client

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    async def access_token(self, now: float | None = None) -> str:
        now = time.time() if now is None else now
        if self._fresh(now):
            return self._access
        async with self._lock:
            # Another push may have minted one while this call waited for the lock.
            if self._fresh(now):
                return self._access
            return await self._mint(now)

    def _fresh(self, now: float) -> bool:
        return bool(self._access) and (now - self._access_at) < self._access_for

    async def _mint(self, now: float) -> str:
        creds = self.credentials()
        token_uri = creds.get("token_uri") or DEFAULT_TOKEN_URI
        assertion = jwt.encode(
            {"iss": creds["client_email"], "scope": SCOPE, "aud": token_uri,
             "iat": int(now), "exp": int(now) + ASSERTION_SECONDS},
            creds["private_key"], algorithm="RS256",
            headers={"kid": creds["private_key_id"]} if creds.get("private_key_id") else None,
        )
        r = await self._http().post(
            token_uri,
            data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion},
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        if r.status_code != 200:
            raise RuntimeError(f"FCM sign-in failed: {r.status_code}")  # no body: it can echo the assertion
        answer = r.json()
        self._access = str(answer["access_token"])
        self._access_at = now
        lifetime = min(int(answer.get("expires_in") or MAX_TOKEN_SECONDS), MAX_TOKEN_SECONDS)
        self._access_for = max(MIN_TOKEN_SECONDS, lifetime - TOKEN_SKEW_SECONDS)
        return self._access

    # ---- sending ----

    async def send(self, message: dict) -> tuple[int, str]:
        """One push. `message` is the FCM v1 `message` object. Returns (HTTP status, FcmError code or "")."""
        url = f"{FCM_HOST}/v1/projects/{settings.fcm_project_id}/messages:send"
        body = json.dumps({"message": message}, separators=(",", ":"))
        for attempt in (0, 1):
            headers = {"authorization": f"Bearer {await self.access_token()}", "content-type": "application/json"}
            r = await self._http().post(url, content=body, headers=headers)
            if r.status_code == 200:
                return 200, ""
            code = _error_code(r)
            if r.status_code in (401, 403) and attempt == 0:
                self.reset()  # the access token went stale early; mint a new one and try once more
                continue
            return r.status_code, code
        return 401, ""


def _error_code(r: httpx.Response) -> str:
    """The FcmError code from a v1 error body, e.g. "UNREGISTERED". "" when the body isn't one."""
    try:
        error = r.json().get("error") or {}
    except ValueError:
        return ""
    for detail in error.get("details") or []:
        if isinstance(detail, dict) and detail.get("errorCode"):
            return str(detail["errorCode"])
    return str(error.get("status") or "")


fcm = FCM()


def message_push(token: str, thread_id: str, badge: int) -> dict:
    """Data-only, generic, collapsed per chat. Exactly what the APNs alert carries and nothing more."""
    return {
        "token": token,
        "data": {"type": "message", "title": "Hey", "body": "New message", "thread_id": thread_id,
                 "badge": str(badge)},
        "android": {"priority": "high", "collapse_key": thread_id},
    }


def call_push(token: str, *, call_id: str, caller_id: str, caller_name: str, kind: str) -> dict:
    """An incoming call. High priority and no time to live: it is useless if it arrives late."""
    return {
        "token": token,
        "data": {"type": "call", "call_id": call_id, "from": caller_id, "name": caller_name, "kind": kind},
        "android": {"priority": "high", "ttl": "0s"},
    }


def call_end_push(token: str, *, call_id: str) -> dict:
    """Stop ringing: cancelled, timed out, or answered or declined on another device."""
    return {
        "token": token,
        "data": {"type": "call_end", "call_id": call_id},
        "android": {"priority": "high", "ttl": "0s"},
    }


async def deliver(message: dict) -> str | None:
    """Sends one message. Returns the token to clear when Google says it is dead, else None.

    Never raises: a timeout, an outage or a bad key is logged and dropped, because this runs in a background task
    behind a request that has already answered."""
    token = message.get("token", "")
    try:
        status, code = await fcm.send(message)
    except (httpx.HTTPError, OSError, ValueError, KeyError, RuntimeError, jwt.PyJWTError) as exc:
        log.warning("FCM send failed for %s: %s", _short(token), type(exc).__name__)
        return None
    if status == 200:
        return None
    if code in DEAD_TOKEN_CODES:
        return token
    log.warning("FCM answered %s %s for %s", status, code or "-", _short(token))
    return None


def _short(token: str) -> str:
    return f"{token[:6]}…" if token else "-"


__all__ = ["FCM", "call_end_push", "call_push", "deliver", "fcm", "message_push"]
