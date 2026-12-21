"""Night 3: the cap on sockets still waiting to authenticate counts an IPv6 client by its /64.

N2-W3 capped those sockets at PENDING_PER_ADDRESS per client address. An IPv6 connection is handed a whole /64 and
can use any of its 2^64 addresses, so counting single IPv6 addresses let one client hold PENDING_TOTAL (500) bare
sockets by changing the last bits — and with the process-wide total full, nobody else's message-auth socket got
in. The address now goes through security.client_key (the /64, as the HTTP rate limits count it since night 3)."""

import contextlib

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from app.routers import ws as ws_mod


def _bare_sockets(addresses) -> int:
    """Opens a token-less socket from each address and holds them all; returns how many were refused."""
    refused = 0
    with contextlib.ExitStack() as stack:
        for addr in addresses:
            c = TestClient(app, client=(addr, 50000))
            try:
                stack.enter_context(c.websocket_connect("/api/ws"))
            except WebSocketDisconnect as e:
                assert e.code == 4429
                refused += 1
    return refused


def test_one_ipv6_64_cannot_get_past_the_per_address_cap(client):
    n = ws_mod.PENDING_PER_ADDRESS + 1
    refused = _bare_sockets([f"2001:db8:1:2::{i + 1:x}" for i in range(n)])
    assert refused >= 1, f"{n} bare sockets from one /64 were all held open"
    assert ws_mod._pending == {}


def test_different_ipv6_networks_are_counted_apart(client):
    n = ws_mod.PENDING_PER_ADDRESS + 1
    assert _bare_sockets([f"2001:db8:{i + 1:x}::1" for i in range(n)]) == 0
    assert ws_mod._pending == {}
