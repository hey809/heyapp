"""The interface between one Hey worker process and the others (night 3, docs/SCALING.md).

A `Bus` gives a worker four things:
  1. messages: `publish` a batch of JSON-able dicts, each to one worker's inbox or to every worker; `start` calls a
     handler for every message that reaches this worker, one at a time, in the order the bus received them;
  2. sliding-window counters shared by every worker (`window_hit`) — the rate limits;
  3. slots shared by every worker (`slot_take` / `slot_release`) — counted resources that a crashed worker must not
     leak for ever, such as sockets that have not authenticated yet;
  4. a named lease (`lead`) — "only one worker runs the sweeper".

Two implementations: `MemoryBus` here (several workers inside ONE process, sharing a `MemoryBroker` — the tests, and
a model of what Redis does), and `RedisBus` in redis_bus.py (REDIS_URL set; real processes and machines).
With no bus at all — REDIS_URL unset, the default — nothing in this package runs and the server is one process,
exactly as before."""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable

log = logging.getLogger("hey.scale")

Handler = Callable[[dict], Awaitable[None]]
# (target worker id, or None for every worker; message). A worker also receives its own broadcasts: callers skip them.
Outgoing = tuple[str | None, dict]


class Bus:
    """What a bus must provide. `worker_id` is unique per process start (never reused after a restart)."""

    worker_id: str

    async def start(self, handler: Handler) -> None:
        raise NotImplementedError

    async def stop(self) -> None:
        raise NotImplementedError

    async def publish(self, batch: list[Outgoing]) -> None:
        """Sends the messages in order. Raises on a transport error (the caller logs and carries on)."""
        raise NotImplementedError

    async def window_hit(self, key: str, limit: int, window: float) -> bool:
        """One hit on `key`; False (and the hit is not counted) if `limit` hits are already inside `window` s."""
        raise NotImplementedError

    async def slot_take(self, key: str, limit: int, stale: float) -> str | None:
        """Takes one of `limit` slots on `key`; a token to release it with, or None if all are taken. A slot not
        released within `stale` seconds (its worker died) is free again."""
        raise NotImplementedError

    async def slot_release(self, key: str, token: str) -> None:
        raise NotImplementedError

    async def lead(self, name: str, ttl: float) -> bool:
        """Takes or renews the lease `name` for `ttl` seconds. True while this worker holds it."""
        raise NotImplementedError


# ---- in memory ------------------------------------------------------------------------------------------------

class MemoryBroker:
    """What Redis is to the RedisBus: shared by the MemoryBus of every worker in this process."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.inboxes: dict[str, asyncio.Queue] = {}
        self.windows: dict[str, deque] = {}
        self.slots: dict[str, dict[str, float]] = {}
        self.leases: dict[str, tuple[str, float]] = {}
        self.drop: Callable[[str, dict], bool] | None = None  # tests: return True to lose a message on the way
        self._ids = itertools.count(1)


class MemoryBus(Bus):
    def __init__(self, broker: MemoryBroker, worker_id: str) -> None:
        self.broker, self.worker_id = broker, worker_id
        self._task: asyncio.Task | None = None

    async def start(self, handler: Handler) -> None:
        q: asyncio.Queue = asyncio.Queue()
        self.broker.inboxes[self.worker_id] = q

        async def pump() -> None:
            while True:
                msg = await q.get()
                try:
                    await handler(msg)
                except Exception:  # noqa: BLE001  (one bad message must not stop the worker)
                    log.exception("bus message failed")

        self._task = asyncio.get_running_loop().create_task(pump(), name=f"hey-bus-{self.worker_id}")

    async def stop(self) -> None:
        self.broker.inboxes.pop(self.worker_id, None)
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def publish(self, batch: list[Outgoing]) -> None:
        for target, msg in batch:
            for wid, q in list(self.broker.inboxes.items()):
                if target is not None and wid != target:
                    continue
                if self.broker.drop and self.broker.drop(wid, msg):
                    continue
                q.put_nowait(json.loads(json.dumps(msg)))  # what Redis carries: JSON, a copy per worker

    async def window_hit(self, key: str, limit: int, window: float) -> bool:
        now = self.broker.clock()
        q = self.broker.windows.setdefault(key, deque())
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True

    async def slot_take(self, key: str, limit: int, stale: float) -> str | None:
        now = self.broker.clock()
        slots = self.broker.slots.setdefault(key, {})
        for tok in [t for t, at in slots.items() if now - at > stale]:
            del slots[tok]
        if len(slots) >= limit:
            return None
        tok = f"{self.worker_id}:{next(self.broker._ids)}"
        slots[tok] = now
        return tok

    async def slot_release(self, key: str, token: str) -> None:
        slots = self.broker.slots.get(key)
        if slots is not None:
            slots.pop(token, None)
            if not slots:
                self.broker.slots.pop(key, None)

    async def lead(self, name: str, ttl: float) -> bool:
        now = self.broker.clock()
        holder = self.broker.leases.get(name)
        if holder is None or holder[0] == self.worker_id or holder[1] <= now:
            self.broker.leases[name] = (self.worker_id, now + ttl)
            return True
        return False
