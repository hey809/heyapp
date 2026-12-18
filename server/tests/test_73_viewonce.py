"""7.3 B (VERIFY-CONTRACT.md §7.3 B): a view-once photo closed because the viewer's phone saw a camera — or because
the viewer took a screenshot — destroys the photo and tells the SENDER, in red. The viewer's account record is not
touched: no block, no strike. The server's part is the `reason` on the flag and the live event that carries it."""

from e2ee_helpers import send
from sqlalchemy import func, select
from test_features_51 import _db
from test_two_phones import JPG, sign_in

from app.models import Message, Report, User


def _me(client, h):
    return client.get("/api/me", headers=h).json()


def _pair(client, phone_a, phone_b, name_a, name_b):
    a = sign_in(client, phone_a, name_a, name_a.lower().replace(" ", "") + "vo")
    b = sign_in(client, phone_b, name_b, name_b.lower().replace(" ", "") + "vo")
    a_id, b_id = _me(client, a)["id"], _me(client, b)["id"]
    assert client.post("/api/requests", json={"to": b_id}, headers=a).status_code == 201
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    assert client.post(f"/api/requests/{rid}/accept", headers=b).status_code == 200
    return a, b, a_id, b_id


def _viewonce(client, a, b_id):
    up = client.post("/api/attachments", data={"to": b_id, "kind": "viewonce"},
                     files={"file": ("p.jpg", JPG, "image/jpeg")}, headers=a).json()
    return send(client, a, b_id, "viewonce", up["id"]).json(), up["id"]


def test_a_screenshot_tells_the_sender_with_its_own_reason(client):
    a, b, a_id, b_id = _pair(client, "+917300001001", "+917300001002", "Shot Sender", "Shot Viewer")
    msg, att_id = _viewonce(client, a, b_id)
    with client.websocket_connect(f"/api/ws?token={a['Authorization'].split()[1]}") as ws:
        r = client.post(f"/api/messages/{msg['id']}/flag", json={"reason": "screenshot"}, headers=b)
        assert r.status_code == 200 and r.json()["flag"] == "screenshot" and r.json()["opened"] is True
        ev = ws.receive_json()
        assert ev == {"type": "flagged", "id": msg["id"], "by": _me(client, b)["id"], "reason": "screenshot"}
    assert client.get(f"/api/attachments/{att_id}", headers=b).status_code == 410  # the photo is gone
    assert client.get(f"/api/messages/{b_id}", headers=a).json()[-1]["flag"] == "screenshot"


def test_the_camera_reason_is_unchanged_and_is_the_default(client):
    a, b, a_id, b_id = _pair(client, "+917300001003", "+917300001004", "Cam Sender", "Cam Viewer")
    msg, _ = _viewonce(client, a, b_id)
    r = client.post(f"/api/messages/{msg['id']}/flag", json={"reason": "camera"}, headers=b)
    assert r.json()["flag"] == "camera"
    msg2, _ = _viewonce(client, a, b_id)
    r = client.post(f"/api/messages/{msg2['id']}/flag", json={}, headers=b)
    assert r.json()["flag"] == "camera"


def test_any_other_reason_is_refused(client):
    a, b, a_id, b_id = _pair(client, "+917300001005", "+917300001006", "Odd Sender", "Odd Viewer")
    msg, att_id = _viewonce(client, a, b_id)
    for bad in ("recording", "CAMERA", "", None, 1):
        assert client.post(f"/api/messages/{msg['id']}/flag", json={"reason": bad}, headers=b).status_code == 422, bad
    assert _db(client, lambda s: s.get(Message, msg["id"])).flag is None
    assert client.get(f"/api/attachments/{att_id}", headers=b).status_code == 200  # nothing was destroyed


def test_flagging_costs_the_viewer_nothing(client):
    """The owner's decision: a camera detection carries no penalty for the viewer. Nothing is written to their
    account — no report, no suspension, no badge change — and they can go on using Hey."""
    a, b, a_id, b_id = _pair(client, "+917300001007", "+917300001008", "Free Sender", "Free Viewer")
    before = _me(client, b)
    for reason in ("camera", "screenshot"):
        msg, _ = _viewonce(client, a, b_id)
        assert client.post(f"/api/messages/{msg['id']}/flag", json={"reason": reason}, headers=b).status_code == 200
    assert _me(client, b) == before
    assert _db(client, lambda s: s.get(User, b_id)).banned_at is None
    assert _db(client, lambda s: s.scalar(select(func.count()).select_from(Report))) == 0
    assert send(client, b, a_id, "text").status_code == 201


def test_only_the_person_the_photo_was_sent_to_can_flag_it(client):
    a, b, a_id, b_id = _pair(client, "+917300001009", "+917300001010", "Mine Sender", "Mine Viewer")
    msg, att_id = _viewonce(client, a, b_id)
    c = sign_in(client, "+917300001011", "Nosy Third", "nosyvo")
    for h in (a, c):
        assert client.post(f"/api/messages/{msg['id']}/flag", json={"reason": "screenshot"}, headers=h).status_code == 404
    assert _db(client, lambda s: s.get(Message, msg["id"])).flag is None
    assert client.get(f"/api/attachments/{att_id}", headers=b).status_code == 200
