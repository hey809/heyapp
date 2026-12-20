"""Wave 3 — first audit M3 (docs/SECURITY-AUDIT.md): secrets in URLs.

Every current app opens the live socket as /api/ws?token=<JWT>, and the web app polls GET /api/devices/link/<id>, an
id that hands out a device token once approved. Both end up in logs: uvicorn writes every WebSocket handshake, query
string included, on its "uvicorn.error" logger at INFO — and --no-access-log does NOT switch that line off. Server
side, without breaking any installed app:
  - the token may come in `Sec-WebSocket-Protocol: hey.v1, hey.token.<JWT>` or as the first frame instead;
  - the link poll has a POST twin with the id in the body;
  - uvicorn's and our loggers blank out `token=` values and link ids, whatever the log level.
`?token=` and GET /link/{id} keep working until the apps have moved."""

import logging

import pytest
from e2ee_helpers import DeviceKeys, token_of
from starlette.websockets import WebSocketDisconnect
from test_two_phones import sign_in


def _me(client, h):
    return client.get("/api/me", headers=h).json()["id"]


@pytest.fixture(scope="module")
def user(client):
    return sign_in(client, "+919370000001", "Url Alpha", "urlalpha")


def _gets_presence_pong(ws):
    ws.send_json({"type": "ping"})
    while True:
        ev = ws.receive_json()
        if ev.get("type") == "pong":
            return True


def test_the_token_can_ride_in_the_websocket_subprotocol(client, user):
    with client.websocket_connect("/api/ws", subprotocols=["hey.v1", "hey.token." + token_of(user)]) as ws:
        assert ws.accepted_subprotocol == "hey.v1"  # never the token
        assert _gets_presence_pong(ws)


def test_a_bad_token_in_the_subprotocol_is_refused(client):
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/api/ws", subprotocols=["hey.v1", "hey.token.nonsense"]) as ws:
            ws.receive_json()
    assert e.value.code == 4401


def test_the_token_can_come_as_the_first_frame(client, user):
    with client.websocket_connect("/api/ws") as ws:
        ws.send_json({"type": "auth", "token": token_of(user)})
        assert ws.receive_json() == {"type": "auth_ok"}
        assert _gets_presence_pong(ws)


def test_a_first_frame_that_is_not_auth_closes_the_socket(client):
    with client.websocket_connect("/api/ws") as ws:
        ws.send_json({"type": "ping"})
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
    assert e.value.code == 4401


def test_the_query_token_still_works_for_current_apps(client, user):
    with client.websocket_connect(f"/api/ws?token={token_of(user)}") as ws:
        assert _gets_presence_pong(ws)


def test_the_link_poll_works_with_the_id_in_the_body(client, user):
    start = client.post("/api/devices/link/start", json={"name": "Chrome", "kind": "web", **DeviceKeys().public()}).json()
    r = client.post("/api/devices/link/status", json={"link_id": start["link_id"]})
    assert r.status_code == 200 and r.json()["status"] == "pending"
    assert client.post("/api/devices/link/status", json={"link_id": "nope"}).status_code == 404


def test_uvicorns_websocket_line_never_carries_the_token(caplog):
    """The exact line uvicorn's websockets protocol writes on accept (protocols/websockets/*_impl.py)."""
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    logging.getLogger("uvicorn.error").info('%s - "WebSocket %s" [accepted]', "203.0.113.9:5000", "/api/ws?token=eyJhbGc.eyJzdWIi.sig-xyz")
    line = caplog.records[-1].getMessage()
    assert "eyJ" not in line and "sig-xyz" not in line and "token=[redacted]" in line


def test_the_access_log_never_carries_a_link_id(caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.access")
    logging.getLogger("uvicorn.access").info('%s - "%s %s HTTP/%s" %d', "203.0.113.9:5000", "GET", "/api/devices/link/a1b2c3secret", "1.1", 200)
    logging.getLogger("uvicorn.access").info('%s - "%s %s HTTP/%s" %d', "203.0.113.9:5000", "POST", "/api/devices/link/start", "1.1", 200)
    lines = [r.getMessage() for r in caplog.records[-2:]]
    assert "a1b2c3secret" not in lines[0] and "/api/devices/link/[redacted]" in lines[0]
    assert "/api/devices/link/start" in lines[1]


def test_an_oversized_first_frame_is_refused(client, user):
    """N2-W3: an auth frame is a type and a JWT. A bigger one is closed at once, never parsed as JSON."""
    with client.websocket_connect("/api/ws") as ws:
        ws.send_text('{"type":"auth","token":"' + token_of(user) + '","pad":"' + "x" * 9000 + '"}')
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
    assert e.value.code == 4401


def test_pending_sockets_are_released_after_auth(client, user):
    """The per-address cap counts only sockets still waiting: 25 that authenticate one after another all get in."""
    for _ in range(25):
        with client.websocket_connect("/api/ws") as ws:
            ws.send_json({"type": "auth", "token": token_of(user)})
            assert ws.receive_json() == {"type": "auth_ok"}
    from app.routers import ws as ws_mod

    assert ws_mod._pending == {}
