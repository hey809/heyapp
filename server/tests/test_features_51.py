"""Hey 5.1 server features (FEATURES-5.1.md): disappearing messages (§1), pins (§4), emergency wipe (§5),
scheduled messages (§7) and the link resolver (§9). The sweeper is driven with `sweep_once(now)` so nothing sleeps;
the link resolver's network functions are replaced, so no test ever leaves the machine."""

from datetime import datetime, timedelta, timezone

import pytest
from e2ee_helpers import envelopes_from_bundles, group_send, link_web, my_device_id, register_phone, send, token_of
from test_two_phones import JPG, sign_in

from app.lifecycle import sweep_once

# ---- helpers ------------------------------------------------------------------------------------------


def _me(client, h):
    return client.get("/api/me", headers=h).json()["id"]


def _connect(client, a, b):
    client.post("/api/requests", json={"to": _me(client, b)}, headers=a)
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    assert client.post(f"/api/requests/{rid}/accept", headers=b).status_code == 200


def _next(ws, *want):
    while True:
        ev = ws.receive_json()
        if ev.get("type") in want:
            return ev


def _now():
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _t(s: str) -> datetime:
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _sweep(client, now):
    return client.portal.call(sweep_once, now)


def _db(client, fn):
    """Run `fn(session)` (async) on the app's event loop."""
    from app.db import SessionLocal

    async def run():
        async with SessionLocal() as s:
            return await fn(s)

    return client.portal.call(run)


def _group_post(client, h, gid, deliver_at=None):
    from_dev = my_device_id(client, h)
    bundles = client.get(f"/api/groups/{gid}/keys", headers=h).json()
    body = {"kind": "text", "envelopes": envelopes_from_bundles(bundles, from_dev)}
    if deliver_at:
        body["deliver_at"] = deliver_at
    return client.post(f"/api/groups/{gid}/messages", json=body, headers=h)


def _upload(client, h, to):
    r = client.post("/api/attachments", data={"to": to, "kind": "file"}, files={"file": ("a.bin", b"sealed-bytes", "application/octet-stream")}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _blob_exists(att_id):
    from app.config import settings

    return (settings.attachments_dir / att_id).exists()


# ---- §1 disappearing messages ----------------------------------------------------------------------------

def test_disappearing_messages_1to1_and_group(client):
    a = sign_in(client, "+919000005101", "Aarav Shah", "aarav51")
    b = sign_in(client, "+919000005102", "Bina Rao", "bina51")
    c = sign_in(client, "+919000005103", "Chetan Iyer", "chetan51")
    a_id, b_id, c_id = (_me(client, h) for h in (a, b, c))
    _connect(client, a, b)
    _connect(client, a, c)

    before = send(client, a, b_id).json()
    assert before["expires_at"] is None and before["scheduled"] is False and before["deliver_at"] is None

    # either person may change it; both get the event, `with` = the other person
    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as wa, client.websocket_connect(f"/api/ws?token={token_of(b)}") as wb:
        r = client.put(f"/api/conversations/{a_id}/disappearing", json={"seconds": 3600}, headers=b)
        assert r.status_code == 200 and r.json() == {"ok": True, "with": a_id, "seconds": 3600}
        assert _next(wa, "disappearing") == {"type": "disappearing", "with": b_id, "group_id": None, "seconds": 3600, "by": b_id}
        assert _next(wb, "disappearing") == {"type": "disappearing", "with": a_id, "group_id": None, "seconds": 3600, "by": b_id}
    assert client.put(f"/api/conversations/{a_id}/disappearing", json={"seconds": 42}, headers=b).status_code == 422
    assert client.put(f"/api/conversations/{b_id}/disappearing", json={"seconds": 300}, headers=c).status_code == 404  # not connected
    conv = {x["contact"]["id"]: x for x in client.get("/api/conversations", headers=a).json()}
    assert conv[b_id]["disappearing_seconds"] == 3600 and conv[c_id]["disappearing_seconds"] == 0

    # stamped at send: expires_at = created_at + seconds, on text and on a file (whose blob goes too)
    m1 = send(client, a, b_id).json()
    assert _t(m1["expires_at"]) - _t(m1["created_at"]) == timedelta(hours=1)
    att = _upload(client, b, a_id)
    m2 = send(client, b, a_id, "file", att).json()
    assert m2["expires_at"] and _blob_exists(att)
    assert client.get(f"/api/messages/{b_id}", headers=a).json()[-1]["expires_at"] == m2["expires_at"]
    # pin the soon-gone message: the pin goes with it
    assert client.post(f"/api/messages/{m1['id']}/pin", headers=b).status_code == 200

    stats = _sweep(client, _now() + timedelta(minutes=30))
    assert len(client.get(f"/api/messages/{b_id}", headers=a).json()) == 3
    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as wa, client.websocket_connect(f"/api/ws?token={token_of(b)}") as wb:
        stats = _sweep(client, _now() + timedelta(hours=1, minutes=1))
        assert stats["expired"] >= 2
        assert _next(wa, "expired") == {"type": "expired", "ids": [m1["id"], m2["id"]], "with": b_id}
        assert _next(wb, "expired") == {"type": "expired", "ids": [m1["id"], m2["id"]], "with": a_id}
        assert _next(wa, "pinned") == {"type": "pinned", "with": b_id, "message_id": None, "by": None}
    assert [m["id"] for m in client.get(f"/api/messages/{b_id}", headers=a).json()] == [before["id"]]  # the old one stays
    assert not _blob_exists(att)
    assert client.get(f"/api/attachments/{att}", headers=a).status_code == 404
    conv = {x["contact"]["id"]: x for x in client.get("/api/conversations", headers=b).json()}
    assert conv[a_id]["pinned_message_id"] is None

    async def envelopes_left(s):
        from sqlalchemy import select

        from app.models import Envelope

        return (await s.execute(select(Envelope.id).where(Envelope.message_id.in_([m1["id"], m2["id"]])))).all()

    assert _db(client, envelopes_left) == []

    # off again: no more stamps
    client.put(f"/api/conversations/{b_id}/disappearing", json={"seconds": 0}, headers=a)
    assert send(client, a, b_id).json()["expires_at"] is None

    # groups: admins only, via PATCH /api/groups/{id}
    g = client.post("/api/groups", json={"name": "Vanishing", "members": [b_id, c_id]}, headers=a).json()
    assert g["disappearing_seconds"] == 0 and g["pinned_message_id"] is None
    assert client.patch(f"/api/groups/{g['id']}", json={"disappearing_seconds": 300}, headers=b).status_code == 403
    assert client.patch(f"/api/groups/{g['id']}", json={"disappearing_seconds": 301}, headers=a).status_code == 422
    with client.websocket_connect(f"/api/ws?token={token_of(c)}") as wc:
        r = client.patch(f"/api/groups/{g['id']}", json={"disappearing_seconds": 300}, headers=a)
        assert r.status_code == 200 and r.json()["disappearing_seconds"] == 300
        assert _next(wc, "disappearing") == {"type": "disappearing", "with": None, "group_id": g["id"], "seconds": 300, "by": a_id}
        gm = group_send(client, b, g["id"]).json()
        assert _t(gm["expires_at"]) - _t(gm["created_at"]) == timedelta(minutes=5)
        assert _next(wc, "group_message")["message"]["expires_at"] == gm["expires_at"]
        _sweep(client, _now() + timedelta(minutes=6))
        assert _next(wc, "group_expired") == {"type": "group_expired", "group_id": g["id"], "ids": [gm["id"]]}
    assert [m["kind"] for m in client.get(f"/api/groups/{g['id']}/messages", headers=c).json()] == ["system"]


# ---- §4 pins ----------------------------------------------------------------------------------------------

def test_pins_1to1_and_group(client):
    a = sign_in(client, "+919000005111", "Deepa Nair", "deepa51")
    b = sign_in(client, "+919000005112", "Eshan Gupta", "eshan51")
    c = sign_in(client, "+919000005113", "Fatima Shaikh", "fatima51")
    a_id, b_id, c_id = (_me(client, h) for h in (a, b, c))
    _connect(client, a, b)
    _connect(client, a, c)
    m1 = send(client, a, b_id).json()
    m2 = send(client, b, a_id).json()

    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as wa, client.websocket_connect(f"/api/ws?token={token_of(b)}") as wb:
        r = client.post(f"/api/messages/{m1['id']}/pin", headers=b)  # either person
        assert r.status_code == 200 and r.json() == {"ok": True, "pinned_message_id": m1["id"]}
        assert _next(wa, "pinned") == {"type": "pinned", "with": b_id, "message_id": m1["id"], "by": b_id}
        assert _next(wb, "pinned") == {"type": "pinned", "with": a_id, "message_id": m1["id"], "by": b_id}
        # one pin per conversation: pinning another replaces it
        assert client.post(f"/api/messages/{m2['id']}/pin", headers=a).json()["pinned_message_id"] == m2["id"]
        assert _next(wb, "pinned")["message_id"] == m2["id"]
    for h, other in ((a, b_id), (b, a_id)):
        conv = {x["contact"]["id"]: x for x in client.get("/api/conversations", headers=h).json()}
        assert conv[other]["pinned_message_id"] == m2["id"]
    # unpinning a message that isn't the pinned one changes nothing
    assert client.delete(f"/api/messages/{m1['id']}/pin", headers=a).json()["pinned_message_id"] == m2["id"]
    # strangers can't pin or unpin
    assert client.post(f"/api/messages/{m1['id']}/pin", headers=c).status_code == 404
    assert client.delete(f"/api/messages/{m1['id']}/pin", headers=c).status_code == 404
    assert client.post("/api/messages/999999/pin", headers=a).status_code == 404
    with client.websocket_connect(f"/api/ws?token={token_of(b)}") as wb:
        assert client.delete(f"/api/messages/{m2['id']}/pin", headers=b).json() == {"ok": True, "pinned_message_id": None}
        assert _next(wb, "pinned") == {"type": "pinned", "with": a_id, "message_id": None, "by": b_id}
        # delete-for-everyone of the pinned message also removes the pin
        client.post(f"/api/messages/{m2['id']}/pin", headers=a)
        _next(wb, "pinned")
        assert client.delete(f"/api/messages/{m2['id']}", headers=b).status_code == 200
        assert _next(wb, "pinned") == {"type": "pinned", "with": a_id, "message_id": None, "by": b_id}
    assert client.post(f"/api/messages/{m2['id']}/pin", headers=a).status_code == 404  # deleted messages can't be pinned

    # groups: any member
    g = client.post("/api/groups", json={"name": "Pinboard", "members": [b_id, c_id]}, headers=a).json()
    gm1 = group_send(client, a, g["id"]).json()
    gm2 = group_send(client, c, g["id"]).json()
    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as wa:
        r = client.post(f"/api/groups/{g['id']}/messages/{gm1['id']}/pin", headers=b)
        assert r.status_code == 200 and r.json()["pinned_message_id"] == gm1["id"]
        assert _next(wa, "pinned") == {"type": "pinned", "group_id": g["id"], "message_id": gm1["id"], "by": b_id}
        client.post(f"/api/groups/{g['id']}/messages/{gm2['id']}/pin", headers=c)
        assert _next(wa, "pinned")["message_id"] == gm2["id"]
        assert client.get(f"/api/groups/{g['id']}", headers=a).json()["pinned_message_id"] == gm2["id"]
        assert [x for x in client.get("/api/groups", headers=b).json() if x["id"] == g["id"]][0]["pinned_message_id"] == gm2["id"]
        assert client.delete(f"/api/groups/{g['id']}/messages/{gm2['id']}/pin", headers=b).json()["pinned_message_id"] is None
        assert _next(wa, "pinned") == {"type": "pinned", "group_id": g["id"], "message_id": None, "by": b_id}
    other = client.post("/api/groups", json={"name": "Elsewhere"}, headers=c).json()
    assert client.post(f"/api/groups/{other['id']}/messages/{gm1['id']}/pin", headers=c).status_code == 404  # wrong group
    assert client.post(f"/api/groups/{g['id']}/messages/{gm1['id']}/pin", headers=sign_in(client, "+919000005114", "Gaurav Joshi", "gaurav51")).status_code == 404


# ---- §7 scheduled messages ---------------------------------------------------------------------------------

def test_scheduled_messages(client):
    a = sign_in(client, "+919000005121", "Hari Prasad", "hari51")
    b = sign_in(client, "+919000005122", "Indu Rao", "indu51")
    c = sign_in(client, "+919000005123", "Jaya Bose", "jaya51")
    a_id, b_id, c_id = (_me(client, h) for h in (a, b, c))
    _connect(client, a, b)
    _connect(client, a, c)
    first = send(client, b, a_id).json()

    # limits: at least ~1 minute ahead, at most 7 days
    assert send(client, a, b_id, extra={"deliver_at": _iso(_now() + timedelta(seconds=10))}).status_code == 400
    assert send(client, a, b_id, extra={"deliver_at": _iso(_now() + timedelta(days=8))}).status_code == 400
    far = send(client, a, b_id, extra={"deliver_at": _iso(_now() + timedelta(days=7) - timedelta(minutes=1))})
    assert far.status_code == 201
    assert client.delete(f"/api/messages/{far.json()['id']}", headers=a).status_code == 200

    when = _now() + timedelta(minutes=10)
    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as wa, client.websocket_connect(f"/api/ws?token={token_of(b)}") as wb:
        r = send(client, a, b_id, extra={"deliver_at": when.astimezone(timezone(timedelta(hours=5, minutes=30))).isoformat()})
        assert r.status_code == 201, r.text
        sched = r.json()
        assert sched["scheduled"] is True and abs(_t(sched["deliver_at"]) - when) < timedelta(milliseconds=1)
        ev = _next(wa, "message")["message"]  # the sender's devices see it
        assert ev["id"] == sched["id"] and ev["scheduled"] is True
        # the recipient gets nothing: their next message event is the normal message sent after it
        normal = send(client, a, b_id).json()
        assert _next(wb, "message")["message"]["id"] == normal["id"]

    # hidden from the recipient everywhere (list, preview, unread, read marks, pins, attachments)
    assert sched["id"] not in [m["id"] for m in client.get(f"/api/messages/{a_id}", headers=b).json()]
    mine = client.get(f"/api/messages/{b_id}", headers=a).json()
    assert [m for m in mine if m["id"] == sched["id"]][0]["scheduled"] is True
    conv_b = {x["contact"]["id"]: x for x in client.get("/api/conversations", headers=b).json()}[a_id]
    assert conv_b["last_message"]["id"] == normal["id"] and conv_b["unread"] == 1
    client.post("/api/messages/read", json={"with_user": a_id, "up_to": normal["id"]}, headers=b)
    assert client.post(f"/api/messages/{sched['id']}/pin", headers=b).status_code == 404
    assert client.post(f"/api/messages/{sched['id']}/pin", headers=a).status_code == 404  # not pinnable before delivery
    assert client.delete(f"/api/messages/{sched['id']}", headers=b).status_code == 404
    assert client.get("/api/messages/scheduled", headers=b).json() == []
    lst = client.get("/api/messages/scheduled", headers=a).json()
    assert [(x["id"], x["chat"], x["to"], x["group_id"]) for x in lst] == [(sched["id"], "direct", b_id, None)]
    assert lst[0]["envelope"]["dev"] == a_id and _t(lst[0]["deliver_at"]) == _t(sched["deliver_at"])
    # the SOS clock counts a scheduled message when it is created
    assert _t(client.get("/api/me/sos", headers=a).json()["last_sent_at"]) >= _t(sched["created_at"]) - timedelta(seconds=1)

    # the disappearing timer is applied at delivery
    client.put(f"/api/conversations/{b_id}/disappearing", json={"seconds": 300}, headers=a)
    assert _sweep(client, _now() + timedelta(minutes=5))["delivered"] == 0
    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as wa, client.websocket_connect(f"/api/ws?token={token_of(b)}") as wb:
        at = _now() + timedelta(minutes=11)
        assert _sweep(client, at)["delivered"] >= 1
        got = _next(wb, "message")["message"]
        assert got["id"] == sched["id"] and got["scheduled"] is False and got["deliver_at"] is None
        assert got["envelope"]["dev"] == b_id and _t(got["created_at"]) == at
        assert _t(got["expires_at"]) == at + timedelta(minutes=5) and got["read"] is False
        assert _next(wa, "message")["message"]["scheduled"] is False
    assert sched["id"] in [m["id"] for m in client.get(f"/api/messages/{a_id}", headers=b).json()]
    assert {x["contact"]["id"]: x for x in client.get("/api/conversations", headers=b).json()}[a_id]["unread"] == 1
    assert client.get("/api/messages/scheduled", headers=a).json() == []
    client.put(f"/api/conversations/{b_id}/disappearing", json={"seconds": 0}, headers=a)

    # cancel (DELETE before delivery): gone for good, only the sender's devices are told
    att = _upload(client, a, b_id)
    cancel = send(client, a, b_id, "file", att, extra={"deliver_at": _iso(_now() + timedelta(hours=1))}).json()
    assert client.get(f"/api/attachments/{att}", headers=b).status_code == 404  # not before delivery
    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as wa:
        r = client.delete(f"/api/messages/{cancel['id']}", headers=a)
        assert r.status_code == 200 and r.json()["deleted"] is True
        assert _next(wa, "deleted") == {"type": "deleted", "id": cancel["id"], "sender_id": a_id, "recipient_id": b_id}
    assert cancel["id"] not in [m["id"] for m in client.get(f"/api/messages/{b_id}", headers=a).json()]
    assert not _blob_exists(att)

    # send now
    later = send(client, a, b_id, extra={"deliver_at": _iso(_now() + timedelta(days=2))}).json()
    with client.websocket_connect(f"/api/ws?token={token_of(b)}") as wb:
        r = client.post(f"/api/messages/{later['id']}/send-now", headers=a)
        assert r.status_code == 200 and r.json()["scheduled"] is False and r.json()["envelope"]["dev"] == a_id
        assert _next(wb, "message")["message"]["id"] == later["id"]
    assert client.post(f"/api/messages/{later['id']}/send-now", headers=a).status_code == 404
    assert client.post(f"/api/messages/{first['id']}/send-now", headers=b).status_code == 404  # never was scheduled

    # if the sender may no longer reach the recipient at delivery time, it is dropped (sender told)
    gone = send(client, a, c_id, extra={"deliver_at": _iso(_now() + timedelta(minutes=2))}).json()
    client.post(f"/api/contacts/{a_id}/remove", headers=c)
    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as wa:
        _sweep(client, _now() + timedelta(minutes=3))
        assert _next(wa, "deleted")["id"] == gone["id"]

    # groups
    g = client.post("/api/groups", json={"name": "Later", "members": [b_id]}, headers=a).json()
    gs = _group_post(client, a, g["id"], _iso(_now() + timedelta(minutes=30)))
    assert gs.status_code == 201 and gs.json()["scheduled"] is True
    gs = gs.json()
    assert gs["id"] not in [m["id"] for m in client.get(f"/api/groups/{g['id']}/messages", headers=b).json()]
    assert gs["id"] in [m["id"] for m in client.get(f"/api/groups/{g['id']}/messages", headers=a).json()]
    gb = client.get(f"/api/groups/{g['id']}", headers=b).json()
    assert gb["unread"] == 0 and gb["last_message"]["kind"] == "system"
    assert [x["chat"] for x in client.get("/api/messages/scheduled", headers=a).json()] == ["group"]
    assert client.delete(f"/api/groups/{g['id']}/messages/{gs['id']}", headers=b).status_code == 404
    with client.websocket_connect(f"/api/ws?token={token_of(b)}") as wb:
        _sweep(client, _now() + timedelta(minutes=31))
        got = _next(wb, "group_message")["message"]
        assert got["id"] == gs["id"] and got["scheduled"] is False and got["envelope"]["dev"] == b_id
        gs2 = _group_post(client, a, g["id"], _iso(_now() + timedelta(hours=3))).json()
        r = client.post(f"/api/groups/{g['id']}/messages/{gs2['id']}/send-now", headers=a)
        assert r.status_code == 200 and r.json()["scheduled"] is False
        assert _next(wb, "group_message")["message"]["id"] == gs2["id"]
    gs3 = _group_post(client, a, g["id"], _iso(_now() + timedelta(hours=3))).json()
    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as wa:
        assert client.delete(f"/api/groups/{g['id']}/messages/{gs3['id']}", headers=a).status_code == 200
        assert _next(wa, "group_deleted") == {"type": "group_deleted", "group_id": g["id"], "id": gs3["id"]}
    assert client.get("/api/messages/scheduled", headers=a).json() == []


# ---- §5 emergency wipe (SOS) -------------------------------------------------------------------------------

def test_sos_settings_warning_wipe_and_checkin(client):
    a = sign_in(client, "+919000005131", "Kavya Iyer", "kavya51", register=False)
    a, _, a_keys = register_phone(client, a)
    b = sign_in(client, "+919000005132", "Lokesh Pal", "lokesh51")
    c = sign_in(client, "+919000005133", "Manoj Das", "manoj51")
    a_id, b_id, c_id = (_me(client, h) for h in (a, b, c))
    _connect(client, a, b)
    _connect(client, a, c)
    _connect(client, b, c)
    a_web, a_web_id, _, _ = link_web(client, a, a_keys)
    client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=a)

    assert client.get("/api/me/sos", headers=a).json() == {"after_seconds": 0, "last_sent_at": None, "wipe_at": None, "warned": False}
    assert client.get("/api/me", headers=a).json()["sos_wiped_at"] is None
    assert client.put("/api/me/sos", json={"after_seconds": 12345}, headers=a).status_code == 422
    r = client.put("/api/me/sos", json={"after_seconds": 86400}, headers=a_web)  # a linked browser may change it
    assert r.status_code == 200
    sos = r.json()
    assert sos["after_seconds"] == 86400 and sos["warned"] is False
    assert _t(sos["wipe_at"]) - _t(sos["last_sent_at"]) == timedelta(days=1)

    # data that must go (a's) and data that must stay (between b and c, b's group messages)
    ab = send(client, a, b_id).json()
    ba = send(client, b, a_id).json()
    a_file = _upload(client, a, b_id)
    ab_file = send(client, a, b_id, "file", a_file).json()
    b_file = _upload(client, b, c_id)
    bc = send(client, b, c_id, "file", b_file).json()
    unused = _upload(client, a, c_id)  # uploaded but never sent
    sched = send(client, a, c_id, extra={"deliver_at": _iso(_now() + timedelta(days=3))}).json()
    g = client.post("/api/groups", json={"name": "Crew", "members": [b_id, c_id]}, headers=a).json()
    client.post(f"/api/groups/{g['id']}/avatar", files={"file": ("g.jpg", JPG, "image/jpeg")}, headers=a)
    ga = group_send(client, a, g["id"]).json()
    gb = group_send(client, b, g["id"]).json()
    client.post(f"/api/messages/{ba['id']}/pin", headers=b)
    client.post(f"/api/groups/{g['id']}/messages/{ga['id']}/pin", headers=c)
    wipe_at = _t(client.get("/api/me/sos", headers=a).json()["wipe_at"])

    # warning when 25 % of the 1-day period is left (6 h)
    assert _sweep(client, wipe_at - timedelta(hours=7))["sos_warned"] == 0
    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as wa:
        assert _sweep(client, wipe_at - timedelta(hours=5))["sos_warned"] == 1
        assert _t(_next(wa, "sos_warning")["wipe_at"]) == wipe_at
    assert client.get("/api/me/sos", headers=a).json()["warned"] is True
    assert _sweep(client, wipe_at - timedelta(hours=4))["sos_warned"] == 0  # once per period

    # the wipe
    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as wa, \
            client.websocket_connect(f"/api/ws?token={token_of(b)}") as wb, \
            client.websocket_connect(f"/api/ws?token={token_of(c)}") as wc:
        assert _sweep(client, wipe_at + timedelta(minutes=1))["sos_wiped"] == 1
        assert _next(wa, "sos_wiped") == {"type": "sos_wiped"}
        assert _next(wb, "contacts_changed")["type"] == "contacts_changed"
        assert _next(wc, "groups_changed")["type"] == "groups_changed"
        assert _next(wb, "pinned") == {"type": "pinned", "with": a_id, "message_id": None, "by": None}

    # every token of a is dead; the browser is revoked; the phone's keys left the bundle
    assert client.get("/api/me", headers=a).status_code == 401
    assert client.get("/api/me", headers=a_web).status_code == 401
    assert client.get(f"/api/keys/{a_id}", headers=b).json()["devices"] == []

    # exactly the right rows went
    assert client.get(f"/api/messages/{a_id}", headers=b).json() == []
    assert [m["id"] for m in client.get(f"/api/messages/{c_id}", headers=b).json()] == [bc["id"]]
    assert client.get(f"/api/attachments/{b_file}", headers=c).status_code == 200
    gms = client.get(f"/api/groups/{g['id']}/messages", headers=c).json()
    assert gb["id"] in [m["id"] for m in gms] and ga["id"] not in [m["id"] for m in gms]
    assert client.get(f"/api/groups/{g['id']}", headers=b).json()["pinned_message_id"] is None
    assert client.get(f"/api/groups/{g['id']}/avatar", headers=b).status_code == 200  # group photo stays
    for att in (a_file, unused):
        assert not _blob_exists(att)
    assert _blob_exists(b_file)

    async def leftovers(s):
        from sqlalchemy import select

        from app.models import Attachment, Device, Envelope, Message

        msgs = (await s.execute(select(Message.id).where(Message.id.in_([ab["id"], ba["id"], ab_file["id"], sched["id"]])))).all()
        envs = (await s.execute(select(Envelope.id).where(Envelope.device_id.in_([a_id, a_web_id])))).all()
        others = (await s.execute(select(Envelope.id).where(Envelope.group_message_id == gb["id"]))).all()
        atts = (await s.execute(select(Attachment.id).where(Attachment.id.in_([a_file, unused])))).all()
        web = await s.get(Device, a_web_id)
        return msgs, envs, len(others), atts, web.revoked_at is not None, web.active

    msgs, envs, others, atts, revoked, active = _db(client, leftovers)
    assert msgs == [] and envs == [] and atts == [] and revoked and not active
    assert others == 2  # b's group message keeps the envelopes of b and c

    # account, profile and connections stay; the next sign-in shows when the wipe ran
    a2 = sign_in(client, "+919000005131", register=False, verify_all=False)
    me = client.get("/api/me", headers=a2).json()
    assert me["name"] == "Kavya Iyer" and me["has_avatar"] is True and me["sos_wiped_at"]
    assert {x["id"] for x in client.get("/api/contacts", headers=a2).json()} == {b_id, c_id}
    assert a_web_id not in [d["id"] for d in client.get("/api/devices", headers=a2).json()]
    a2, _, _ = register_phone(client, a2)  # fresh keys after the wipe
    assert send(client, a2, b_id).status_code == 201
    assert client.put("/api/me/sos", json={"after_seconds": 0}, headers=a2).json()["wipe_at"] is None

    # check-in ("I'm here") resets the clock and the warning
    d = sign_in(client, "+919000005134", "Neha Kulkarni", "neha51")
    client.put("/api/me/sos", json={"after_seconds": 3 * 86400}, headers=d)
    first = _t(client.get("/api/me/sos", headers=d).json()["wipe_at"])
    _sweep(client, first - timedelta(hours=23))
    assert client.get("/api/me/sos", headers=d).json()["warned"] is True
    r = client.post("/api/me/sos/checkin", headers=d).json()
    assert r["warned"] is False and _t(r["wipe_at"]) >= first
    _sweep(client, _now() + timedelta(days=1))
    assert client.get("/api/me", headers=d).status_code == 200 and client.get("/api/me/sos", headers=d).json()["warned"] is False
    client.put("/api/me/sos", json={"after_seconds": 0}, headers=d)


def test_sos_wipe_now(client):
    e = sign_in(client, "+919000005141", "Om Shetty", "oms51")
    f = sign_in(client, "+919000005142", "Pooja Reddy", "pooja51")
    e_id, f_id = _me(client, e), _me(client, f)
    _connect(client, e, f)
    send(client, e, f_id)
    send(client, f, e_id)
    keep = send(client, f, f_id).json()  # f's notes to self are not e's
    assert client.post("/api/me/sos/wipe-now", json={}, headers=e).status_code == 422
    assert client.post("/api/me/sos/wipe-now", json={"confirm": "wipe"}, headers=e).status_code == 422
    with client.websocket_connect(f"/api/ws?token={token_of(f)}") as wf:
        r = client.post("/api/me/sos/wipe-now", json={"confirm": "WIPE"}, headers=e)
        assert r.status_code == 200 and r.json()["ok"] is True and r.json()["deleted"]["direct"] == 2
        assert _next(wf, "contacts_changed")["type"] == "contacts_changed"
    assert client.get("/api/me", headers=e).status_code == 401
    assert client.get(f"/api/messages/{e_id}", headers=f).json() == []
    assert [m["id"] for m in client.get(f"/api/messages/{f_id}", headers=f).json()] == [keep["id"]]


# ---- §9 link resolver --------------------------------------------------------------------------------------

DNS = {
    "bit.ly": ["67.199.248.10"],
    "example.com": ["93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"],
    "evil.test": ["10.0.0.5"],
    "rebind.test": ["93.184.216.34", "127.0.0.1"],
    "mapped.test": ["::ffff:192.168.1.1"],
    "loop.test": ["93.184.216.35"],
}
PAGES = {
    ("HEAD", "https://bit.ly/x"): (301, "https://example.com/landing?a=1"),
    ("HEAD", "https://example.com/landing?a=1"): (200, None),
    ("HEAD", "https://bit.ly/meta"): (302, "http://169.254.169.254/latest/meta-data/"),
    ("HEAD", "https://bit.ly/evil"): (302, "https://evil.test/admin"),
    ("HEAD", "https://bit.ly/v6"): (307, "http://[::1]:8080/"),
    ("HEAD", "https://bit.ly/js"): (302, "javascript:alert(1)"),
    ("HEAD", "https://bit.ly/rel"): (302, "/landing2"),
    ("HEAD", "https://bit.ly/landing2"): (405, None),
    ("GET", "https://bit.ly/landing2"): (200, None),
}


@pytest.fixture()
def fake_net(monkeypatch):
    import app.links as links
    from app.routers.links import link_limit

    calls = []

    async def resolve(host, port):
        import ipaddress

        try:
            ipaddress.ip_address(host)
            return [host]
        except ValueError:
            pass
        if host not in DNS:
            raise links.Unreachable(f"Couldn't find {host}.")
        return DNS[host]

    async def fetch(method, target, ip):
        calls.append((method, target.url, ip))
        if target.host == "loop.test":
            n = int(target.path.strip("/") or 0)
            return 302, f"/{n + 1}"
        if (method, target.url) not in PAGES:
            return 404, None
        return PAGES[(method, target.url)]

    monkeypatch.setattr(links, "_resolve", resolve)
    monkeypatch.setattr(links, "_fetch", fetch)
    link_limit.hits.clear()
    yield calls
    link_limit.hits.clear()


def test_links_resolve_follows_redirects(client, fake_net):
    h = sign_in(client, "+919000005151", "Rahul Sinha", "rahul51")
    assert client.post("/api/links/resolve", json={"url": "https://bit.ly/x"}).status_code == 401
    r = client.post("/api/links/resolve", json={"url": "https://bit.ly/x"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json() == {"final_url": "https://example.com/landing?a=1", "hops": ["https://bit.ly/x", "https://example.com/landing?a=1"], "status": 200, "error": None}
    assert fake_net == [("HEAD", "https://bit.ly/x", "67.199.248.10"), ("HEAD", "https://example.com/landing?a=1", "93.184.216.34")]
    # relative Location, HEAD refused → GET
    r = client.post("/api/links/resolve", json={"url": "https://bit.ly/rel#frag"}, headers=h).json()
    assert r["final_url"] == "https://bit.ly/landing2" and r["status"] == 200 and ("GET", "https://bit.ly/landing2", "67.199.248.10") in fake_net
    # at most 5 redirects
    fake_net.clear()
    r = client.post("/api/links/resolve", json={"url": "http://loop.test/0"}, headers=h).json()
    assert r["status"] is None and "Too many redirects" in r["error"] and len(r["hops"]) == 7 and len(fake_net) == 6
    # unknown host
    r = client.post("/api/links/resolve", json={"url": "https://nowhere.test/"}, headers=h).json()
    assert r["status"] is None and "Couldn't find" in r["error"]


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://10.0.0.1/", "http://192.168.0.10/", "http://172.16.5.5/", "http://169.254.169.254/latest/meta-data/",
    "http://0.0.0.0/", "http://100.64.0.1/", "http://224.0.0.1/", "http://240.0.0.1/", "http://[::1]/", "http://[fe80::1]/",
    "http://[fc00::1]/", "http://[ff02::1]/", "http://[::ffff:127.0.0.1]/", "http://[2002:c0a8:0101::1]/", "http://[64:ff9b::7f00:1]/",
    "http://[::]/", "https://evil.test/", "https://rebind.test/", "https://mapped.test/", "http://localhost/", "http://foo.localhost/",
    "http://intranet/", "ftp://example.com/", "javascript:alert(1)", "file:///etc/passwd", "https://user:pw@example.com/",
    "https://example.com@evil.test/", "https://example.com:22/", "http://2130706433/", "http://0x7f.1/", "not a url",
])
def test_links_resolve_refuses_private_targets(client, fake_net, url):
    h = sign_in(client, "+919000005152", "Sneha Patil", "sneha51")
    r = client.post("/api/links/resolve", json={"url": url}, headers=h)
    assert r.status_code == 400, (url, r.text)
    assert fake_net == []  # nothing was ever requested


def test_links_resolve_refuses_redirects_into_private_networks(client, fake_net):
    h = sign_in(client, "+919000005153", "Tara Menon", "tara51")
    for start, blocked in (
        ("https://bit.ly/meta", "http://169.254.169.254/latest/meta-data/"),
        ("https://bit.ly/evil", "https://evil.test/admin"),
        ("https://bit.ly/v6", "http://[::1]:8080/"),
        ("https://bit.ly/js", "javascript:alert(1)"),
    ):
        fake_net.clear()
        r = client.post("/api/links/resolve", json={"url": start}, headers=h)
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["final_url"] == blocked and out["hops"] == [start, blocked] and out["status"] is None and out["error"], out
        assert [c[1] for c in fake_net] == [start]  # the private hop was never visited
    assert all(c[2] == "67.199.248.10" for c in fake_net)


def test_links_resolve_rate_limited(client, fake_net):
    h = sign_in(client, "+919000005154", "Uma Pillai", "uma51")
    codes = [client.post("/api/links/resolve", json={"url": "https://bit.ly/x"}, headers=h).status_code for _ in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 429


def test_links_fetch_pins_the_vetted_ip_and_never_follows(monkeypatch):
    """The real `_fetch`: connects to the IP that was checked (Host header + SNI carry the name), ignores proxy
    environment variables, never follows a redirect and never reads the body."""
    import asyncio

    import httpx

    import app.links as links

    seen = []

    def handler(request: httpx.Request):
        seen.append(request)
        return httpx.Response(302, headers={"Location": "http://10.0.0.1/"}, content=b"x" * 5_000_000)

    real = httpx.AsyncClient

    class Recording(real):
        def __init__(self, *args, **kwargs):
            assert kwargs.get("follow_redirects") is False and kwargs.get("trust_env") is False
            kwargs["transport"] = httpx.MockTransport(handler)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", Recording)
    target = links.parse_target("https://Example.com/path?q=1")
    status, location = asyncio.run(links._fetch("HEAD", target, "93.184.216.34"))
    assert (status, location) == (302, "http://10.0.0.1/")
    assert len(seen) == 1
    req = seen[0]
    assert req.url.host == "93.184.216.34" and req.url.port in (None, 443) and req.url.scheme == "https" and req.url.path == "/path" and req.url.query == b"q=1"
    assert req.headers["host"] == "example.com" and req.headers["user-agent"] == "HeyLinkCheck/1.0"
    assert req.extensions["sni_hostname"] == "example.com" and "cookie" not in req.headers
    v6 = links.parse_target("http://example.com:8080/")
    asyncio.run(links._fetch("GET", v6, "2606:2800:220:1:248:1893:25c8:1946"))
    assert seen[1].url.host == "2606:2800:220:1:248:1893:25c8:1946" and seen[1].headers["host"] == "example.com:8080"
