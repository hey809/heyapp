import asyncio
import json
import logging
import time
from collections import deque
from contextlib import asynccontextmanager

import anyio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from .. import scale
from ..db import SessionLocal, utcnow
from ..models import User
from ..realtime import hub
from ..security import auth_from_token, phone_version
from ..services import contact_ids, is_connected, _visible
from ..world import EMOTES, _coord, world
from .calls import relay_signal
from .groups import _member

try:  # night 3 (SEC1): an IPv6 client counted by its /64, as the HTTP limits count it
    from ..security import client_key
except ImportError:  # security.py without it: single addresses, as before
    def client_key(host: str | None) -> str:
        return host or "unknown"


@asynccontextmanager
async def _lifespan(_app):
    """Night 3 (docs/SCALING.md): with REDIS_URL set, this worker joins the others; without it, nothing happens.
    On the socket router, so it runs inside the app's own lifespan wherever this router is included."""
    await hub.start()
    try:
        yield
    finally:
        await hub.stop()


router = APIRouter(lifespan=_lifespan)
log = logging.getLogger("hey.world")

# v8.0: events per socket per window (count, seconds). Each `typing` costs two queries and a send to someone else;
# each Fun Room event costs two queries and a send to everyone in the room — so a client looping on them was free
# database load and amplified traffic. Well above what the apps send: both throttle `typing` to one per 3 s, and
# the web Fun Room sends a 10 s heartbeat plus one per tap. The excess is dropped silently; the socket stays open.
# `world_leave` (clean-up) and call `signal` frames (WebRTC sends ICE candidates in bursts) are not budgeted.
TYPING_BUDGET = (5, 10.0)
WORLD_BUDGET = (20, 10.0)


class _Budget:
    """A sliding window for one socket. Lives and dies with the connection, so there is nothing to clean up."""

    def __init__(self, limit_window: tuple[int, float]) -> None:
        self.limit, self.window = limit_window
        self.times: deque[float] = deque()

    def allow(self) -> bool:
        now = time.monotonic()
        while self.times and now - self.times[0] > self.window:
            self.times.popleft()
        if len(self.times) >= self.limit:
            return False
        self.times.append(now)
        return True


async def _world_event(user_id: str, event: dict) -> None:
    """Fun Room presence: world_join / world_move / world_leave from a client. Bad input is ignored (debug log)."""
    kind = event.get("type")
    group_id = event.get("group_id")
    if not isinstance(group_id, str) or not group_id:
        log.debug("world: %s without group_id from %s", kind, user_id)
        return
    if kind == "world_leave":
        if await world.remove(group_id, user_id):
            await hub.send_many(world.user_ids(group_id), {"type": "world_leave", "group_id": group_id, "user_id": user_id})
        return
    x, y = _coord(event.get("x")), _coord(event.get("y"))
    emote = event.get("emote", "idle")
    if x is None or y is None or emote not in EMOTES:
        log.debug("world: bad %s from %s: %r", kind, user_id, event)
        return
    if kind == "world_move" and not world.in_room(group_id, user_id):
        log.debug("world: move before join from %s in %s", user_id, group_id)
        return
    async with SessionLocal() as session:
        # Membership is checked on every event, so someone removed from the group drops out of its room.
        m = await _member(session, group_id, user_id)
        u = await session.get(User, user_id) if m else None
    if not u:
        log.debug("world: %s is not in group %s", user_id, group_id)
        if await world.remove(group_id, user_id):
            await hub.send_many(world.user_ids(group_id), {"type": "world_leave", "group_id": group_id, "user_id": user_id})
        return
    entry = await world.set(group_id, {"id": u.id, "name": u.name, "has_avatar": bool(u.avatar_id), "verified": u.verified}, x, y, emote)
    if kind == "world_join":
        await hub.send(user_id, {"type": "world_snapshot", "group_id": group_id, "users": world.users(group_id)})
    await hub.send_many(world.user_ids(group_id), {"type": "world_update", "group_id": group_id, "user": entry})


async def _leave_all_rooms(user_id: str) -> None:
    for group_id in await world.remove_everywhere(user_id):
        await hub.send_many(world.user_ids(group_id), {"type": "world_leave", "group_id": group_id, "user_id": user_id})


SUBPROTOCOL = "hey.v1"
TOKEN_PROTOCOL_PREFIX = "hey.token."
AUTH_MESSAGE_SECONDS = 5
AUTH_FRAME_MAX = 8192  # an auth frame is a type and a JWT; anything bigger is not one
# N2-W3: sockets accepted but not yet authenticated (waiting for the first frame). Capped per client address and in
# total so a loop of bare connections can't pin memory and file descriptors; beyond the cap the handshake is refused
# with 4429. The total is per process (it protects this process's memory and file descriptors). Night 3: with several
# workers (REDIS_URL) the per-address cap is ALSO counted across all of them, so spreading the loop over workers
# gains nothing; a slot a crashed worker never released frees itself after PENDING_STALE_SECONDS.
PENDING_PER_ADDRESS = 20
PENDING_TOTAL = 500
PENDING_STALE_SECONDS = 60.0  # far longer than a pending socket lives (AUTH_MESSAGE_SECONDS)
_pending: dict[str, int] = {}


def _pending_take(addr: str) -> bool:
    if _pending.get(addr, 0) >= PENDING_PER_ADDRESS or sum(_pending.values()) >= PENDING_TOTAL:
        return False
    _pending[addr] = _pending.get(addr, 0) + 1
    return True


def _pending_release(addr: str) -> None:
    left = _pending.get(addr, 0) - 1
    if left > 0:
        _pending[addr] = left
    else:
        _pending.pop(addr, None)


async def _first_frame_token(ws: WebSocket) -> str | None:
    """The token from a first frame {"type":"auth","token":…}, or None (timeout, too big, not JSON, wrong type)."""
    try:
        msg = await asyncio.wait_for(ws.receive(), timeout=AUTH_MESSAGE_SECONDS)
    except (asyncio.TimeoutError, WebSocketDisconnect, RuntimeError):
        return None
    raw = msg.get("text")
    if raw is None and msg.get("bytes") is not None:
        raw = msg["bytes"].decode("utf-8", errors="replace")
    if not isinstance(raw, str) or len(raw) > AUTH_FRAME_MAX:
        return None
    try:
        first = json.loads(raw)
    except ValueError:
        return None
    token = first.get("token") if isinstance(first, dict) and first.get("type") == "auth" else None
    return token if isinstance(token, str) and token else None


def _token_from_subprotocols(ws: WebSocket) -> tuple[str, str | None]:
    """First audit M3: the token off the URL. A client may offer `Sec-WebSocket-Protocol: hey.v1, hey.token.<JWT>`
    (a JWT is base64url and dots, all legal in a subprotocol name). The server answers with `hey.v1` only — the
    token is never echoed. Returns (token or "", subprotocol to accept or None)."""
    offered = [p.strip() for p in ws.scope.get("subprotocols") or []]
    token = next((p[len(TOKEN_PROTOCOL_PREFIX):] for p in offered if p.startswith(TOKEN_PROTOCOL_PREFIX)), "")
    return token, (SUBPROTOCOL if SUBPROTOCOL in offered else None)


@router.websocket("/api/ws")
async def websocket(ws: WebSocket, token: str = ""):
    """Live events: message, read, opened, deleted, typing, presence, contacts_changed, requests_changed, call, signal,
    world_snapshot / world_update / world_leave (Fun Room). The socket is keyed by (user, device) so `message` and
    `group_message` events carry this device's own envelope (PROTOCOL.md §5.3).

    The token, in order of preference (first audit M3: a token in the URL ends up in proxy and server logs):
    1. `Sec-WebSocket-Protocol: hey.v1, hey.token.<token>` — answered with `hey.v1`;
    2. no token at all in the handshake: the socket is accepted and the FIRST frame must be
       {"type":"auth","token":"<token>"} within 10 s; the server answers {"type":"auth_ok"} (or closes 4401/4403);
    3. `?token=` in the URL — what every current app sends; still accepted."""
    proto_token, subprotocol = _token_from_subprotocols(ws)
    token = token or proto_token
    by_message = not token
    if by_message:
        # Night 3: an IPv6 client is its /64 — it can pick any of 2^64 addresses, so single ones let it past the cap
        addr = client_key(ws.client.host if ws.client else None)
        if not _pending_take(addr):
            await ws.close(code=4429)  # before accept: the handshake is refused
            return
        slot = await scale.take_slot(f"wsp:{addr}", PENDING_PER_ADDRESS, PENDING_STALE_SECONDS)  # None: one process
        if slot is False:
            _pending_release(addr)
            await ws.close(code=4429)
            return
        try:
            await ws.accept(subprotocol=subprotocol)
            token = await _first_frame_token(ws)
        finally:
            _pending_release(addr)
            if slot:
                with anyio.CancelScope(shield=True):
                    await scale.release_slot(f"wsp:{addr}", slot)
        if not token:
            await ws.close(code=4401)
            return
    async with SessionLocal() as session:
        auth = await auth_from_token(token, session)
        if not auth:
            await ws.close(code=4401)
            return
        if auth.user.banned_at is not None:  # v5.2: suspended account
            await ws.close(code=4403)
            return
        user_id, device_id = auth.user.id, auth.device_id
        # N2-V1: which phone session this socket belongs to (see Hub.phone_versions); none for a linked browser
        if auth.device is None:
            phone_ver = await phone_version(session, user_id)
        else:
            phone_ver = auth.device.token_version if auth.device.kind == "phone" else None
        await session.commit()  # last_seen of the device

    if by_message:
        await ws.send_json({"type": "auth_ok"})
    else:
        await ws.accept(subprotocol=subprotocol)
    typing_budget, world_budget = _Budget(TYPING_BUDGET), _Budget(WORLD_BUDGET)
    # Night 3: from hub.add on, everything is inside the try, so its finally removes the socket whatever happens.
    # The "came online" presence work used to run before it: a client that left (or a task cancelled) during
    # that query left its socket in the hub for good, the user shown online for ever.
    try:
        if await hub.add(user_id, ws, device_id, phone_version=phone_ver):
            async with SessionLocal() as session:
                u = await session.get(User, user_id)
                vis = u.last_seen_visibility if u else "everyone"
                if vis != "nobody":
                    await hub.send_many(await contact_ids(session, user_id), {"type": "presence", "user": user_id, "online": True})

        while True:
            try:
                event = await asyncio.wait_for(ws.receive_json(), timeout=60)
            except asyncio.TimeoutError:
                await ws.send_json({"type": "ping"})  # keeps tunnels and proxies from closing idle sockets
                continue
            if not isinstance(event, dict):
                continue
            kind = event.get("type")
            if kind == "ping":
                await ws.send_json({"type": "pong"})
            elif kind == "typing" and isinstance(event.get("to"), str):
                if not typing_budget.allow():
                    continue
                async with SessionLocal() as session:
                    if await is_connected(session, user_id, event["to"]):
                        u = await session.get(User, user_id)
                        if u and u.last_seen_visibility != "nobody":
                            await hub.send(event["to"], {"type": "typing", "from": user_id})
            elif kind == "signal":
                async with SessionLocal() as session:
                    await relay_signal(session, user_id, event)
            elif kind in ("world_join", "world_move", "world_leave"):
                if kind != "world_leave" and not world_budget.allow():
                    continue
                await _world_event(user_id, event)
    except (WebSocketDisconnect, RuntimeError, ValueError):
        pass
    finally:
        # Shielded: when the socket's task is cancelled (client gone mid-receive, server shutdown) the cleanup must
        # still run, or the user would stay "online" and in their Fun Rooms.
        with anyio.CancelScope(shield=True):
            offline = await hub.remove(user_id, ws)  # no socket left on ANY worker
            if not hub.sockets.get(user_id):  # none left on this one: out of this worker's Fun Rooms
                await _leave_all_rooms(user_id)
            if offline:
                await _went_offline(user_id)


async def _went_offline(user_id: str) -> None:
    """The user's last socket closed: last seen, and "offline" to their contacts (unless they hide last seen)."""
    async with SessionLocal() as session:
        u = await session.get(User, user_id)
        if u:
            u.last_seen = utcnow()
            await session.commit()
        vis = u.last_seen_visibility if u else "everyone"
        if vis != "nobody":
            ids = await contact_ids(session, user_id)
            await hub.send_many(ids, {"type": "presence", "user": user_id, "online": False})


async def _gone_with_their_worker(user_ids: list[str]) -> None:
    """Night 3: a worker died with these users' only sockets — nobody ran the cleanup above for them."""
    for uid in user_ids:
        try:
            await _went_offline(uid)
        except Exception:  # noqa: BLE001
            log.exception("offline cleanup for a user of a dead worker failed")


hub.on_gone = _gone_with_their_worker
