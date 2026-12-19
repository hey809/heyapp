"""Once a view-once photo is opened, nothing a client sends can make it unopened again.

The server cannot know a message's sealed kind (a relabelled view-once looks like any photo to it), and it does not
try. What it CAN guarantee is about its own state: `opened_at` is written once and never cleared, the file is gone
for good, and every endpoint either person can call on that message leaves it that way. Verified by reading: the
only two writes to `opened_at` (POST .../opened, POST .../flag) both set it, and only while it is still empty.
"""

from e2ee_helpers import send
from test_privacy_61 import _connect, _me_id
from test_two_phones import JPG, sign_in


def _viewonce(client, tag):
    a = sign_in(client, f"+91938{tag}00001", f"View Sender{tag}", f"viewsender{tag}x80")
    b = sign_in(client, f"+91938{tag}00002", f"View Viewer{tag}", f"viewviewer{tag}x80")
    _connect(client, a, b)
    b_id = _me_id(client, b)
    up = client.post("/api/attachments", files={"file": ("p.bin", JPG, "application/octet-stream")},
                     data={"to": b_id, "kind": "viewonce"}, headers=a)
    assert up.status_code == 201, up.text
    msg = send(client, a, b_id, kind="viewonce", attachment_id=up.json()["id"])
    assert msg.status_code == 201, msg.text
    return a, b, msg.json()["id"], up.json()["id"]


def _state(client, h, other_id, mid):
    rows = client.get(f"/api/messages/{other_id}", headers=h).json()
    return next(m for m in rows if m["id"] == mid)


def test_an_opened_view_once_stays_opened_whatever_either_side_sends(client):
    a, b, mid, att = _viewonce(client, "01")
    a_id, b_id = _me_id(client, a), _me_id(client, b)
    assert client.post(f"/api/messages/{mid}/opened", headers=b).status_code == 200
    first = _state(client, b, a_id, mid)
    assert first["opened"] is True

    # Everything either person can send that names this message (or its file), some of it more than once.
    calls = [
        ("POST", f"/api/messages/{mid}/opened", b, None),
        ("POST", f"/api/messages/{mid}/opened", a, None),
        ("POST", f"/api/messages/{mid}/flag", b, {"reason": "screenshot"}),
        ("POST", f"/api/messages/{mid}/flag", b, {"reason": "camera"}),
        ("POST", "/api/messages/read", b, {"with_user": a_id, "up_to": mid}),
        ("POST", f"/api/messages/{mid}/pin", a, None),
        ("DELETE", f"/api/messages/{mid}/pin", b, None),
        ("POST", f"/api/messages/{mid}/send-now", a, None),
        ("GET", f"/api/attachments/{att}", b, None),
        ("GET", f"/api/attachments/{att}", a, None),
    ]
    for method, url, h, body in calls:
        r = client.request(method, url, headers=h, json=body)
        assert r.status_code < 500, f"{method} {url}: {r.status_code} {r.text}"

    for viewer, other in ((b, a_id), (a, b_id)):
        now = _state(client, viewer, other, mid)
        assert now["opened"] is True, f"the message became unopened for {'recipient' if viewer is b else 'sender'}"
        assert now["attachment_id"] is None and now["envelope"] is None, "an opened view-once exposed its content again"
    assert client.get(f"/api/attachments/{att}", headers=b).status_code == 410


def test_opening_twice_does_not_move_the_time_it_was_opened(client):
    from app.db import SessionLocal
    from app.models import Message

    a, b, mid, _ = _viewonce(client, "02")

    async def opened_at():
        async with SessionLocal() as s:
            return (await s.get(Message, mid)).opened_at

    client.post(f"/api/messages/{mid}/opened", headers=b)
    t1 = client.portal.call(opened_at)
    client.post(f"/api/messages/{mid}/opened", headers=b)
    client.post(f"/api/messages/{mid}/flag", headers=b, json={"reason": "camera"})
    assert client.portal.call(opened_at) == t1 and t1 is not None
