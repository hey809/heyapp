"""v5.2 Apple push notifications (APNs), token-based auth with a .p8 key.

What is pushed — never any message content, sender name or user id in a message push:
  - a delivered 1:1 or group message (scheduled ones when they are delivered) → an alert
    {"aps":{"alert":{"title":"Hey","body":"New message"},"sound":"default","thread-id":T,"badge":N}} to each of the
    recipient's devices that has a push token and is NOT connected by WebSocket right now. T is an opaque per-chat
    hash (HMAC with the server secret) that is also the apns-collapse-id, so a chat shows one notification at a time.
    N = the number of conversations (1:1 + groups) with unread messages. The server can't see a message's text, so it
    can't skip "/silent" messages: every delivered message counts. The app's private wording (5.1 §3) is the alert.
  - an incoming call → a VoIP push (PushKit) {"call_id","from","name","kind"} to every device of the callee that has a
    VoIP token, whether or not it is connected (the app must ring through CallKit). When the call is cancelled, times out
    or is declined before anyone answers → a VoIP push {"call_id","ended":true}.

Settings (app/config.py): APNS_KEY_PATH, APNS_KEY_ID, APNS_TEAM_ID, APNS_BUNDLE_ID (default co.peacehaven.hey), APNS_ENV
(production | sandbox; a device registered with "sandbox": true always uses the sandbox). With no key configured every
function here is a no-op. Pushes run as background tasks with short timeouts, after the request's own work is done, so
APNs can never slow a request down. A token Apple reports as dead (410, or 400 BadDeviceToken) is cleared.

v8.0: **Android too.** A device row carries `push_platform` ("ios" | "android"); this module decides per device
which way to send — APNs for an iPhone, Firebase Cloud Messaging for an Android phone (app/fcm.py) — and the two
carry the same information: a generic, content-free message push collapsed per chat, and a high-priority data
message for a call. Each provider is configured, and a no-op, on its own; `spawn` runs a job when EITHER is set up.
Android has no separate VoIP token: a call is a high-priority data message on the same FCM token."""

import asyncio
import hashlib
import hmac
import json
import logging
import time
from collections.abc import Coroutine
from pathlib import Path

import httpx
import jwt
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .db import SessionLocal, utcnow
from .fcm import call_end_push, call_push, fcm, message_push
from .fcm import deliver as fcm_deliver
from .models import Device, GroupMember, GroupMessage, Message
from .realtime import hub

log = logging.getLogger("hey.push")
# httpx logs each request URL at INFO, and the URL carries the device token: keep tokens out of the server log.
logging.getLogger("httpx").setLevel(logging.WARNING)

HOSTS = {"production": "https://api.push.apple.com", "sandbox": "https://api.sandbox.push.apple.com"}
PROVIDER_TOKEN_SECONDS = 50 * 60  # Apple accepts a provider token for 60 min and wants it refreshed at most every 20
TIMEOUT = httpx.Timeout(10.0, connect=5.0)
MESSAGE_ALERT = {"title": "Hey", "body": "New message"}
DEAD_TOKEN_REASONS = {"BadDeviceToken", "Unregistered"}


def configured() -> bool:
    """APNs (iPhone push) is set up. Android is `fcm.configured()`; `any_configured()` is either."""
    return bool(settings.apns_key_path and settings.apns_key_id and settings.apns_team_id and Path(settings.apns_key_path).is_file())


def any_configured() -> bool:
    """Any push at all can be sent. What /api/health reports and what gates the background jobs."""
    return configured() or fcm.configured()


def configured_for(platform: str | None) -> bool:
    """Whether a device of this platform would actually receive anything (what POST /api/push/register answers)."""
    return fcm.configured() if platform == "android" else configured()


def thread_id(*, pair: tuple[str, str] | None = None, group_id: str | None = None) -> str:
    """Opaque, stable id of a chat for `thread-id` / `apns-collapse-id`. Apple can't link it to a user or a group;
    the app maps it back with GET /api/push/threads."""
    if pair:
        a, b = sorted(pair)
        chat = f"d:{a}:{b}"
    else:
        chat = f"g:{group_id}"
    return hmac.new(settings.secret_key.encode(), b"hey-thread/v1|" + chat.encode(), hashlib.sha256).hexdigest()[:32]


def _short(token: str) -> str:
    return f"{token[:6]}…" if token else "-"


class APNs:
    def __init__(self) -> None:
        self._jwt: str | None = None
        self._jwt_at = 0.0
        self._clients: dict[str, httpx.AsyncClient] = {}
        self.transport: httpx.AsyncBaseTransport | None = None  # tests put an httpx.MockTransport here
        self.tasks: set[asyncio.Task] = set()

    # ---- provider token (JWT ES256, cached ~50 min) ----

    def provider_token(self, now: float | None = None) -> str:
        now = time.time() if now is None else now
        if self._jwt and now - self._jwt_at < PROVIDER_TOKEN_SECONDS:
            return self._jwt
        key = Path(settings.apns_key_path).read_text(encoding="utf-8")
        self._jwt = jwt.encode({"iss": settings.apns_team_id, "iat": int(now)}, key, algorithm="ES256", headers={"kid": settings.apns_key_id})
        self._jwt_at = now
        return self._jwt

    def reset(self) -> None:
        """Forget the cached provider token (settings changed, or Apple said it expired)."""
        self._jwt, self._jwt_at = None, 0.0

    # ---- HTTP/2 ----

    def _client(self, env: str) -> httpx.AsyncClient:
        c = self._clients.get(env)
        if c is None or c.is_closed:
            extra = {"transport": self.transport} if self.transport is not None else {"http2": True}
            c = httpx.AsyncClient(base_url=HOSTS[env], timeout=TIMEOUT, **extra)
            self._clients[env] = c
        return c

    async def close(self) -> None:
        for c in list(self._clients.values()):
            await c.aclose()
        self._clients.clear()

    async def send(self, token: str, payload: dict, *, push_type: str, topic: str, priority: int, sandbox: bool,
                   collapse_id: str | None = None, expiration: int | None = None) -> tuple[int, str]:
        """One push. Returns (HTTP status, Apple's reason or "")."""
        env = "sandbox" if sandbox or settings.apns_env == "sandbox" else "production"
        headers = {"apns-push-type": push_type, "apns-topic": topic, "apns-priority": str(priority)}
        if collapse_id:
            headers["apns-collapse-id"] = collapse_id
        if expiration is not None:
            headers["apns-expiration"] = str(expiration)
        body = json.dumps(payload, separators=(",", ":"))
        for attempt in (0, 1):
            headers["authorization"] = f"bearer {self.provider_token()}"
            r = await self._client(env).post(f"/3/device/{token}", content=body, headers=headers)
            if r.status_code == 200:
                return 200, ""
            try:
                reason = str(r.json().get("reason", ""))
            except ValueError:
                reason = ""
            if r.status_code == 403 and reason == "ExpiredProviderToken" and attempt == 0:
                self.reset()
                continue
            return r.status_code, reason
        return 403, "ExpiredProviderToken"

    # ---- background tasks ----

    def spawn(self, coro: Coroutine) -> None:
        """Runs `coro` in the background (never awaited by the request). This is the shared task pool for BOTH
        providers — it lives on the APNs object for history; `push.spawn` / `push.drain` are the names to use.
        No-op when neither APNs nor FCM is configured."""
        if not any_configured():
            coro.close()
            return
        task = asyncio.get_running_loop().create_task(self._guard(coro))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    @staticmethod
    async def _guard(coro: Coroutine) -> None:
        try:
            await coro
        except Exception:  # noqa: BLE001  (APNs down, timeout, bad key: logged, never raised into a request)
            log.exception("push failed")

    async def drain(self) -> None:
        """Waits for every pending push (tests; shutdown)."""
        while self.tasks:
            await asyncio.gather(*list(self.tasks), return_exceptions=True)


apns = APNs()


def spawn(coro: Coroutine) -> None:
    """Run a push job in the background. The shared entry point for both providers."""
    apns.spawn(coro)


async def drain() -> None:
    """Wait for every pending push of either provider (tests; shutdown)."""
    await apns.drain()


# ---- tokens --------------------------------------------------------------------------------------------------

async def clear_push_tokens(session: AsyncSession, *, user_id: str | None = None, device_id: str | None = None) -> None:
    """Forget push tokens (sign-out, revoke, emergency wipe). The caller commits."""
    q = update(Device).values(push_token=None, voip_token=None, push_platform=None, push_updated_at=utcnow())
    if device_id:
        q = q.where(Device.id == device_id)
    elif user_id:
        q = q.where(Device.user_id == user_id)
    else:
        return
    await session.execute(q)


async def _drop_dead(token: str, voip: bool) -> None:
    async with SessionLocal() as session:
        col = Device.voip_token if voip else Device.push_token
        await session.execute(update(Device).where(col == token).values(**({"voip_token": None} if voip else {"push_token": None})))
        await session.commit()
    log.info("cleared a dead %s token %s", "VoIP" if voip else "push", _short(token))


async def _drop_dead_fcm(token: str) -> None:
    """An FCM token Google says is gone. The platform goes with it: without a token the row is not an Android
    push target any more, and the app sets both again when it next registers."""
    async with SessionLocal() as session:
        await session.execute(
            update(Device).where(Device.push_token == token).values(push_token=None, push_platform=None, push_updated_at=utcnow())
        )
        await session.commit()
    log.info("cleared a dead FCM token %s", _short(token))


async def _send_fcm(message: dict) -> None:
    dead = await fcm_deliver(message)
    if dead:
        await _drop_dead_fcm(dead)


async def _deliver(token: str, payload: dict, *, voip: bool, sandbox: bool, collapse_id: str | None = None) -> None:
    if voip:
        status, reason = await apns.send(token, payload, push_type="voip", topic=f"{settings.apns_bundle_id}.voip",
                                         priority=10, sandbox=sandbox, expiration=0)
    else:
        status, reason = await apns.send(token, payload, push_type="alert", topic=settings.apns_bundle_id,
                                         priority=10, sandbox=sandbox, collapse_id=collapse_id)
    if status == 200:
        return
    if status == 410 or (status == 400 and reason in DEAD_TOKEN_REASONS):
        await _drop_dead(token, voip)
    else:
        log.warning("APNs answered %s %s for %s", status, reason, _short(token))


async def unread_conversations(session: AsyncSession, user_id: str) -> int:
    """The badge: 1:1 chats + groups with at least one unread, delivered, not deleted message from someone else."""
    direct = (await session.execute(
        select(func.count(func.distinct(Message.sender_id))).where(
            Message.recipient_id == user_id, Message.sender_id != user_id, Message.read_at.is_(None),
            Message.deleted_at.is_(None), Message.deliver_at.is_(None),
        )
    )).scalar_one()
    groups = (await session.execute(
        select(func.count(func.distinct(GroupMessage.group_id)))
        .join(GroupMember, (GroupMember.group_id == GroupMessage.group_id) & (GroupMember.user_id == user_id))
        .where(
            GroupMessage.id > GroupMember.last_read_id, GroupMessage.sender_id != user_id,  # system (NULL sender) excluded
            GroupMessage.deleted_at.is_(None), GroupMessage.deliver_at.is_(None),
        )
    )).scalar_one()
    return int(direct) + int(groups)


async def _message_job(user_ids: list[str], tid: str) -> None:
    async with SessionLocal() as session:
        for uid in dict.fromkeys(user_ids):
            online = hub.connected_devices(uid)
            devices = [
                d for d in (await session.execute(
                    select(Device).where(Device.user_id == uid, Device.push_token.is_not(None), Device.revoked_at.is_(None))
                )).scalars()
                if d.id not in online
            ]
            if not devices:
                continue
            badge = await unread_conversations(session, uid)
            payload = {"aps": {"alert": dict(MESSAGE_ALERT), "sound": "default", "thread-id": tid, "badge": badge}}
            for d in devices:
                if d.push_platform == "android":
                    if fcm.configured():
                        await _send_fcm(message_push(d.push_token, tid, badge))
                elif configured():
                    await _deliver(d.push_token, payload, voip=False, sandbox=bool(d.push_sandbox), collapse_id=tid)


async def _ring_job(user_id: str, *, end: bool, call_id: str, caller_id: str = "", caller_name: str = "",
                    kind: str = "", except_device: str | None = None) -> None:
    """Wake every device of the callee that can ring: an iPhone through a PushKit VoIP push, an Android phone
    through a high-priority FCM data message on its ordinary token. `except_device` is the device that declined
    the call itself — it knows already."""
    async with SessionLocal() as session:
        devices = list((await session.execute(
            select(Device).where(
                Device.user_id == user_id, Device.revoked_at.is_(None),
                or_(Device.voip_token.is_not(None), Device.push_token.is_not(None)),
            )
        )).scalars())
    apns_payload = {"call_id": call_id, "ended": True} if end else {
        "call_id": call_id, "from": caller_id, "name": caller_name, "kind": kind}
    for d in devices:
        if d.id == except_device:
            continue
        if d.push_platform == "android":
            if fcm.configured() and d.push_token:
                message = (call_end_push(d.push_token, call_id=call_id) if end else
                           call_push(d.push_token, call_id=call_id, caller_id=caller_id, caller_name=caller_name, kind=kind))
                await _send_fcm(message)
        elif configured() and d.voip_token:
            await _deliver(d.voip_token, apns_payload, voip=True, sandbox=bool(d.push_sandbox))


# ---- what the rest of the server calls (all return at once) ---------------------------------------------------

def notify_direct(sender_id: str, recipient_id: str) -> None:
    if sender_id != recipient_id:
        spawn(_message_job([recipient_id], thread_id(pair=(sender_id, recipient_id))))


def notify_group(group_id: str, member_ids: list[str], sender_id: str | None) -> None:
    targets = [u for u in member_ids if u != sender_id]
    if targets:
        spawn(_message_job(targets, thread_id(group_id=group_id)))


def notify_call(callee_id: str, call_id: str, caller_id: str, caller_name: str, kind: str) -> None:
    spawn(_ring_job(callee_id, end=False, call_id=call_id, caller_id=caller_id, caller_name=caller_name, kind=kind))


def notify_call_ended(callee_id: str, call_id: str, except_device: str | None = None) -> None:
    """`except_device`: the device that declined the call itself (it knows already)."""
    spawn(_ring_job(callee_id, end=True, call_id=call_id, except_device=except_device))


async def can_ring(session: AsyncSession, user_id: str) -> bool:
    """True if a push can wake one of the user's devices for a call: an iPhone with a PushKit VoIP token (APNs
    configured), or an Android phone with an FCM token (FCM configured). False means POST /api/calls answers
    "isn't online right now" — so this has to know about both, or no Android user could ever be called."""
    if not any_configured():
        return False
    rows = (await session.execute(
        select(Device.push_platform, Device.push_token, Device.voip_token)
        .where(Device.user_id == user_id, Device.revoked_at.is_(None))
    )).all()
    for platform, push_token, voip_token in rows:
        if platform == "android":
            if fcm.configured() and push_token:
                return True
        elif configured() and voip_token:
            return True
    return False


async def threads_for(session: AsyncSession, user_id: str) -> dict[str, dict]:
    """thread-id → chat, for every chat of the user: lets the app open the right chat from a notification."""
    from .models import Connection  # noqa: PLC0415

    out: dict[str, dict] = {}
    conns = (await session.execute(
        select(Connection.user_low, Connection.user_high).where(or_(Connection.user_low == user_id, Connection.user_high == user_id))
    )).all()
    for low, high in conns:
        other = high if low == user_id else low
        out[thread_id(pair=(low, high))] = {"chat": "direct", "with": other}
    for (gid,) in (await session.execute(select(GroupMember.group_id).where(GroupMember.user_id == user_id))).all():
        out[thread_id(group_id=gid)] = {"chat": "group", "group_id": gid}
    return out
