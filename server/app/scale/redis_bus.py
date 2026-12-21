"""The Redis bus (REDIS_URL set): workers in several processes and on several machines share one Redis.

Only `redis` (redis-py >= 5, its asyncio client) is needed, and only when REDIS_URL is set; it is imported here, so a
server without it never notices. Everything lives under one prefix (REDIS_PREFIX, default "hey") so several
deployments can share a Redis:

  {p}:bus:all             pub/sub — messages for every worker (presence, closing sockets, heartbeats)
  {p}:bus:w:<worker>      pub/sub — one worker's inbox (events for the sockets it holds)
  {p}:rl:<key>            sorted set — a sliding-window rate limit (score = time of the hit)
  {p}:slot:<key>          sorted set — taken slots (score = when taken; stale ones are ignored and swept)
  {p}:lease:<name>        string — which worker holds a lease, with a TTL

No Lua: counters are MULTI/EXEC transactions (add, then count, then take the hit back if it was one too many), so
any Redis-compatible server works, including managed ones that restrict scripting. Two hits racing for the last
place can both be refused (never both allowed): the error is always on the safe side.

Clocks: scores are wall-clock seconds (`time.time()`) of the worker that writes them. Machines behind one load
balancer agree to well under a second (NTP), and every window here is at least a minute, except the pending-socket
slots (60 s staleness for a socket that lives at most a few seconds)."""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
import time

from .bus import Bus, Handler, Outgoing

log = logging.getLogger("hey.scale")

RECONNECT_SECONDS = (0.5, 1, 2, 5)  # back-off while Redis is unreachable; then every 5 s


class RedisBus(Bus):
    def __init__(self, url: str, worker_id: str, prefix: str = "hey", client=None) -> None:
        """`client`: an existing redis.asyncio client (tests pass a fakeredis one)."""
        if client is None:
            import redis.asyncio as aioredis  # noqa: PLC0415  (optional dependency: only with REDIS_URL)

            client = aioredis.from_url(url, decode_responses=True, health_check_interval=30)
        self.r = client
        self.worker_id = worker_id
        self.prefix = prefix
        self.all_channel = f"{prefix}:bus:all"
        self.inbox = f"{prefix}:bus:w:{worker_id}"
        self._ids = itertools.count(1)
        self._task: asyncio.Task | None = None
        self._ready = asyncio.Event()

    def _inbox_of(self, worker_id: str) -> str:
        return f"{self.prefix}:bus:w:{worker_id}"

    # ---- messages ------------------------------------------------------------------------------------------

    async def start(self, handler: Handler) -> None:
        self._ready.clear()
        self._task = asyncio.get_running_loop().create_task(self._listen(handler), name=f"hey-redis-bus-{self.worker_id}")
        # Wait (briefly) for the subscription, so a message published right after start() is not missed.
        try:
            await asyncio.wait_for(self._ready.wait(), timeout=5)
        except asyncio.TimeoutError:
            log.warning("redis bus: not subscribed yet (Redis unreachable?); retrying in the background")

    async def _listen(self, handler: Handler) -> None:
        attempt = 0
        first = True
        while True:
            pubsub = self.r.pubsub(ignore_subscribe_messages=True)
            try:
                await pubsub.subscribe(self.all_channel, self.inbox)
                self._ready.set()
                if not first:
                    log.warning("redis bus: reconnected")
                    # Messages may have been lost while we were away: the hub asks everyone for a fresh picture.
                    await handler({"op": "_reconnected"})
                first, attempt = False, 0
                while True:
                    m = await pubsub.get_message(timeout=1.0)
                    if m is None or m.get("type") != "message":
                        continue
                    try:
                        msg = json.loads(m["data"])
                    except (TypeError, ValueError):
                        log.debug("redis bus: not JSON on %s", m.get("channel"))
                        continue
                    try:
                        await handler(msg)
                    except Exception:  # noqa: BLE001
                        log.exception("bus message failed")
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001  (connection lost: back off and subscribe again)
                delay = RECONNECT_SECONDS[min(attempt, len(RECONNECT_SECONDS) - 1)]
                attempt += 1
                log.warning("redis bus: %s; reconnecting in %ss", type(e).__name__, delay)
                await asyncio.sleep(delay)
            finally:
                try:
                    await pubsub.aclose()
                except Exception:  # noqa: BLE001
                    pass

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        try:
            await self.r.aclose()
        except Exception:  # noqa: BLE001
            pass

    async def publish(self, batch: list[Outgoing]) -> None:
        if not batch:
            return
        async with self.r.pipeline(transaction=False) as p:  # one connection, so the order is kept
            for target, msg in batch:
                p.publish(self.all_channel if target is None else self._inbox_of(target), json.dumps(msg, separators=(",", ":")))
            await p.execute()

    # ---- counters ------------------------------------------------------------------------------------------

    async def _zwindow(self, key: str, limit: int, window: float) -> str | None:
        now = time.time()
        member = f"{self.worker_id}:{next(self._ids)}"
        async with self.r.pipeline(transaction=True) as p:
            p.zremrangebyscore(key, "-inf", now - window)
            p.zadd(key, {member: now})
            p.zcard(key)
            p.pexpire(key, int(window * 1000) + 1000)
            _, _, n, _ = await p.execute()
        if n > limit:
            await self.r.zrem(key, member)
            return None
        return member

    async def window_hit(self, key: str, limit: int, window: float) -> bool:
        return await self._zwindow(f"{self.prefix}:rl:{key}", limit, window) is not None

    async def slot_take(self, key: str, limit: int, stale: float) -> str | None:
        return await self._zwindow(f"{self.prefix}:slot:{key}", limit, stale)

    async def slot_release(self, key: str, token: str) -> None:
        await self.r.zrem(f"{self.prefix}:slot:{key}", token)

    # ---- lease ---------------------------------------------------------------------------------------------

    async def lead(self, name: str, ttl: float) -> bool:
        key, ms = f"{self.prefix}:lease:{name}", max(1, int(ttl * 1000))
        if await self.r.set(key, self.worker_id, nx=True, px=ms):
            return True
        from redis.exceptions import WatchError  # noqa: PLC0415

        async with self.r.pipeline(transaction=True) as p:
            try:
                await p.watch(key)
                if await p.get(key) != self.worker_id:
                    await p.unwatch()
                    return False
                p.multi()
                p.pexpire(key, ms)
                await p.execute()
                return True
            except WatchError:  # it changed hands between the read and the renewal
                return False
