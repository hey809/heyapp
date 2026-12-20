"""Live events over WebSocket. One server process keeps the open sockets in memory.
(To run several processes later, publish these events through Redis pub/sub instead.)

Sockets are keyed by (user, device) (PROTOCOL.md §5.3): a `message` / `group_message` event goes to every socket
of a user, each carrying the envelope addressed to that socket's device. Other events go to all of a user's sockets."""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Callable

from fastapi import WebSocket

log = logging.getLogger("hey.realtime")


class Hub:
    def __init__(self) -> None:
        self.sockets: dict[str, dict[WebSocket, str | None]] = defaultdict(dict)  # user_id -> {socket: device_id}
        self.lock = asyncio.Lock()

    async def add(self, user_id: str, ws: WebSocket, device_id: str | None = None) -> bool:
        """Returns True if this is the user's first open socket (they just came online)."""
        async with self.lock:
            first = not self.sockets[user_id]
            self.sockets[user_id][ws] = device_id
            return first

    async def remove(self, user_id: str, ws: WebSocket) -> bool:
        """Returns True if the user has no sockets left (they just went offline)."""
        async with self.lock:
            self.sockets[user_id].pop(ws, None)
            if not self.sockets[user_id]:
                self.sockets.pop(user_id, None)
                return True
            return False

    def is_online(self, user_id: str) -> bool:
        return bool(self.sockets.get(user_id))

    def connected_devices(self, user_id: str) -> set[str | None]:
        """Device ids with an open socket right now (v5.2 push: those devices get no notification)."""
        return set(self.sockets.get(user_id, {}).values())

    async def _push(self, user_id: str, ws: WebSocket, event: dict) -> None:
        try:
            await ws.send_json(event)
        except Exception:  # noqa: BLE001  (socket closing; cleanup happens on disconnect)
            log.debug("dropping event for %s", user_id)

    async def send(self, user_id: str, event: dict) -> None:
        for ws in list(self.sockets.get(user_id, {})):
            await self._push(user_id, ws, event)

    async def send_device(self, user_id: str, device_id: str | None, event: dict) -> None:
        """Only to the sockets of one device of the user."""
        for ws, dev in list(self.sockets.get(user_id, {}).items()):
            if dev == device_id:
                await self._push(user_id, ws, event)

    async def send_envelopes(self, user_id: str, build: Callable[[str | None], dict]) -> None:
        """Every socket of the user gets `build(device_id)` — the event with that device's own envelope.
        A pre-v5 phone socket (no device) gets `build(None)`."""
        cache: dict[str | None, dict] = {}
        for ws, dev in list(self.sockets.get(user_id, {}).items()):
            if dev not in cache:
                cache[dev] = build(dev)
            await self._push(user_id, ws, cache[dev])

    async def close_user(self, user_id: str, code: int = 4401, *, keep_device: str | None = None) -> None:
        """Closes every socket of the user (their tokens were just invalidated, e.g. by the emergency wipe or "sign
        out everywhere"). `keep_device`: leave that device's sockets open (night 2: the phone that just re-registered
        its identity gets its new token in the HTTP answer; a 4401 racing ahead of it would make the app sign out)."""
        for ws, dev in list(self.sockets.get(user_id, {}).items()):
            if keep_device is not None and dev == keep_device:
                continue
            await self._close(user_id, ws, code)

    async def close_device(self, user_id: str, device_id: str, code: int = 4401) -> None:
        """Closes the sockets of one device of the user (N2-M1: it was just removed; its token is dead)."""
        for ws, dev in list(self.sockets.get(user_id, {}).items()):
            if dev == device_id:
                await self._close(user_id, ws, code)

    async def _close(self, user_id: str, ws: WebSocket, code: int) -> None:
        try:
            await ws.close(code=code)
        except Exception:  # noqa: BLE001  (already closing)
            log.debug("socket of %s already closed", user_id)

    async def send_many(self, user_ids, event: dict) -> None:
        await asyncio.gather(*(self.send(uid, event) for uid in set(user_ids)))


hub = Hub()
