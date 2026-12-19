"""Hey 5.2 server (App Store launch): APNs push (HTTP layer mocked — nothing leaves the machine), account deletion,
reports + operator CLI + suspension, the review accounts and the public /legal pages."""

import io
import json
from datetime import timedelta

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from e2ee_helpers import token_of
from test_features_51 import _blob_exists, _connect, _db, _group_post, _iso, _me, _next, _now, _sweep, _upload, send
from test_two_phones import JPG, sign_in

from app.config import settings
from app.push import apns, thread_id
from app.security import report_limit

TOKEN_B = "ab" * 32
VOIP_B = "cd" * 32


# ---- APNs fixture -----------------------------------------------------------------------------------------------

class FakeApple:
    """Stands in for api.push.apple.com: records every request; answers 200 unless told otherwise per token."""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.answers: dict[str, list[tuple[int, dict]]] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        token = request.url.path.rsplit("/", 1)[-1]
        self.requests.append({"host": request.url.host, "path": request.url.path, "headers": dict(request.headers),
                              "payload": json.loads(request.content), "token": token})
        queue = self.answers.get(token)
        if queue:
            status, body = queue.pop(0)
            return httpx.Response(status, json=body)
        return httpx.Response(200)

    def to(self, token: str) -> list[dict]:
        return [r for r in self.requests if r["token"] == token]


@pytest.fixture
def apple(client, monkeypatch, tmp_path):
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    p8 = tmp_path / "AuthKey_ABC123DEFG.p8"
    p8.write_bytes(pem)
    monkeypatch.setattr(settings, "apns_key_path", str(p8))
    monkeypatch.setattr(settings, "apns_key_id", "ABC123DEFG")
    monkeypatch.setattr(settings, "apns_team_id", "TEAM123456")
    monkeypatch.setattr(settings, "apns_bundle_id", "co.peacehaven.hey")
    monkeypatch.setattr(settings, "apns_env", "production")
    fake = FakeApple()
    client.portal.call(apns.close)
    apns.reset()
    apns.transport = httpx.MockTransport(fake.handler)
    fake.public_key = key.public_key()
    yield fake
    client.portal.call(apns.drain)
    client.portal.call(apns.close)
    apns.transport = None
    apns.reset()


def _drain(client):
    client.portal.call(apns.drain)


def _register(client, h, token=TOKEN_B, voip=VOIP_B, sandbox=False):
    r = client.post("/api/push/register", json={"platform": "ios", "token": token, "voip_token": voip, "sandbox": sandbox}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _device_row(client, device_id):
    from app.models import Device

    async def get(s):
        return await s.get(Device, device_id)

    return _db(client, get)


# ---- push --------------------------------------------------------------------------------------------------------

def test_push_register_validation_and_moves_between_accounts(client):
    a = sign_in(client, "+919000052001", "Push Reg", "pushreg")
    b = sign_in(client, "+919000052002", "Push Other", "pushother")
    a_id, b_id = _me(client, a), _me(client, b)
    assert _register(client, a, token="AB" * 32) == {"ok": True, "push": False}  # stored, but APNs isn't configured
    d = _device_row(client, a_id)
    assert d.push_token == "ab" * 32 and d.voip_token == VOIP_B and d.push_platform == "ios" and d.push_sandbox is False
    # 8.0 DELIBERATE CHANGE: {"platform":"android"} was a 422 here, because 5.2 only ever spoke to APNs. Android
    # push is now built (app/fcm.py), so that body is valid — "windows" takes its place as the refused platform,
    # and the Android token rules have their own tests in tests/test_android_push_80.py.
    bad = [{"platform": "windows", "token": TOKEN_B}, {"platform": "ios", "token": "xyz"}, {"platform": "ios", "token": "ab" * 10},
           {"platform": "ios", "token": TOKEN_B, "voip_token": "nothex!"}, {"platform": "ios", "token": TOKEN_B, "extra": 1}]
    for body in bad:
        assert client.post("/api/push/register", json=body, headers=a).status_code == 422, body
    # the same iPhone signs in to another account: the install's tokens (both) leave the first account
    _register(client, b, token="ab" * 32, voip=None)
    assert _device_row(client, a_id).push_token is None and _device_row(client, a_id).voip_token is None
    assert _device_row(client, b_id).push_token == "ab" * 32
    # sign-out from the app
    assert client.delete("/api/push/register", headers=b).json() == {"ok": True}
    assert _device_row(client, b_id).push_token is None
    # a phone token from before v5 (no device) can't register
    start = client.post("/api/auth/start", json={"phone": "+919000052001"}).json()
    old = {"Authorization": "Bearer " + client.post("/api/auth/verify", json={"phone": "+919000052001", "code": start["demo_code"]}).json()["token"]}
    assert client.post("/api/push/register", json={"platform": "ios", "token": TOKEN_B}, headers=old).status_code == 400
    # signing out of the account clears every push token
    _register(client, a)
    client.post("/api/auth/logout", headers=a)
    d = _device_row(client, a_id)
    assert d.push_token is None and d.voip_token is None


def test_message_push_only_to_offline_devices_without_content(client, apple):
    a = sign_in(client, "+919000052011", "Asha Sender", "ashapush")
    b = sign_in(client, "+919000052012", "Bala Receiver", "balapush")
    a_id, b_id = _me(client, a), _me(client, b)
    _connect(client, a, b)
    _register(client, b)

    m1 = send(client, a, b_id)
    assert m1.status_code == 201
    _drain(client)
    [req] = apple.to(TOKEN_B)
    h = req["headers"]
    tid = thread_id(pair=(a_id, b_id))
    assert req["host"] == "api.push.apple.com" and req["path"] == f"/3/device/{TOKEN_B}"
    assert h["apns-push-type"] == "alert" and h["apns-topic"] == "co.peacehaven.hey" and h["apns-priority"] == "10"
    assert h["apns-collapse-id"] == tid
    assert req["payload"] == {"aps": {"alert": {"title": "Hey", "body": "New message"}, "sound": "default", "thread-id": tid, "badge": 1}}
    raw = json.dumps(req["payload"])
    for secret in (a_id, b_id, "Asha", "ashapush"):
        assert secret not in raw  # no sender, no ids, no content
    # the provider token: ES256 JWT signed with the .p8 key, kid + iss
    bearer = h["authorization"].split()[1]
    assert jwt.get_unverified_header(bearer) == {"alg": "ES256", "kid": "ABC123DEFG", "typ": "JWT"}
    assert jwt.decode(bearer, apple.public_key, algorithms=["ES256"])["iss"] == "TEAM123456"
    # the app maps the thread back to the chat
    assert client.get("/api/push/threads", headers=b).json()["threads"][tid] == {"chat": "direct", "with": a_id}

    # second message in the same chat: badge still counts conversations (1); the cached provider token is reused
    send(client, a, b_id)
    _drain(client)
    assert apple.to(TOKEN_B)[-1]["payload"]["aps"]["badge"] == 1
    assert apple.to(TOKEN_B)[-1]["headers"]["authorization"] == h["authorization"]

    # while B's phone is connected by WebSocket: no push
    n = len(apple.requests)
    with client.websocket_connect(f"/api/ws?token={token_of(b)}") as wb:
        send(client, a, b_id)
        _next(wb, "message")
        _drain(client)
        assert len(apple.requests) == n
    # read everything → the next push's badge is 1 again for one new message; the sender's own devices get nothing
    last = client.get(f"/api/messages/{a_id}", headers=b).json()[-1]["id"]
    client.post("/api/messages/read", json={"with_user": a_id, "up_to": last}, headers=b)
    _register(client, a, token="ef" * 32, voip=None)
    send(client, a, b_id)
    _drain(client)
    assert apple.to(TOKEN_B)[-1]["payload"]["aps"]["badge"] == 1 and apple.to("ef" * 32) == []


def test_group_and_scheduled_pushes_and_sandbox(client, apple):
    a = sign_in(client, "+919000052021", "Chitra Group", "chitrapush")
    b = sign_in(client, "+919000052022", "Dev Group", "devpush")
    b_id = _me(client, b)
    _connect(client, a, b)
    _register(client, b, sandbox=True)
    g = client.post("/api/groups", json={"name": "Push crew", "members": [b_id]}, headers=a).json()
    _drain(client)
    assert apple.requests == []  # "created the group" is a system notice: no push
    assert _group_post(client, a, g["id"]).status_code == 201
    _drain(client)
    [req] = apple.to(TOKEN_B)
    assert req["host"] == "api.sandbox.push.apple.com"  # the device registered as a development build
    assert req["payload"]["aps"]["thread-id"] == thread_id(group_id=g["id"]) == req["headers"]["apns-collapse-id"]
    assert req["payload"]["aps"]["badge"] == 1
    assert client.get("/api/push/threads", headers=b).json()["threads"][thread_id(group_id=g["id"])] == {"chat": "group", "group_id": g["id"]}
    # a scheduled 1:1 message: nothing when it's sent, a push when the sweeper delivers it; badge = group + chat = 2
    when = _now() + timedelta(minutes=5)
    assert send(client, a, b_id, extra={"deliver_at": _iso(when)}).status_code == 201
    _drain(client)
    assert len(apple.to(TOKEN_B)) == 1
    assert _sweep(client, when + timedelta(seconds=1))["delivered"] == 1
    _drain(client)
    assert len(apple.to(TOKEN_B)) == 2 and apple.to(TOKEN_B)[-1]["payload"]["aps"]["badge"] == 2


def test_dead_tokens_are_cleared_and_expired_provider_token_retried(client, apple):
    a = sign_in(client, "+919000052031", "Esha Dead", "eshapush")
    b = sign_in(client, "+919000052032", "Firoz Dead", "firozpush")
    b_id = _me(client, b)
    _connect(client, a, b)
    _register(client, b)
    apple.answers[TOKEN_B] = [(403, {"reason": "ExpiredProviderToken"})]
    send(client, a, b_id)
    _drain(client)
    assert len(apple.to(TOKEN_B)) == 2  # retried once with a fresh provider token
    assert _device_row(client, b_id).push_token == TOKEN_B
    apple.answers[TOKEN_B] = [(410, {"reason": "Unregistered"})]
    send(client, a, b_id)
    _drain(client)
    assert _device_row(client, b_id).push_token is None and _device_row(client, b_id).voip_token == VOIP_B
    _register(client, b)
    apple.answers[TOKEN_B] = [(400, {"reason": "BadDeviceToken"})]
    send(client, a, b_id)
    _drain(client)
    assert _device_row(client, b_id).push_token is None
    _register(client, b)
    apple.answers[TOKEN_B] = [(429, {"reason": "TooManyRequests"})]  # other errors keep the token
    send(client, a, b_id)
    _drain(client)
    assert _device_row(client, b_id).push_token == TOKEN_B


def test_voip_push_rings_an_offline_iphone_and_cancels(client, apple):
    a = sign_in(client, "+919000052041", "Gita Caller", "gitapush")
    b = sign_in(client, "+919000052042", "Hamid Callee", "hamidpush")
    c = sign_in(client, "+919000052043", "Ira NoVoip", "irapush")
    a_id, b_id, c_id = _me(client, a), _me(client, b), _me(client, c)
    _connect(client, a, b)
    _connect(client, a, c)
    _register(client, b)
    # B has no socket, but a VoIP token: the call rings
    r = client.post("/api/calls", json={"to": b_id, "kind": "video"}, headers=a)
    assert r.status_code == 201 and r.json()["status"] == "ringing", r.text
    call_id = r.json()["id"]
    _drain(client)
    [req] = apple.to(VOIP_B)
    h = req["headers"]
    assert h["apns-push-type"] == "voip" and h["apns-topic"] == "co.peacehaven.hey.voip"
    assert h["apns-priority"] == "10" and h["apns-expiration"] == "0" and "apns-collapse-id" not in h
    assert req["payload"] == {"call_id": call_id, "from": a_id, "name": "Gita Caller", "kind": "video"}
    assert apple.to(TOKEN_B) == []  # calls never use the alert token
    # the caller hangs up before B answers → "ended" VoIP push
    assert client.post(f"/api/calls/{call_id}/end", headers=a).json()["status"] == "missed"
    _drain(client)
    assert apple.to(VOIP_B)[-1]["payload"] == {"call_id": call_id, "ended": True}
    # answered calls don't get an "ended" push when they finish
    call2 = client.post("/api/calls", json={"to": b_id, "kind": "audio"}, headers=a).json()["id"]
    with client.websocket_connect(f"/api/ws?token={token_of(b)}"):
        assert client.post(f"/api/calls/{call2}/answer", headers=b).status_code == 200
        client.post(f"/api/calls/{call2}/end", headers=b)
    _drain(client)
    assert [x["payload"] for x in apple.to(VOIP_B)][-1] == {"call_id": call2, "from": a_id, "name": "Gita Caller", "kind": "audio"}
    # declining on the iPhone itself: no "ended" push back to that iPhone
    call3 = client.post("/api/calls", json={"to": b_id, "kind": "audio"}, headers=a).json()["id"]
    client.post(f"/api/calls/{call3}/decline", headers=b)
    _drain(client)
    assert apple.to(VOIP_B)[-1]["payload"]["call_id"] == call3 and "ended" not in apple.to(VOIP_B)[-1]["payload"]
    # someone offline without a VoIP token still can't be rung (as before)
    r = client.post("/api/calls", json={"to": c_id, "kind": "audio"}, headers=a)
    assert r.status_code == 409


def test_push_is_a_noop_without_apns(client):
    a = sign_in(client, "+919000052051", "Jai Noop", "jainoop")
    b = sign_in(client, "+919000052052", "Kavi Noop", "kavinoop")
    b_id = _me(client, b)
    _connect(client, a, b)
    _register(client, b)
    seen = []
    apns.transport = httpx.MockTransport(lambda req: seen.append(req) or httpx.Response(200))
    try:
        assert send(client, a, b_id).status_code == 201
        assert client.post("/api/calls", json={"to": b_id, "kind": "audio"}, headers=a).status_code == 409  # offline, can't ring
        _drain(client)
        assert seen == [] and not apns.tasks
    finally:
        apns.transport = None


# ---- account deletion --------------------------------------------------------------------------------------------

def _count(client, model, *conds):
    from sqlalchemy import func, select

    async def run(s):
        return (await s.execute(select(func.count()).select_from(model).where(*conds))).scalar_one()

    return _db(client, run)


def test_delete_account_removes_everything(client):
    from app.models import (
        Attachment, Block, Call, Connection, ConnPolicy, ConnRequest, Device, Envelope, Group, GroupMember, GroupMessage, Message, Report, User,
    )

    a = sign_in(client, "+919000052101", "Zara Leaving", "zaraleaving")
    b = sign_in(client, "+919000052102", "Yusuf Stays", "yusufstays")
    c = sign_in(client, "+919000052103", "Xena Pending", "xenapending")
    d = sign_in(client, "+919000052104", "Wasim Blocks", "wasimblocks")
    a_id, b_id, c_id, d_id = (_me(client, h) for h in (a, b, c, d))
    _connect(client, a, b)
    _connect(client, a, d)
    _connect(client, b, d)
    me = client.get("/api/me", headers=a).json()
    assert me["has_avatar"] is False
    client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=a)
    a_row = _db(client, lambda s: s.get(User, a_id))
    avatar_id = a_row.avatar_id  # (v6.0: no stored ID photo any more; verification data: tests/test_verify_api.py)
    assert avatar_id and _blob_exists(avatar_id)

    # messages both ways, with files; a scheduled one; a self note
    att_ab = _upload(client, a, b_id)
    assert send(client, a, b_id, kind="file", attachment_id=att_ab).status_code == 201
    att_ba = _upload(client, b, a_id)
    assert send(client, b, a_id, kind="file", attachment_id=att_ba).status_code == 201
    send(client, a, b_id, extra={"deliver_at": _iso(_now() + timedelta(hours=1))})
    send(client, a, a_id)
    unsent = _upload(client, a, b_id)  # uploaded, never sent
    keep_bd = send(client, b, d_id).json()["id"]  # between other people: untouched

    # groups: A the only admin with B, D (B joined first → becomes admin); A alone in a community; a group A created and left
    g = client.post("/api/groups", json={"name": "Stays", "members": [b_id, d_id]}, headers=a).json()
    client.post(f"/api/groups/{g['id']}/avatar", files={"file": ("g.jpg", JPG, "image/jpeg")}, headers=a)
    assert _group_post(client, a, g["id"]).status_code == 201
    b_group_msg = _group_post(client, b, g["id"]).json()["id"]
    comm = client.post("/api/groups", json={"name": "Solo community", "kind": "community"}, headers=a).json()
    child = client.post("/api/groups", json={"name": "Child", "parent_id": comm["id"], "members": [b_id]}, headers=a).json()
    assert child["parent_id"] == comm["id"]
    _group_post(client, a, comm["id"])
    left = client.post("/api/groups", json={"name": "Created then left", "members": [d_id]}, headers=a).json()
    client.post(f"/api/groups/{left['id']}/members/{d_id}/admin", headers=a)
    client.post(f"/api/groups/{left['id']}/leave", headers=a)

    # requests, blocks both ways, calls, push token, reports both ways
    client.post("/api/requests", json={"to": c_id}, headers=a)
    client.post(f"/api/users/{a_id}/block", headers=d)
    e = sign_in(client, "+919000052105", "Vera Blocked", "verablocked")
    e_id = _me(client, e)
    client.post(f"/api/users/{e_id}/block", headers=a)
    with client.websocket_connect(f"/api/ws?token={token_of(a)}"):
        call = client.post("/api/calls", json={"to": b_id, "kind": "audio"}, headers=a)
        assert call.status_code == 409  # B offline (no VoIP): logged as missed
    _register(client, a)
    report_limit.hits.clear()
    by_a = client.post("/api/reports", json={"user_id": e_id, "reason": "spam"}, headers=a).json()["id"]
    about_a = client.post("/api/reports", json={"user_id": a_id, "reason": "harassment"}, headers=b).json()["id"]

    # the wrong confirmation does nothing
    assert client.request("DELETE", "/api/me", json={"confirm": "delete"}, headers=a).status_code == 422
    assert client.request("DELETE", "/api/me", headers=a).status_code == 422

    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as wa, client.websocket_connect(f"/api/ws?token={token_of(b)}") as wb:
        wa.send_json({"type": "world_join", "group_id": g["id"], "x": 0.5, "y": 0.5, "emote": "idle"})
        _next(wa, "world_snapshot")
        wb.send_json({"type": "world_join", "group_id": g["id"], "x": 0.2, "y": 0.2, "emote": "idle"})
        _next(wb, "world_snapshot")
        r = client.request("DELETE", "/api/me", json={"confirm": "DELETE"}, headers=a)
        assert r.status_code == 200 and r.json() == {"ok": True}
        assert _next(wa, "account_deleted") == {"type": "account_deleted"}
        assert _next(wb, "world_leave") == {"type": "world_leave", "group_id": g["id"], "user_id": a_id}
        _next(wb, "contacts_changed")
        _next(wb, "groups_changed")

    # signed out everywhere
    assert client.get("/api/me", headers=a).status_code == 401
    # nothing about A is left
    assert _db(client, lambda s: s.get(User, a_id)) is None
    assert _count(client, Message, (Message.sender_id == a_id) | (Message.recipient_id == a_id)) == 0
    assert _count(client, GroupMessage, GroupMessage.sender_id == a_id) == 0
    assert _count(client, Envelope, Envelope.device_id == a_id) == 0
    assert _count(client, Attachment, (Attachment.owner_id == a_id) | (Attachment.recipient_id == a_id)) == 0
    for att in (att_ab, att_ba, unsent, avatar_id):
        assert not _blob_exists(att)
    assert _count(client, Connection, (Connection.user_low == a_id) | (Connection.user_high == a_id)) == 0
    assert _count(client, ConnPolicy, ConnPolicy.owner_id == a_id) == 0
    assert _count(client, ConnRequest, (ConnRequest.from_id == a_id) | (ConnRequest.to_id == a_id)) == 0
    assert _count(client, Block, (Block.owner_id == a_id) | (Block.blocked_id == a_id)) == 0
    assert _count(client, Call, (Call.caller_id == a_id) | (Call.callee_id == a_id)) == 0
    assert _count(client, Device, Device.user_id == a_id) == 0
    assert _count(client, GroupMember, GroupMember.user_id == a_id) == 0
    assert _count(client, Group, Group.created_by == a_id) == 0
    # the group lives on: B (longest member) is admin and owner, its photo stays, B's message stays
    gb = client.get(f"/api/groups/{g['id']}", headers=b).json()
    assert gb["my_role"] == "admin" and gb["created_by"] == b_id and gb["member_count"] == 2 and gb["has_avatar"] is True
    assert client.get(f"/api/groups/{g['id']}/avatar", headers=b).status_code == 200
    texts = [m["text"] for m in client.get(f"/api/groups/{g['id']}/messages", headers=b).json() if m["kind"] == "system"]
    assert texts[-1] == "A member left"
    assert b_group_msg in [m["id"] for m in client.get(f"/api/groups/{g['id']}/messages", headers=b).json()]
    # the community with nobody left is gone; its group stays, standalone
    assert _db(client, lambda s: s.get(Group, comm["id"])) is None
    assert client.get(f"/api/groups/{child['id']}", headers=b).json()["parent_id"] is None
    # the group A created and left belongs to D now
    assert _db(client, lambda s: s.get(Group, left["id"])).created_by == d_id
    # other people's chats are untouched; B's and D's view of A is gone
    assert keep_bd in [m["id"] for m in client.get(f"/api/messages/{d_id}", headers=b).json()]
    assert a_id not in [x["id"] for x in client.get("/api/contacts", headers=b).json()]
    assert client.get("/api/requests", headers=c).json()["incoming"] == []
    # reports: about A kept for the operator; filed by A kept without A
    assert _db(client, lambda s: s.get(Report, about_a)).user_id == a_id
    assert _db(client, lambda s: s.get(Report, by_a)).reporter_id is None
    # the same number can sign up again: a brand-new account
    again = sign_in(client, "+919000052101", verify_all=False)
    assert _me(client, again) != a_id


# ---- reports, the operator tool and suspension -------------------------------------------------------------------

def _cli(client, *argv):
    from app.tools.reports import run

    out = io.StringIO()
    code = client.portal.call(run, list(argv), out, False)
    return code, out.getvalue()


def test_reports_and_operator_ban(client):
    from app.models import Report

    a = sign_in(client, "+919000052201", "Uma Abuser", "umaabuser")
    b = sign_in(client, "+919000052202", "Tara Reporter", "tarareporter")
    a_id, b_id = _me(client, a), _me(client, b)
    _connect(client, a, b)
    report_limit.hits.clear()
    bad_msg = send(client, a, b_id).json()["id"]
    mine = send(client, b, a_id).json()["id"]
    body = {"user_id": a_id, "reason": "harassment", "note": "Keeps threatening me",
            "messages": [{"id": bad_msg, "kind": "text", "text": "you'll regret this", "sent_at": _iso(_now())},
                         {"id": mine, "kind": "text", "text": "please stop", "sent_at": None},
                         {"id": 999999, "kind": "text", "text": "made up", "sent_at": None},
                         {"id": bad_msg, "kind": "image", "text": "", "sent_at": None}]}
    r = client.post("/api/reports", json=body, headers=b)
    assert r.status_code == 201 and r.json()["ok"] is True
    rid = r.json()["id"]
    rep = _db(client, lambda s: s.get(Report, rid))
    assert rep.reporter_id == b_id and rep.user_id == a_id and rep.status == "open"
    checks = [m["server_check"] for m in json.loads(rep.messages)]
    assert checks == ["match", "context", "not_found", "mismatch"]
    assert json.loads(rep.subject)["username"] == "umaabuser"

    # validation
    assert client.post("/api/reports", json={**body, "reason": "rude"}, headers=b).status_code == 422
    assert client.post("/api/reports", json={**body, "messages": [{"id": 1, "kind": "text", "text": "x" * 4001}]}, headers=b).status_code == 422
    assert client.post("/api/reports", json={**body, "messages": [{"id": i, "kind": "text", "text": "x"} for i in range(21)]}, headers=b).status_code == 422
    assert client.post("/api/reports", json={"user_id": b_id, "reason": "spam"}, headers=b).status_code == 400
    assert client.post("/api/reports", json={"user_id": "nobody", "reason": "spam"}, headers=b).status_code == 404
    g = client.post("/api/groups", json={"name": "Not yours"}, headers=a).json()
    assert client.post("/api/reports", json={"user_id": a_id, "group_id": g["id"], "reason": "spam"}, headers=b).status_code == 404
    # rate limit: 10 an hour per user
    report_limit.hits.clear()
    codes = [client.post("/api/reports", json={"user_id": a_id, "reason": "spam"}, headers=b).status_code for _ in range(11)]
    assert codes == [201] * 10 + [429]

    # the operator's tool
    code, out = _cli(client, "list")
    assert code == 0 and rid[:8] in out and "Harassment" in out and "@umaabuser" in out
    code, out = _cli(client, "show", rid[:8])
    assert code == 0 and "Keeps threatening me" in out and "you'll regret this" in out and "server_check=match" in out
    assert "Other reports about this person: 10" in out
    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as wa:
        code, out = _cli(client, "resolve", rid, "--ban")
        assert code == 0 and "Suspended" in out and "resolved (banned)" in out
        # the running server closes the suspended account's sockets on its next sweep
        assert _sweep(client, _now())["suspended"] == 1
        assert _next(wa, "suspended") == {"type": "suspended"}
    rep = _db(client, lambda s: s.get(Report, rid))
    assert rep.status == "resolved" and rep.resolution == "banned" and rep.resolved_at is not None
    assert rid[:8] not in _cli(client, "list")[1] and rid[:8] in _cli(client, "list", "--all")[1]

    # suspended: every authed request, sign-in and the socket are refused; hidden from search and profiles
    r = client.get("/api/me", headers=a)
    assert r.status_code == 403 and r.json()["detail"] == "This account has been suspended."
    # v8.0: sign-in no longer gives a ban away to someone who merely types the number. /auth/start answers as for any
    # number and a wrong code is just a wrong code; the right code (only the phone's holder has it) gets the 403.
    # tests/test_signin_limits_80.py covers this in full.
    start = client.post("/api/auth/start", json={"phone": "+919000052201"})
    assert start.status_code == 200
    wrong = "000000" if start.json()["demo_code"] != "000000" else "111111"
    assert client.post("/api/auth/verify", json={"phone": "+919000052201", "code": wrong}).status_code == 400
    r = client.post("/api/auth/verify", json={"phone": "+919000052201", "code": start.json()["demo_code"]})
    assert r.status_code == 403 and r.json()["detail"] == "This account has been suspended."
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect) as closed:
        with client.websocket_connect(f"/api/ws?token={token_of(a)}") as ws:
            ws.receive_json()
    assert closed.value.code == 4403
    assert a_id not in [p["id"] for p in client.get("/api/people?q=uma", headers=b).json()]
    assert client.get(f"/api/people/{a_id}", headers=b).status_code == 404

    # lifting it
    code, out = _cli(client, "unban", a_id)
    assert code == 0
    assert client.get("/api/me", headers=a).status_code == 200
    assert _cli(client, "show", "nope")[0] == 1


# ---- review accounts -----------------------------------------------------------------------------------------------

def test_review_accounts_sign_in_without_sms(client, monkeypatch):
    from app import sms as sms_mod

    sent = []

    async def fake_send(phone):
        sent.append(phone)
        return False, "Twilio says no"

    monkeypatch.setattr(sms_mod, "send_verification", fake_send)
    monkeypatch.setattr(settings, "demo_otp", False)
    monkeypatch.setattr(settings, "twilio_account_sid", "ACtest")
    monkeypatch.setattr(settings, "twilio_auth_token", "token")
    monkeypatch.setattr(settings, "twilio_verify_sid", "VAtest")
    monkeypatch.setattr(settings, "review_phone", "+1 000 000 0001")
    monkeypatch.setattr(settings, "review_code", "246810")
    monkeypatch.setattr(settings, "review_phone_2", "+10000000002")
    monkeypatch.setattr(settings, "review_code_2", "246810")

    r = client.post("/api/auth/start", json={"phone": "+1 (000) 000-0001"})
    assert r.status_code == 200 and r.json().get("demo_code") is None and sent == []
    assert client.post("/api/auth/verify", json={"phone": "+10000000001", "code": "000000"}).status_code == 400
    r = client.post("/api/auth/verify", json={"phone": "+10000000001", "code": "246810"})
    assert r.status_code == 200 and r.json()["user"]["phone"] == "+10000000001"
    # again (codes don't get used up), and the second review account
    assert client.post("/api/auth/verify", json={"phone": "+10000000001", "code": "246810"}).status_code == 200
    client.post("/api/auth/start", json={"phone": "+10000000002"})
    assert client.post("/api/auth/verify", json={"phone": "+10000000002", "code": "246810"}).status_code == 200
    assert sent == []
    # everyone else still needs a real SMS (which fails here)
    assert client.post("/api/auth/start", json={"phone": "+919000052301"}).status_code == 502 and sent == ["+919000052301"]


# ---- public pages ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("page,needle", [("privacy", "Privacy policy"), ("terms", "Zero tolerance"), ("support", "Delete your account")])
def test_legal_pages(client, page, needle):
    r = client.get(f"/legal/{page}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert needle in r.text and "/fonts/figtree_regular.ttf" in r.text and "#111A2E" in r.text
    assert "[Company legal name]" in r.text and "[Contact email]" in r.text  # placeholders until .env fills them


def test_legal_pages_fill_from_settings_and_dont_fall_into_the_web_app(client, monkeypatch):
    monkeypatch.setattr(settings, "legal_company", "Peacehaven <Labs>")
    monkeypatch.setattr(settings, "contact_email", "help@example.com")
    r = client.get("/legal/privacy")
    assert "Peacehaven &lt;Labs&gt;" in r.text and 'mailto:help@example.com' in r.text and "[Company legal name]" not in r.text
    assert client.get("/legal/nope").status_code == 404  # not swallowed by the single-page app
    r = client.get("/legal", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/legal/privacy"
