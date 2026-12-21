"""Running Hey as several worker processes / machines (night 3, docs/SCALING.md).

Off by default. With REDIS_URL unset (the default) `configured_bus()` is None, nothing here runs, no new package is
imported, and the server behaves exactly as one process always has. With REDIS_URL set, the realtime hub
(app/realtime.py) joins the other workers through Redis, and the helpers below share counters between them.

The helpers are for code outside the hub (rate limits in app/security.py, the sweeper in app/lifecycle.py):
  - `await shared_hit(key, limit, window)` -> True / False from the shared counter, or None when there is no shared
    backend (or it is unreachable): the caller then counts locally, exactly as it does today;
  - `await take_slot(key, limit, stale)` / `await release_slot(key, token)`;
  - `await lead(name, ttl)` -> True if this worker should do the job `name` now (always True with one process)."""

from __future__ import annotations

import logging
import os
import secrets
import socket
import time

from .bus import Bus, MemoryBroker, MemoryBus

log = logging.getLogger("hey.scale")

__all__ = ["Bus", "MemoryBroker", "MemoryBus", "active", "activate", "configured_bus", "lead", "make_worker_id",
           "redis_url", "release_slot", "shared_hit", "take_slot"]


def redis_url() -> str:
    """REDIS_URL from the environment (app/config.py has already copied a .env file into it)."""
    return os.getenv("REDIS_URL", "").strip()


def redis_prefix() -> str:
    return os.getenv("REDIS_PREFIX", "hey").strip() or "hey"


def make_worker_id() -> str:
    """Unique per process start: host, pid and a random tail (a restarted worker is a new worker)."""
    host = socket.gethostname().split(".")[0][:24] or "host"
    return f"{host}-{os.getpid()}-{secrets.token_hex(3)}"


def configured_bus() -> Bus | None:
    """A new bus for this process, or None for single-process mode (REDIS_URL unset)."""
    url = redis_url()
    if not url:
        return None
    try:
        import redis.asyncio  # noqa: F401, PLC0415
    except ImportError as e:
        raise RuntimeError("REDIS_URL is set, but the 'redis' package is not installed. Run: pip install \"redis>=5\" "
                           "(or unset REDIS_URL to run as one process).") from e
    from .redis_bus import RedisBus  # noqa: PLC0415

    return RedisBus(url, make_worker_id(), prefix=redis_prefix())


_active: Bus | None = None


def activate(bus: Bus | None) -> None:
    """Set by the hub when it starts (and cleared when it stops): the bus the helpers below use."""
    global _active
    _active = bus


def active() -> Bus | None:
    return _active


_last_warning = 0.0


def _degraded(what: str, err: BaseException) -> None:
    """The shared backend failed: say so at most once a minute, and let the caller fall back to counting locally."""
    global _last_warning
    now = time.monotonic()
    if now - _last_warning > 60:
        _last_warning = now
        log.warning("shared %s unavailable (%s: %s); counting in this process only until it is back", what, type(err).__name__, err)


async def shared_hit(key: str, limit: int, window: float) -> bool | None:
    bus = _active
    if bus is None:
        return None
    try:
        return await bus.window_hit(key, limit, window)
    except Exception as e:  # noqa: BLE001
        _degraded("rate limit", e)
        return None


async def take_slot(key: str, limit: int, stale: float) -> str | bool | None:
    """A token (taken), False (full), or None (no shared backend: count locally)."""
    bus = _active
    if bus is None:
        return None
    try:
        tok = await bus.slot_take(key, limit, stale)
    except Exception as e:  # noqa: BLE001
        _degraded("slot counter", e)
        return None
    return tok if tok is not None else False


async def release_slot(key: str, token: str) -> None:
    bus = _active
    if bus is None:
        return
    try:
        await bus.slot_release(key, token)
    except Exception as e:  # noqa: BLE001  (the slot goes stale and frees itself)
        _degraded("slot counter", e)


async def lead(name: str, ttl: float) -> bool:
    """True if this worker should run job `name` now. One process: always. Redis unreachable: False (better that a
    periodic job waits a pass than that every worker runs it at once)."""
    bus = _active
    if bus is None:
        return True
    try:
        return await bus.lead(name, ttl)
    except Exception as e:  # noqa: BLE001
        _degraded("lease", e)
        return False
