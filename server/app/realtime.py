"""Live events over WebSocket.

Sockets are keyed by (user, device) (PROTOCOL.md §5.3): a `message` / `group_message` event goes to every socket
of a user, each carrying the envelope addressed to that socket's device. Other events go to all of a user's sockets.

One process (the default, REDIS_URL unset): the open sockets live in this process's memory and every method below
works on them directly — exactly as before night 3. Nothing is started, nothing new is imported.

Several processes (REDIS_URL set, docs/SCALING.md): each worker still holds only its own sockets, and joins the
others through a bus (app/scale/). It keeps a REPLICA of where everyone else's sockets are — worker -> user ->
device ids — so `is_online` and `connected_devices` stay synchronous, in-memory lookups for every caller:
  - when the set of devices a user has open on a worker changes, that worker broadcasts it (`p`);
  - an event for a user goes to the local sockets AND, once per worker in the replica that holds the user, to that
    worker's inbox — `send_many` sends one bus message per worker, not one per user; `send_envelopes` builds each
    remote device's own copy here (a callable cannot travel) and sends them together;
  - closing sockets (token revoked, device removed, account suspended) is broadcast to every worker, so a stale
    replica can never leave a dead token's socket open;
  - every HEARTBEAT_SECONDS each worker broadcasts a digest of its state; a worker whose replica of it differs asks
    for a snapshot (a lost message is repaired within a heartbeat); a worker not heard from for DEAD_AFTER_SECONDS
    is dropped, and the users that leaves with no socket anywhere get `on_gone` (once, from one worker).
Outgoing bus messages leave through one queue, in the order they were made, so a worker's messages are seen by
every other worker in that same order (presence changes cannot overtake each other)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable

from fastapi import WebSocket

log = logging.getLogger("hey.realtime")

HEARTBEAT_SECONDS = 5.0
DEAD_AFTER_SECONDS = 15.0  # three missed heartbeats
OUTBOX_MAX = 50_000  # queued bus messages; beyond this the oldest are dropped (and repaired by the digests)
BATCH_MAX = 500  # bus messages per publish round trip
# Night 5 (N5-A3-1): how long ONE event may wait on ONE socket. A healthy socket takes an event at once (it goes
# into a buffer); only a client that has stopped reading makes a send wait, and it used to wait for ever, holding
# whoever was sending: a contact's request, the "I am online" fan-out of a contact's own socket, the sweeper.
SEND_TIMEOUT_SECONDS = 5.0
CUT_OFF_CODE = 1013  # "try again later": not a sign-out (4401) and not a ban (4403), so an app simply reconnects


def _devices(devs) -> list:
    """A device set as a sorted JSON list (None — a pre-v5 phone socket — first)."""
    return sorted(devs, key=lambda d: (d is not None, d or ""))


def _entry_hash(user_id: str, devs: frozenset) -> int:
    raw = json.dumps([user_id, _devices(devs)], separators=(",", ":")).encode()
    return int.from_bytes(hashlib.blake2b(raw, digest_size=8).digest(), "big")


class Hub:
    def __init__(self) -> None:
        self.sockets: dict[str, dict[WebSocket, str | None]] = defaultdict(dict)  # user_id -> {socket: device_id}
        # N2-V1: the phone's token version a socket was opened with (its token's `dver`, or `pv` for a sign-in token).
        # The phone's device id is the user id, so an old install and the new phone look the same in `sockets`;
        # this tells them apart. Absent for a linked browser's socket.
        self.phone_versions: dict[WebSocket, int] = {}
        self.lock = asyncio.Lock()
        # ---- several workers (all empty and unused while `bus` is None) ----
        self.bus = None
        self.worker_id = "local"
        self.remote: dict[str, dict[str, frozenset]] = {}  # worker -> user -> device ids with a socket there
        self.where: dict[str, set[str]] = {}  # user -> workers (other than this one) holding a socket of theirs
        self.remote_digest: dict[str, int] = {}
        self.remote_seen: dict[str, float] = {}
        self._digest = 0  # XOR of _entry_hash over this worker's users
        self._sync_asked: dict[str, float] = {}
        self._outbox: deque = deque(maxlen=OUTBOX_MAX)
        self._wake: asyncio.Event | None = None
        self._publishing = False
        self._tasks: list[asyncio.Task] = []
        self.clock: Callable[[], float] = time.monotonic
        self.heartbeat_seconds = HEARTBEAT_SECONDS
        self.dead_after_seconds = DEAD_AFTER_SECONDS
        # Called with the users who were only on a worker that died (they are offline now, and nobody closed their
        # sockets). Set by routers/ws.py: last seen + "offline" presence, as a normal disconnect does.
        self.on_gone: Callable[[list[str]], Awaitable[None]] | None = None
        # N5-A3-1: sockets cut off because they did not take an event in `send_timeout` seconds (skipped by every
        # later send until their handler has cleaned up), and the closes still running in the background.
        self.send_timeout = SEND_TIMEOUT_SECONDS
        self._cut: set[WebSocket] = set()
        self._closing: set[asyncio.Task] = set()

    # ---- joining the other workers ---------------------------------------------------------------------------

    async def start(self, bus=None) -> None:
        """Joins the other workers through `bus` (default: the one REDIS_URL configures). No bus: does nothing."""
        if self.bus is not None:
            return
        if bus is None:
            from . import scale  # noqa: PLC0415

            bus = scale.configured_bus()
        if bus is None:
            return
        from . import scale  # noqa: PLC0415

        self.bus, self.worker_id = bus, bus.worker_id
        self._wake = asyncio.Event()
        loop = asyncio.get_running_loop()
        self._tasks = [loop.create_task(self._publisher(), name="hey-hub-publisher")]
        await bus.start(self._on_bus)
        scale.activate(bus)
        # Everyone who hears this sends us their snapshot; and they all learn about us from our heartbeats.
        self._enqueue(None, {"op": "hello"})
        self._tasks.append(loop.create_task(self._heartbeats(), name="hey-hub-heartbeat"))
        log.info("realtime: worker %s joined the bus (%s)", self.worker_id, type(bus).__name__)

    async def stop(self) -> None:
        if self.bus is None:
            return
        from . import scale  # noqa: PLC0415

        for t in self._tasks[1:]:
            t.cancel()
        self._enqueue(None, {"op": "bye"})
        await self.flush(timeout=2.0)
        self._tasks[0].cancel()
        for t in self._tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        self._tasks = []
        if scale.active() is self.bus:
            scale.activate(None)
        try:
            await self.bus.stop()
        finally:
            self.bus = None
            self.worker_id = "local"
            self.remote.clear()
            self.where.clear()
            self.remote_digest.clear()
            self.remote_seen.clear()
            self._sync_asked.clear()
            self._outbox.clear()

    async def flush(self, timeout: float = 5.0) -> bool:
        """Waits until every queued bus message has been handed to the bus (tests; shutdown)."""
        end = time.monotonic() + timeout
        while (self._outbox or self._publishing) and time.monotonic() < end:
            await asyncio.sleep(0.002)
        return not (self._outbox or self._publishing)

    def _enqueue(self, target: str | None, msg: dict) -> None:
        if self.bus is None:
            return
        if len(self._outbox) == self._outbox.maxlen:
            log.warning("realtime: bus outbox full; dropping the oldest message")
        msg["w"] = self.worker_id
        self._outbox.append((target, msg))
        if self._wake is not None:
            self._wake.set()

    async def _publisher(self) -> None:
        failing = False
        while True:
            await self._wake.wait()
            self._wake.clear()
            while self._outbox:
                batch = [self._outbox.popleft() for _ in range(min(BATCH_MAX, len(self._outbox)))]
                self._publishing = True
                try:
                    await self.bus.publish(batch)
                    if failing:
                        log.warning("realtime: bus is back")
                    failing = False
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # noqa: BLE001  (lost: clients catch up on reconnect, digests repair presence)
                    if not failing:
                        log.warning("realtime: bus publish failed (%s: %s); %d messages lost", type(e).__name__, e, len(batch))
                    failing = True
                    await asyncio.sleep(0.5)
                finally:
                    self._publishing = False

    async def _heartbeats(self) -> None:
        while True:
            await asyncio.sleep(self.heartbeat_seconds)
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("realtime heartbeat failed")

    async def tick(self) -> None:
        """One heartbeat: our digest out, dead workers dropped. (Run by the heartbeat task; tests call it directly.)"""
        local_users = sum(1 for socks in self.sockets.values() if socks)
        self._enqueue(None, {"op": "beat", "n": local_users, "h": self._digest})
        now = self.clock()
        for w in [w for w, seen in self.remote_seen.items() if now - seen > self.dead_after_seconds]:
            log.warning("realtime: worker %s went silent; dropping its %d users", w, len(self.remote.get(w, {})))
            await self._drop_worker(w)

    # ---- the replica ---------------------------------------------------------------------------------------

    def _local_devices(self, user_id: str) -> frozenset:
        socks = self.sockets.get(user_id)
        return frozenset(socks.values()) if socks else frozenset()

    def _local_changed(self, user_id: str, before: frozenset) -> None:
        """After an add/remove (under the lock): keep the digest, and tell the others if the device set changed."""
        after = self._local_devices(user_id)
        if after == before:
            return
        if before:
            self._digest ^= _entry_hash(user_id, before)
        if after:
            self._digest ^= _entry_hash(user_id, after)
        self._enqueue(None, {"op": "p", "u": user_id, "d": _devices(after)})

    def _set_remote(self, w: str, user_id: str, devs: frozenset) -> None:
        users = self.remote.setdefault(w, {})
        old = users.get(user_id)
        if old == devs:
            return
        d = self.remote_digest.get(w, 0)
        if old:
            d ^= _entry_hash(user_id, old)
        if devs:
            d ^= _entry_hash(user_id, devs)
            users[user_id] = devs
            self.where.setdefault(user_id, set()).add(w)
        else:
            users.pop(user_id, None)
            ws_ = self.where.get(user_id)
            if ws_ is not None:
                ws_.discard(w)
                if not ws_:
                    del self.where[user_id]
        self.remote_digest[w] = d

    def _snapshot(self) -> dict:
        return {uid: _devices(socks.values()) for uid, socks in self.sockets.items() if socks}

    async def _drop_worker(self, w: str) -> None:
        users = list(self.remote.get(w, {}))
        for uid in users:
            self._set_remote(w, uid, frozenset())
        self.remote.pop(w, None)
        self.remote_digest.pop(w, None)
        self.remote_seen.pop(w, None)
        self._sync_asked.pop(w, None)
        gone = [u for u in users if not self.sockets.get(u) and not self.where.get(u)]
        # Every surviving worker sees the death; the one with the smallest id tells the contacts, once.
        if gone and self.on_gone is not None and self.worker_id == min([self.worker_id, *self.remote_seen]):
            try:
                await self.on_gone(gone)
            except Exception:  # noqa: BLE001
                log.exception("realtime: on_gone failed")

    async def _on_bus(self, msg: dict) -> None:
        op = msg.get("op")
        if op == "_reconnected":  # our bus connection was down: we may have missed anything
            self._enqueue(None, {"op": "hello"})
            return
        w = msg.get("w")
        if not isinstance(w, str) or w == self.worker_id:
            return  # our own broadcast
        if op == "bye":
            await self._drop_worker(w)
            return
        self.remote_seen[w] = self.clock()
        if op == "send":
            event = msg.get("e")
            for uid in msg.get("us") or ():
                await self._send_local(uid, event)
        elif op == "env":
            uid = msg.get("u")
            for dev, event in msg.get("ev") or ():
                await self._send_device_local(uid, dev, event)
        elif op == "dev":
            await self._send_device_local(msg.get("u"), msg.get("d"), msg.get("e"))
        elif op == "close":
            await self._close_user_local(msg.get("u"), msg.get("c", 4401), msg.get("k"))
        elif op == "cdev":
            await self._close_device_local(msg.get("u"), msg.get("d"), msg.get("c", 4401))
        elif op == "stale":
            await self._close_stale_local(msg.get("u"), msg.get("v"), msg.get("c", 4401))
        elif op == "p":
            self._set_remote(w, msg["u"], frozenset(msg.get("d") or ()))
        elif op in ("hello", "sync"):
            self._enqueue(w, {"op": "snap", "users": self._snapshot()})
        elif op == "snap":
            fresh = {uid: frozenset(devs) for uid, devs in (msg.get("users") or {}).items() if devs}
            for uid in [u for u in self.remote.get(w, {}) if u not in fresh]:
                self._set_remote(w, uid, frozenset())
            for uid, devs in fresh.items():
                self._set_remote(w, uid, devs)
            self.remote.setdefault(w, {})
            self.remote_digest.setdefault(w, 0)
            self._sync_asked.pop(w, None)
        elif op == "beat":
            if self.remote_digest.get(w) != msg.get("h") or w not in self.remote:
                asked = self._sync_asked.get(w)
                now = self.clock()
                if asked is None or now - asked >= self.heartbeat_seconds:
                    self._sync_asked[w] = now
                    self._enqueue(w, {"op": "sync"})

    # ---- sockets -------------------------------------------------------------------------------------------

    async def add(self, user_id: str, ws: WebSocket, device_id: str | None = None, phone_version: int | None = None) -> bool:
        """Returns True if this is the user's first open socket (they just came online)."""
        async with self.lock:
            before = self._local_devices(user_id)
            first = not self.sockets[user_id] and not self.where.get(user_id)
            self.sockets[user_id][ws] = device_id
            if phone_version is not None:
                self.phone_versions[ws] = phone_version
            self._local_changed(user_id, before)
            return first

    async def remove(self, user_id: str, ws: WebSocket) -> bool:
        """Returns True if the user has no sockets left (they just went offline) — on this worker nor any other."""
        async with self.lock:
            before = self._local_devices(user_id)
            self.phone_versions.pop(ws, None)
            self._cut.discard(ws)
            self.sockets[user_id].pop(ws, None)
            if not self.sockets[user_id]:
                self.sockets.pop(user_id, None)
                self._local_changed(user_id, before)
                return not self.where.get(user_id)
            self._local_changed(user_id, before)
            return False

    def is_online(self, user_id: str) -> bool:
        return bool(self.sockets.get(user_id)) or bool(self.where.get(user_id))

    def online_user_ids(self) -> set[str]:
        """Everyone with an open socket on any worker (this one included)."""
        return {uid for uid, socks in self.sockets.items() if socks} | set(self.where)

    def connected_devices(self, user_id: str) -> set[str | None]:
        """Device ids with an open socket right now (v5.2 push: those devices get no notification)."""
        devs = set(self.sockets.get(user_id, {}).values())
        for w in self.where.get(user_id, ()):
            devs |= self.remote.get(w, {}).get(user_id, frozenset())
        return devs

    async def _push(self, user_id: str, ws: WebSocket, event: dict) -> None:
        """N5-A3-1: one event waits at most `send_timeout` seconds on one socket. A socket that does not take it in
        that time has stopped reading: it is cut off (every later event skips it at once) and closed in the
        background, so the sender, the presence fan-out and the sweeper go on. The app behind it, if there is one,
        reconnects and fetches what it missed, as after any dropped connection."""
        if ws in self._cut:
            return
        try:
            async with asyncio.timeout(self.send_timeout):
                await ws.send_json(event)
        except TimeoutError:
            self._cut.add(ws)
            log.warning("a socket of %s did not take an event in %.0f s: cut off", user_id, self.send_timeout)
            self._close_in_background(user_id, ws, CUT_OFF_CODE)
        except Exception:  # noqa: BLE001  (socket closing; cleanup happens on disconnect)
            log.debug("dropping event for %s", user_id)

    async def _send_local(self, user_id: str, event: dict) -> None:
        for ws in list(self.sockets.get(user_id, {})):
            await self._push(user_id, ws, event)

    async def _send_device_local(self, user_id: str, device_id: str | None, event: dict) -> None:
        for ws, dev in list(self.sockets.get(user_id, {}).items()):
            if dev == device_id:
                await self._push(user_id, ws, event)

    async def send(self, user_id: str, event: dict) -> None:
        await self._send_local(user_id, event)
        for w in list(self.where.get(user_id, ())):
            self._enqueue(w, {"op": "send", "us": [user_id], "e": event})

    async def send_device(self, user_id: str, device_id: str | None, event: dict) -> None:
        """Only to the sockets of one device of the user."""
        await self._send_device_local(user_id, device_id, event)
        for w in list(self.where.get(user_id, ())):
            if device_id in self.remote.get(w, {}).get(user_id, ()):
                self._enqueue(w, {"op": "dev", "u": user_id, "d": device_id, "e": event})

    async def send_envelopes(self, user_id: str, build: Callable[[str | None], dict]) -> None:
        """Every socket of the user gets `build(device_id)` — the event with that device's own envelope.
        A pre-v5 phone socket (no device) gets `build(None)`."""
        cache: dict[str | None, dict] = {}
        for ws, dev in list(self.sockets.get(user_id, {}).items()):
            if dev not in cache:
                cache[dev] = build(dev)
            await self._push(user_id, ws, cache[dev])
        for w in list(self.where.get(user_id, ())):
            devs = _devices(self.remote.get(w, {}).get(user_id, ()))
            if devs:
                evs = [[d, cache[d] if d in cache else cache.setdefault(d, build(d))] for d in devs]
                self._enqueue(w, {"op": "env", "u": user_id, "ev": evs})

    async def close_user(self, user_id: str, code: int = 4401, *, keep_device: str | None = None) -> None:
        """Closes every socket of the user (their tokens were just invalidated, e.g. by the emergency wipe or "sign
        out everywhere"). `keep_device`: leave that device's sockets open (night 2: the phone that just re-registered
        its identity gets its new token in the HTTP answer; a 4401 racing ahead of it would make the app sign out)."""
        await self._close_user_local(user_id, code, keep_device)
        self._enqueue(None, {"op": "close", "u": user_id, "c": code, "k": keep_device})

    async def _close_user_local(self, user_id: str, code: int, keep_device: str | None) -> None:
        for ws, dev in list(self.sockets.get(user_id, {}).items()):
            if keep_device is not None and dev == keep_device:
                continue
            await self._close(user_id, ws, code)

    async def close_stale_phone(self, user_id: str, current: int, code: int = 4401) -> None:
        """N2-V1: close the user's phone and sign-in sockets opened with a phone token version older than `current`
        (the identity was re-registered, or a new sign-in replaced the phone's session). A socket opened with the
        current version — the registering app reconnecting with its new token — is left alone."""
        await self._close_stale_local(user_id, current, code)
        self._enqueue(None, {"op": "stale", "u": user_id, "v": current, "c": code})

    async def _close_stale_local(self, user_id: str, current: int, code: int) -> None:
        for ws in list(self.sockets.get(user_id, {})):
            v = self.phone_versions.get(ws)
            if v is not None and v != current:
                await self._close(user_id, ws, code)

    async def close_device(self, user_id: str, device_id: str, code: int = 4401) -> None:
        """Closes the sockets of one device of the user (N2-M1: it was just removed; its token is dead)."""
        await self._close_device_local(user_id, device_id, code)
        self._enqueue(None, {"op": "cdev", "u": user_id, "d": device_id, "c": code})

    async def _close_device_local(self, user_id: str, device_id: str, code: int) -> None:
        for ws, dev in list(self.sockets.get(user_id, {}).items()):
            if dev == device_id:
                await self._close(user_id, ws, code)

    async def _close_quietly(self, user_id: str, ws: WebSocket, code: int) -> None:
        try:
            await ws.close(code=code)
        except Exception:  # noqa: BLE001  (already closing)
            log.debug("socket of %s already closed", user_id)

    def _close_in_background(self, user_id: str, ws: WebSocket, code: int) -> asyncio.Task:
        task = asyncio.ensure_future(self._close_quietly(user_id, ws, code))
        self._closing.add(task)
        task.add_done_callback(self._closing.discard)
        return task

    async def _close(self, user_id: str, ws: WebSocket, code: int) -> None:
        """N5-A3-1: the close frame of a socket that does not read sits behind the same full buffer as its events,
        so a close is waited for `send_timeout` seconds and then left to finish on its own. Signing out everywhere,
        a ban or a wipe must not be held by the one socket they are meant to end."""
        await asyncio.wait({self._close_in_background(user_id, ws, code)}, timeout=self.send_timeout)

    async def send_many(self, user_ids, event: dict) -> None:
        targets = set(user_ids)
        if self.bus is None:
            await asyncio.gather(*(self.send(uid, event) for uid in targets))
            return
        await asyncio.gather(*(self._send_local(uid, event) for uid in targets))
        per_worker: dict[str, list[str]] = {}
        for uid in targets:
            for w in self.where.get(uid, ()):
                per_worker.setdefault(w, []).append(uid)
        for w, uids in per_worker.items():
            self._enqueue(w, {"op": "send", "us": sorted(uids), "e": event})


hub = Hub()
