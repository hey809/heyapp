"""Fun Room presence over the WebSocket: join → snapshot, move → update, leave, non-members, disconnect cleanup."""

from test_two_phones import sign_in


def _next(ws, skip=("presence", "pong", "groups_changed")):
    """Next event that isn't background noise (presence timing differs between Starlette versions)."""
    while True:
        ev = ws.receive_json()
        if ev.get("type") not in skip:
            return ev


def _quiet(ws):
    """Asserts nothing (apart from noise) is waiting on the socket: a ping must come straight back as pong."""
    ws.send_json({"type": "ping"})
    ev = ws.receive_json()
    while ev.get("type") in ("presence", "groups_changed"):
        ev = ws.receive_json()
    assert ev == {"type": "pong"}, ev


def _connect(client, a_id, b_id, a, b):
    client.post("/api/requests", json={"to": b_id}, headers=a)
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    client.post(f"/api/requests/{rid}/accept", headers=b)


def _token(h):
    return h["Authorization"].split()[1]


def test_fun_room_join_move_leave(client):
    a = sign_in(client, "+919000000201", "Uma Pillai", "uma")
    b = sign_in(client, "+919000000202", "Vikram Sethi", "vikram")
    c = sign_in(client, "+919000000203", "Wasim Khan", "wasim")
    a_id = client.get("/api/me", headers=a).json()["id"]
    b_id = client.get("/api/me", headers=b).json()["id"]
    _connect(client, a_id, b_id, a, b)
    g = client.post("/api/groups", json={"name": "Lounge", "members": [b_id]}, headers=a).json()
    gid = g["id"]
    assert client.get(f"/api/groups/{gid}/world", headers=a).json() == []

    with client.websocket_connect(f"/api/ws?token={_token(a)}") as wsa, client.websocket_connect(f"/api/ws?token={_token(b)}") as wsb:
        # a joins: gets a snapshot with herself, then the update everyone in the room gets
        wsa.send_json({"type": "world_join", "group_id": gid, "x": 0.3, "y": 0.6, "emote": "idle"})
        snap = _next(wsa)
        assert snap["type"] == "world_snapshot" and snap["group_id"] == gid
        assert [u["id"] for u in snap["users"]] == [a_id]
        me = snap["users"][0]
        assert me["name"] == "Uma Pillai" and me["x"] == 0.3 and me["y"] == 0.6 and me["emote"] == "idle" and me["verified"] is True and me["has_avatar"] is False
        up = _next(wsa)
        assert up["type"] == "world_update" and up["user"]["id"] == a_id
        # b sees who is there before joining, then joins: snapshot has both; a is told
        assert [u["id"] for u in client.get(f"/api/groups/{gid}/world", headers=b).json()] == [a_id]
        wsb.send_json({"type": "world_join", "group_id": gid, "x": 0.7, "y": 0.5, "emote": "hello"})
        snap = _next(wsb)
        assert snap["type"] == "world_snapshot" and {u["id"] for u in snap["users"]} == {a_id, b_id}
        assert _next(wsb)["user"]["id"] == b_id
        ev = _next(wsa)
        assert ev["type"] == "world_update" and ev["group_id"] == gid and ev["user"]["id"] == b_id and ev["user"]["emote"] == "hello" and ev["user"]["name"] == "Vikram Sethi"
        # b moves and waves: a gets the update
        wsb.send_json({"type": "world_move", "group_id": gid, "x": 0.25, "y": 0.9, "emote": "wave"})
        ev = _next(wsa)
        assert ev["type"] == "world_update" and ev["user"] == {"id": b_id, "name": "Vikram Sethi", "has_avatar": False, "verified": True, "x": 0.25, "y": 0.9, "emote": "wave"}
        _next(wsb)  # b's own echo
        # malformed input is ignored silently: out of range, unknown emote, wrong types, missing group
        for bad in [
            {"type": "world_move", "group_id": gid, "x": 1.5, "y": 0.5, "emote": "idle"},
            {"type": "world_move", "group_id": gid, "x": 0.5, "y": -0.1, "emote": "idle"},
            {"type": "world_move", "group_id": gid, "x": 0.5, "y": 0.5, "emote": "moonwalk"},
            {"type": "world_move", "group_id": gid, "x": "0.5", "y": 0.5, "emote": "idle"},
            {"type": "world_move", "group_id": gid, "x": True, "y": 0.5, "emote": "idle"},
            {"type": "world_move", "group_id": 42, "x": 0.5, "y": 0.5, "emote": "idle"},
            {"type": "world_join", "x": 0.5, "y": 0.5, "emote": "idle"},
        ]:
            wsb.send_json(bad)
        _quiet(wsa)
        _quiet(wsb)
        users = {u["id"]: u for u in client.get(f"/api/groups/{gid}/world", headers=a).json()}
        assert users[b_id]["x"] == 0.25 and users[b_id]["emote"] == "wave" and len(users) == 2
        # b leaves: a is told, the room lists only a; b's own socket hears nothing more
        wsb.send_json({"type": "world_leave", "group_id": gid})
        ev = _next(wsa)
        assert ev == {"type": "world_leave", "group_id": gid, "user_id": b_id}
        _quiet(wsb)
        assert [u["id"] for u in client.get(f"/api/groups/{gid}/world", headers=a).json()] == [a_id]
        # moving without having joined does nothing
        wsb.send_json({"type": "world_move", "group_id": gid, "x": 0.5, "y": 0.5, "emote": "idle"})
        _quiet(wsa)
        assert len(client.get(f"/api/groups/{gid}/world", headers=a).json()) == 1
        # leaving twice is harmless
        wsb.send_json({"type": "world_leave", "group_id": gid})
        _quiet(wsa)

    # non-member: can't see the room, can't join it
    assert client.get(f"/api/groups/{gid}/world", headers=c).status_code == 404
    with client.websocket_connect(f"/api/ws?token={_token(c)}") as wsc:
        wsc.send_json({"type": "world_join", "group_id": gid, "x": 0.5, "y": 0.5, "emote": "idle"})
        _quiet(wsc)
    assert client.get(f"/api/groups/{gid}/world", headers=a).json() == []  # a's socket closed → she left too


def test_fun_room_disconnect_and_removal_cleanup(client):
    a = sign_in(client, "+919000000211", "Xavier D'Souza", "xavier")
    b = sign_in(client, "+919000000212", "Yamini Rao", "yamini")
    a_id = client.get("/api/me", headers=a).json()["id"]
    b_id = client.get("/api/me", headers=b).json()["id"]
    _connect(client, a_id, b_id, a, b)
    gid = client.post("/api/groups", json={"name": "Lounge 2", "members": [b_id]}, headers=a).json()["id"]

    with client.websocket_connect(f"/api/ws?token={_token(a)}") as wsa:
        wsa.send_json({"type": "world_join", "group_id": gid, "x": 0.5, "y": 0.5, "emote": "idle"})
        _next(wsa); _next(wsa)
        # b joins from one device and keeps a second socket open: closing the first one is not a leave
        with client.websocket_connect(f"/api/ws?token={_token(b)}") as wsb2:
            with client.websocket_connect(f"/api/ws?token={_token(b)}") as wsb:
                wsb.send_json({"type": "world_join", "group_id": gid, "x": 0.1, "y": 0.1, "emote": "idle"})
                _next(wsb); _next(wsb)
                assert _next(wsa)["user"]["id"] == b_id
                _next(wsb2)  # the other device hears the update too
            _quiet(wsa)
            assert {u["id"] for u in client.get(f"/api/groups/{gid}/world", headers=a).json()} == {a_id, b_id}
        # b's last socket closed → she leaves every room and a is told
        ev = _next(wsa)
        assert ev == {"type": "world_leave", "group_id": gid, "user_id": b_id}
        assert [u["id"] for u in client.get(f"/api/groups/{gid}/world", headers=a).json()] == [a_id]

        # b joins again, then the admin removes her from the group: she is out of the room at once
        with client.websocket_connect(f"/api/ws?token={_token(b)}") as wsb:
            wsb.send_json({"type": "world_join", "group_id": gid, "x": 0.2, "y": 0.2, "emote": "idle"})
            _next(wsb); _next(wsb)
            _next(wsa)
            assert client.post(f"/api/groups/{gid}/members/{b_id}/remove", headers=a).json()["ok"]
            ev = _next(wsa)
            assert ev == {"type": "world_leave", "group_id": gid, "user_id": b_id}
            # ...and she can't move in it any more
            wsb.send_json({"type": "world_move", "group_id": gid, "x": 0.3, "y": 0.3, "emote": "idle"})
            _quiet(wsa)
        assert client.get(f"/api/groups/{gid}/world", headers=b).status_code == 404
        assert [u["id"] for u in client.get(f"/api/groups/{gid}/world", headers=a).json()] == [a_id]
        # a leaves the group herself: the room forgets her
        client.post(f"/api/groups/{gid}/leave", headers=a)
        assert client.get(f"/api/groups/{gid}/world", headers=a).status_code == 404
