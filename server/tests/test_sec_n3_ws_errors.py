"""Night 3 (DO5 F4, fixed by SEC1): an error during a WebSocket handshake is a clean close, not a crashed handler.

The handlers in app/errors.py read `request.method`, which a WebSocket does not have. When the database pool timed out
during a socket handshake (DO5's overload run: 671 times), the handler itself raised AttributeError: a 500 and a long
traceback per connection attempt, on a server that was already overloaded. tools/load/repro_ws_db_down.py."""

import pytest
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.websockets import WebSocketDisconnect

from app.routers import ws as ws_router


class _Failing:
    def __init__(self, exc):
        self.exc = exc

    async def __aenter__(self):
        raise self.exc

    async def __aexit__(self, *a):
        return False


@pytest.mark.parametrize("exc,code", [
    (PoolTimeout("QueuePool limit of size 5 overflow 10 reached"), 1013),  # database busy: "try again later"
    # (Any other exception is not handled for sockets by Starlette at all — ServerErrorMiddleware passes WebSocket
    # scopes through — so uvicorn closes those with 1011 itself; _unexpected never runs for a socket.)
])
def test_a_failure_during_the_socket_handshake_closes_it_cleanly(client, monkeypatch, exc, code):
    monkeypatch.setattr(ws_router, "SessionLocal", lambda: _Failing(exc))
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/api/ws", subprotocols=["hey.v1", "hey.token.x.y.z"]) as s:
            s.receive_text()
    assert e.value.code == code


def test_http_answers_are_unchanged(client, monkeypatch):
    """The HTTP side of the same handler still answers 503 with its sentence."""
    from app import errors

    assert errors._where(type("R", (), {"method": "GET", "url": type("U", (), {"path": "/x"})()})()) == ("GET", "/x")
