"""End-to-end tests: two (sometimes three) phones against the real API.
Since v5 every phone registers its end-to-end keys right after sign-in (PROTOCOL.md §4.1) and messages carry
envelopes instead of text; `e2ee_helpers.send` / `group_send` build them the way a client would."""

from e2ee_helpers import group_send, register_phone, send

JPG = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffd9")  # tiny valid-looking JPEG header


def sign_in(client, phone, name=None, username=None, verify_all=True, register=True, dob="1990-05-17"):
    """`dob`: since 7.3 a profile is complete only with a date of birth (VERIFY-CONTRACT.md §7.3 E), so the profile
    step sets one, as both apps do. `dob=None` leaves it unset, for the tests that are about that."""
    start = client.post("/api/auth/start", json={"phone": phone}).json()
    assert len(start["demo_code"]) == 6
    out = client.post("/api/auth/verify", json={"phone": phone, "code": start["demo_code"]}).json()
    token = out["token"]
    h = {"Authorization": f"Bearer {token}"}
    if register:
        h, _, _ = register_phone(client, h)  # the app does this before anything else; the token now carries `dev`
    if name:
        patch = {"name": name, "username": username or name.split()[0].lower()}
        if dob:
            patch["dob"] = dob
        r = client.patch("/api/me", json=patch, headers=h)
        assert r.status_code == 200, r.text
    if verify_all:
        set_verified(client, h)
    return h


def set_verified(client, h, face=True, id_=True):
    """v6.0: a client can no longer set its own badges (PATCH face_verified is ignored, /me/id-photo sets nothing).
    Tests that just need a verified person set the flags in the database, as the operator tool does."""
    from app.db import SessionLocal
    from app.models import User

    me_id = client.get("/api/me", headers=h).json()["id"]

    async def run():
        async with SessionLocal() as s:
            u = await s.get(User, me_id)
            u.face_verified, u.id_verified = face, id_
            await s.commit()

    client.portal.call(run)


def test_signup_profile_and_verified_badge(client):
    h = sign_in(client, "+919000000001", verify_all=False)
    me = client.get("/api/me", headers=h).json()
    assert me["profile_complete"] is False and me["verified"] is False and me["alias"].startswith("HEY-")

    assert client.get("/api/username/check?u=Aarav.Shah", headers=h).json()["available"] is True
    assert client.get("/api/username/check?u=ab", headers=h).json()["available"] is False
    r = client.patch("/api/me", json={"name": "Aarav Shah", "username": "@Aarav.Shah", "headline": "CEO", "company": "Peacehaven",
                                       "title": "Chief Executive", "location": "Chennai", "website": "https://peacehaven.co", "bio": "Hi"}, headers=h)
    assert r.status_code == 200
    me = r.json()
    # 7.3 E: name and username are no longer enough — the profile step is finished only with a date of birth
    assert me["username"] == "aarav.shah" and me["profile_complete"] is False and me["verified"] is False
    me = client.patch("/api/me", json={"dob": "1990-05-17"}, headers=h).json()
    assert me["profile_complete"] is True and me["verified"] is False

    # v6.0: the client can't give itself the badge any more — the old calls answer 200 and change nothing
    r = client.patch("/api/me", json={"face_verified": True}, headers=h)
    assert r.status_code == 200 and r.json()["face_verified"] is False
    r = client.post("/api/me/id-photo", files={"file": ("aadhaar.jpg", JPG, "image/jpeg")}, headers=h)
    assert r.status_code == 200 and r.json()["id_verified"] is False and r.json()["verified"] is False
    assert client.get("/api/me/id-photo", headers=h).status_code == 404  # and the upload was not stored
    set_verified(client, h)  # what a passed face + ID check (or the operator) does
    assert client.get("/api/me", headers=h).json()["verified"] is True

    # avatar
    r = client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=h)
    assert r.json()["has_avatar"] is True

    # a second user can't take the username, but can see the avatar and the profile
    h2 = sign_in(client, "+919000000002", "Bina Rao", "bina")
    assert client.get("/api/username/check?u=aarav.shah", headers=h2).json()["available"] is False
    assert client.patch("/api/me", json={"username": "aarav.shah"}, headers=h2).status_code == 400
    me_id = me["id"]
    assert client.get(f"/api/users/{me_id}/avatar", headers=h2).content == JPG
    prof = client.get(f"/api/people/{me_id}", headers=h2).json()
    assert prof["verified"] is True and prof["company"] == "Peacehaven" and prof["bio"] == "Hi" and prof["relation"] == "none"
    assert "phone" not in prof and prof["pair_alias"] is None
    # nobody else has a way to fetch my ID photo (no endpoint takes another user's id)
    h3 = sign_in(client, "+919000000003", verify_all=False)
    assert client.get("/api/me/id-photo", headers=h3).status_code == 404


def test_nobody_until_registered_and_search(client):
    h = sign_in(client, "+919000000011", "Chetan Iyer", "chetan")
    # an account that never finished its profile does not show up anywhere
    client.post("/api/auth/start", json={"phone": "+919000000012"})
    start = client.post("/api/auth/start", json={"phone": "+919000000012"}).json()
    client.post("/api/auth/verify", json={"phone": "+919000000012", "code": start["demo_code"]})
    names = [p["name"] for p in client.get("/api/people?q=", headers=h).json()]
    assert "" not in names
    found = client.get("/api/people?q=aarav", headers=h).json()
    assert any(p["username"] == "aarav.shah" and p["verified"] for p in found)
    assert client.get("/api/people?q=@bina", headers=h).json()[0]["name"] == "Bina Rao"
    assert client.get("/api/people?q=peacehaven", headers=h).json()[0]["username"] == "aarav.shah"
    # phone numbers are not searchable
    assert client.get("/api/people?q=919000000001", headers=h).json() == []


def test_alias_qr_request_accept_pair_alias(client):
    a = sign_in(client, "+919000000021", "Dev Kapoor", "dev")
    b = sign_in(client, "+919000000022", "Esha Nair", "esha")
    alias = client.get("/api/alias", headers=b).json()
    assert alias["alias"].startswith("HEY-") and alias["qr_text"] == "hey://invite/" + alias["alias"]
    old = alias["alias"]

    # rotate: old code dies, QR text changes
    rotated = client.post("/api/alias/rotate", headers=b).json()
    assert rotated["alias"] != old and rotated["qr_text"].endswith(rotated["alias"])
    r = client.post("/api/requests", json={"alias": old}, headers=a)
    assert r.status_code == 404
    # scanning the QR (its text) works, in any case / spacing
    r = client.post("/api/requests", json={"alias": rotated["qr_text"].lower()}, headers=a)
    assert r.status_code == 201 and r.json()["relation"] == "outgoing"
    reqs = client.get("/api/requests", headers=b).json()
    assert reqs["incoming"][0]["person"]["username"] == "dev" and reqs["incoming"][0]["via"] == "alias"

    # no chat / call / pair alias before acceptance (keys are visible while the request is pending, the chat is not)
    b_id = client.get("/api/me", headers=b).json()["id"]
    assert client.get(f"/api/keys/{b_id}", headers=a).status_code == 200
    assert send(client, a, b_id).status_code == 403
    a_id = client.get("/api/me", headers=a).json()["id"]
    assert client.get(f"/api/people/{b_id}", headers=a).json()["pair_alias"] is None

    # accept -> pair alias exists for both, same value
    r = client.post(f"/api/requests/{reqs['incoming'][0]['id']}/accept", headers=b)
    assert r.json()["relation"] == "connected"
    pa = client.get(f"/api/people/{b_id}", headers=a).json()["pair_alias"]
    pb = client.get(f"/api/people/{a_id}", headers=b).json()["pair_alias"]
    assert pa and pa.startswith("PAIR-") and pa == pb
    contacts = client.get("/api/contacts", headers=a).json()
    assert contacts[0]["pair_alias"] == pa and contacts[0]["mine"]["allow_messages"] is True

    # disabled alias can't be used
    client.patch("/api/alias", json={"enabled": False}, headers=b)
    c = sign_in(client, "+919000000023", "Farah Khan", "farah")
    assert client.post("/api/requests", json={"alias": rotated["alias"]}, headers=c).status_code == 404

    # remove connection -> pair alias gone; reconnect -> a new one
    client.post(f"/api/contacts/{b_id}/remove", headers=a)
    assert client.get(f"/api/people/{b_id}", headers=a).json()["pair_alias"] is None
    client.post("/api/requests", json={"to": b_id}, headers=a)
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    client.post(f"/api/requests/{rid}/accept", headers=b)
    assert client.get(f"/api/people/{b_id}", headers=a).json()["pair_alias"] not in (None, pa)


def test_permissions_messages_files_audio_video(client):
    a = sign_in(client, "+919000000031", "Gopal Das", "gopal")
    b = sign_in(client, "+919000000032", "Hema Pillai", "hema")
    a_id = client.get("/api/me", headers=a).json()["id"]
    b_id = client.get("/api/me", headers=b).json()["id"]
    client.post("/api/requests", json={"to": b_id}, headers=a)
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    client.post(f"/api/requests/{rid}/accept", headers=b)

    def upload(h, to, name, ctype, kind="", duration=0):
        return client.post("/api/attachments", data={"to": to, "kind": kind, "duration_ms": duration},
                           files={"file": (name, b"data-" + name.encode(), ctype)}, headers=h)

    # every kind works by default; the server stores every upload as an opaque encrypted blob
    with client.websocket_connect(f"/api/ws?token={b['Authorization'].split()[1]}") as ws:
        for name, ctype, kind in [("doc.pdf", "application/pdf", "file"), ("note.m4a", "audio/mp4", "audio"), ("clip.mp4", "video/mp4", "video"), ("pic.jpg", "application/octet-stream", "image")]:
            up = upload(a, b_id, name, ctype, kind, 3200)
            assert up.status_code == 201 and up.json()["kind"] == kind
            r = send(client, a, b_id, kind, up.json()["id"])
            assert r.status_code == 201, r.text
            m = r.json()
            assert m["filename"] == name and m["size"] > 0 and m["text"] is None and m["envelope"]["dev"] and (m["duration_ms"] == 3200 if kind in ("audio", "video") else True)
            ev = ws.receive_json()
            assert ev["type"] == "message" and ev["message"]["kind"] == kind and ev["message"]["filename"] == name
            assert ev["message"]["envelope"]["dev"] == b_id  # the phone's device id is the user's id
            d = client.get(f"/api/attachments/{up.json()['id']}", headers=b)
            assert d.status_code == 200 and d.content == b"data-" + name.encode() and d.headers["content-type"].startswith("application/octet-stream")
        # Hema turns off files and voice calls from Gopal; turns on "verify face each time"
        r = client.patch(f"/api/contacts/{a_id}/permissions", json={"allow_files": False, "allow_voice_calls": False, "require_face": True}, headers=b)
        assert r.json()["mine"]["allow_files"] is False and r.json()["mine"]["require_face"] is True
        assert ws.receive_json()["type"] == "contacts_changed"

    perms = client.get(f"/api/contacts/{b_id}/permissions", headers=a).json()
    assert perms["theirs"]["allow_files"] is False and perms["theirs"]["require_face"] is True and perms["mine"]["allow_files"] is True
    conv = client.get("/api/conversations", headers=a).json()[0]
    assert conv["contact"]["theirs"]["require_face"] is True
    r = upload(a, b_id, "x.pdf", "application/pdf", "file")
    assert r.status_code == 403 and "files" in r.json()["detail"]
    assert client.post("/api/calls", json={"to": b_id, "kind": "audio"}, headers=a).status_code == 403
    # text still allowed; delete for everyone removes the envelopes
    m = send(client, a, b_id).json()
    assert client.get(f"/api/messages/{a_id}", headers=b).json()[-1]["envelope"]["dev"] == b_id
    with client.websocket_connect(f"/api/ws?token={b['Authorization'].split()[1]}") as ws:
        r = client.delete(f"/api/messages/{m['id']}", headers=a)
        assert r.json()["deleted"] is True and r.json()["text"] is None and r.json()["envelope"] is None
        ev = ws.receive_json()
        assert ev["type"] == "deleted" and ev["id"] == m["id"]
    assert client.delete(f"/api/messages/{m['id']}", headers=b).status_code == 404
    last = client.get(f"/api/messages/{a_id}", headers=b).json()[-1]
    assert last["deleted"] is True and last["text"] is None and last["envelope"] is None


def test_block_hides_everything(client):
    a = sign_in(client, "+919000000041", "Ira Menon", "ira")
    b = sign_in(client, "+919000000042", "Jay Verma", "jay")
    a_id = client.get("/api/me", headers=a).json()["id"]
    b_id = client.get("/api/me", headers=b).json()["id"]
    client.post("/api/requests", json={"to": b_id}, headers=a)
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    client.post(f"/api/requests/{rid}/accept", headers=b)
    assert client.post(f"/api/users/{a_id}/block", headers=b).json()["ok"]
    assert client.get("/api/conversations", headers=a).json() == []
    assert client.get(f"/api/keys/{b_id}", headers=a).status_code == 403
    assert send(client, a, b_id).status_code == 403
    assert client.get(f"/api/people/{b_id}", headers=a).status_code == 404
    assert all(p["id"] != b_id for p in client.get("/api/people?q=jay", headers=a).json())
    assert client.post("/api/requests", json={"to": b_id}, headers=a).status_code == 404
    assert client.get("/api/blocks", headers=b).json()[0]["id"] == a_id
    assert client.get(f"/api/people/{a_id}", headers=b).json()["relation"] == "blocked"
    client.post(f"/api/users/{a_id}/unblock", headers=b)
    assert client.get(f"/api/people/{b_id}", headers=a).json()["relation"] == "none"


def _next(ws, skip=("presence",)):
    """Next event that isn't a presence update (their timing differs between Starlette versions)."""
    while True:
        ev = ws.receive_json()
        if ev.get("type") not in skip:
            return ev


def test_calls_signalling_and_history(client):
    a = sign_in(client, "+919000000051", "Kiran Rao", "kiran")
    b = sign_in(client, "+919000000052", "Lata Jain", "lata")
    a_id = client.get("/api/me", headers=a).json()["id"]
    b_id = client.get("/api/me", headers=b).json()["id"]
    client.post("/api/requests", json={"to": b_id}, headers=a)
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    client.post(f"/api/requests/{rid}/accept", headers=b)
    ta, tb = a["Authorization"].split()[1], b["Authorization"].split()[1]

    assert client.get("/api/calls/ice", headers=a).json()[0]["urls"][0].startswith("stun:")
    # callee offline -> can't call
    r = client.post("/api/calls", json={"to": b_id, "kind": "video"}, headers=a)
    assert r.status_code == 409

    with client.websocket_connect(f"/api/ws?token={ta}") as wsa, client.websocket_connect(f"/api/ws?token={tb}") as wsb:
        call = client.post("/api/calls", json={"to": b_id, "kind": "video"}, headers=a).json()
        assert call["status"] == "ringing" and call["kind"] == "video"
        ev = _next(wsb)
        assert ev["type"] == "call" and ev["event"] == "incoming" and ev["call"]["incoming"] is True
        assert _next(wsa)["event"] == "incoming"
        # busy
        assert client.post("/api/calls", json={"to": a_id, "kind": "audio"}, headers=b).status_code == 409
        client.post(f"/api/calls/{call['id']}/answer", headers=b)
        assert _next(wsa)["event"] == "answered" and _next(wsb)["event"] == "answered"
        # WebRTC signalling relayed
        wsa.send_json({"type": "signal", "call_id": call["id"], "signal": "offer", "data": {"sdp": "v=0"}})
        ev = _next(wsb)
        assert ev == {"type": "signal", "call_id": call["id"], "from": a_id, "signal": "offer", "data": {"sdp": "v=0"}}
        wsb.send_json({"type": "signal", "call_id": call["id"], "signal": "ice", "data": {"candidate": "c"}})
        assert _next(wsa)["signal"] == "ice"
        client.post(f"/api/calls/{call['id']}/end", headers=b)
        assert _next(wsa)["call"]["status"] == "ended"
        _next(wsb)
        # signalling after the call is dropped
        wsa.send_json({"type": "signal", "call_id": call["id"], "signal": "ice", "data": {}})
        # decline path
        call2 = client.post("/api/calls", json={"to": b_id, "kind": "audio"}, headers=a).json()
        _next(wsa); _next(wsb)
        client.post(f"/api/calls/{call2['id']}/decline", headers=b)
        assert _next(wsa)["call"]["status"] == "declined"

    hist = client.get("/api/calls", headers=b).json()
    assert [c["status"] for c in hist[:2]] == ["declined", "ended"] and hist[0]["incoming"] is True and hist[0]["person"]["name"] == "Kiran Rao"


def test_view_once_still_deleted_after_open(client):
    a = sign_in(client, "+919000000061", "Mohan Lal", "mohan")
    b = sign_in(client, "+919000000062", "Nisha Roy", "nisha")
    a_id = client.get("/api/me", headers=a).json()["id"]
    b_id = client.get("/api/me", headers=b).json()["id"]
    client.post("/api/requests", json={"to": b_id}, headers=a)
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    client.post(f"/api/requests/{rid}/accept", headers=b)
    up = client.post("/api/attachments", data={"to": b_id, "kind": "viewonce"}, files={"file": ("p.jpg", JPG, "image/jpeg")}, headers=a).json()
    m = send(client, a, b_id, "viewonce", up["id"]).json()
    assert client.get(f"/api/attachments/{up['id']}", headers=a).status_code == 403
    assert client.get(f"/api/attachments/{up['id']}", headers=b).content == JPG
    assert client.get(f"/api/messages/{a_id}", headers=b).json()[-1]["envelope"]["dev"] == b_id
    assert client.post(f"/api/messages/{m['id']}/opened", headers=b).json()["opened"] is True
    assert client.get(f"/api/attachments/{up['id']}", headers=b).status_code == 410
    assert client.get(f"/api/messages/{a_id}", headers=b).json()[-1]["envelope"] is None  # opened: nothing left to show


def test_wrong_phone_and_logout(client):
    assert client.post("/api/auth/start", json={"phone": "1234567"}).status_code == 400
    h = sign_in(client, "+919000000071", "Om Prakash", "om.p")
    client.post("/api/auth/logout", headers=h)
    assert client.get("/api/me", headers=h).status_code == 401


def test_private_account_linked_devices_groups_and_camera_flag(client):
    a = sign_in(client, "+919000000081", "Priya Sen", "priya")
    b = sign_in(client, "+919000000082", "Qadir Ali", "qadir")
    c = sign_in(client, "+919000000083", "Rhea Das", "rhea")
    a_id = client.get("/api/me", headers=a).json()["id"]
    b_id = client.get("/api/me", headers=b).json()["id"]
    c_id = client.get("/api/me", headers=c).json()["id"]

    # private account: hidden from search, still reachable by alias
    assert any(p["id"] == a_id for p in client.get("/api/people?q=priya", headers=b).json())
    assert client.patch("/api/me", json={"discoverable": False}, headers=a).json()["discoverable"] is False
    assert not any(p["id"] == a_id for p in client.get("/api/people?q=priya", headers=b).json())
    alias = client.get("/api/alias", headers=a).json()["alias"]
    assert client.post("/api/requests", json={"alias": alias}, headers=b).status_code == 201
    rid = client.get("/api/requests", headers=a).json()["incoming"][0]["id"]
    client.post(f"/api/requests/{rid}/accept", headers=a)
    client.post("/api/requests", json={"to": c_id}, headers=a)
    rid = client.get("/api/requests", headers=c).json()["incoming"][0]["id"]
    client.post(f"/api/requests/{rid}/accept", headers=c)

    # linked device (web, old client without keys): start -> phone approves -> web gets token once -> revoke
    start = client.post("/api/devices/link/start", json={"name": "Chrome on Windows"}).json()
    assert start["qr_text"].startswith("hey://link/")
    assert client.get(f"/api/devices/link/{start['link_id']}").json()["status"] == "pending"
    assert client.post("/api/devices/link/approve", json={"code": "hey://link/nope"}, headers=a).status_code == 400
    dev = client.post("/api/devices/link/approve", json={"code": start["qr_text"]}, headers=a).json()
    assert dev["name"] == "Chrome on Windows" and dev["keys"] is None and dev["active"] is False and dev["fingerprint"] is None
    st = client.get(f"/api/devices/link/{start['link_id']}").json()
    assert st["status"] == "approved" and st["token"] and st["user"]["username"] == "priya" and st["device_id"] == dev["id"]
    assert client.get(f"/api/devices/link/{start['link_id']}").json() == {"status": "used", "token": None, "user": None, "device_id": None}
    web = {"Authorization": f"Bearer {st['token']}"}
    assert client.get("/api/conversations", headers=web).json()[0]["contact"]["id"] in (b_id, c_id)
    assert [(d["name"], d["kind"], d["active"]) for d in client.get("/api/devices", headers=a).json()] == [("Chrome on Windows", "web", False), ("Pixel 8", "phone", True)]
    # a device linked without keys can never send
    r = client.post("/api/messages", json={"to": b_id, "kind": "text", "envelopes": []}, headers=web)
    assert r.status_code == 400 and "certified" in r.json()["detail"]
    client.delete(f"/api/devices/{dev['id']}", headers=a)
    assert client.get("/api/me", headers=web).status_code == 401
    assert client.get("/api/me", headers=a).status_code == 200
    assert client.delete(f"/api/devices/{a_id}", headers=a).status_code == 400  # the phone can't remove itself

    # community with a group inside; only connections can be added
    comm = client.post("/api/groups", json={"name": "Peacehaven", "kind": "community", "members": [b_id, c_id]}, headers=a).json()
    assert comm["kind"] == "community" and comm["member_count"] == 3 and comm["my_role"] == "admin"
    grp = client.post("/api/groups", json={"name": "Design", "parent_id": comm["id"], "members": [b_id]}, headers=a).json()
    assert grp["parent_id"] == comm["id"] and grp["member_count"] == 2
    mine = client.get("/api/groups", headers=c).json()
    assert mine[0]["id"] == comm["id"] and mine[0]["groups"][0]["id"] == grp["id"] and mine[0]["groups"][0]["my_role"] is None
    assert client.post(f"/api/groups/{grp['id']}/join", headers=c).json()["my_role"] == "member"
    # b and c are not connected, but b (member) can't add; a admin can only add connections
    assert client.post(f"/api/groups/{grp['id']}/members", json={"members": [c_id]}, headers=b).status_code == 403
    # only admins post in the community announcement chat
    assert group_send(client, b, comm["id"]).status_code == 403
    assert group_send(client, a, comm["id"]).status_code == 201
    with client.websocket_connect(f"/api/ws?token={c['Authorization'].split()[1]}") as ws:
        m = group_send(client, b, grp["id"]).json()
        assert m["text"] is None and m["envelope"]["dev"] == b_id  # the sender's own copy
        ev = ws.receive_json()
        assert ev["type"] == "group_message" and ev["message"]["text"] is None and ev["message"]["sender_name"] == "Qadir Ali"
        assert ev["message"]["envelope"]["dev"] == c_id and ev["message"]["envelope"]["from_dev"] == b_id
        up = client.post(f"/api/groups/{grp['id']}/attachments?kind=file", files={"file": ("plan.pdf", b"pdf", "application/pdf")}, headers=b).json()
        fm = group_send(client, b, grp["id"], "file", up["id"]).json()
        assert fm["filename"] == "plan.pdf"
        ws.receive_json()
        d = client.get(f"/api/groups/{grp['id']}/attachments/{up['id']}", headers=c)
        assert d.content == b"pdf" and d.headers["content-type"].startswith("application/octet-stream")
        assert client.get(f"/api/attachments/{up['id']}", headers=c).status_code == 404  # not via the 1:1 route
    g = client.get(f"/api/groups/{grp['id']}", headers=c).json()
    assert g["unread"] == 2 and g["last_message"]["kind"] == "file" and g["last_message"]["envelope"]["dev"] == c_id
    client.post(f"/api/groups/{grp['id']}/read?up_to={fm['id']}", headers=c)
    assert client.get(f"/api/groups/{grp['id']}", headers=c).json()["unread"] == 0
    msgs = client.get(f"/api/groups/{grp['id']}/messages", headers=c).json()
    # Night 5 (N5-B9-4): a member's view starts when they joined, so the first line is their own joining, not the
    # group's creation (which happened before they were in it).
    assert msgs[0]["kind"] == "system" and msgs[0]["text"].endswith("joined") and msgs[0]["envelope"] is None
    assert [x["envelope"]["dev"] for x in msgs if x["id"] in (m["id"], fm["id"])] == [c_id, c_id]
    # admin deletes someone's message; member leaves; admin removes
    assert client.delete(f"/api/groups/{grp['id']}/messages/{m['id']}", headers=a).json()["deleted"] is True
    assert [x for x in client.get(f"/api/groups/{grp['id']}/messages", headers=c).json() if x["id"] == m["id"]][0]["envelope"] is None
    assert client.post(f"/api/groups/{grp['id']}/leave", headers=c).json()["ok"]
    assert client.post(f"/api/groups/{grp['id']}/members/{b_id}/remove", headers=a).json()["ok"]
    assert client.get(f"/api/groups/{grp['id']}", headers=a).json()["member_count"] == 1

    # view-once: camera detected -> photo destroyed, sender told
    up = client.post("/api/attachments", data={"to": b_id, "kind": "viewonce"}, files={"file": ("p.jpg", JPG, "image/jpeg")}, headers=a).json()
    vo = send(client, a, b_id, "viewonce", up["id"]).json()
    with client.websocket_connect(f"/api/ws?token={a['Authorization'].split()[1]}") as ws:
        r = client.post(f"/api/messages/{vo['id']}/flag", json={"reason": "camera"}, headers=b)
        assert r.json()["flag"] == "camera" and r.json()["opened"] is True
        ev = ws.receive_json()
        assert ev["type"] == "flagged" and ev["id"] == vo["id"] and ev["reason"] == "camera"
    assert client.get(f"/api/attachments/{up['id']}", headers=b).status_code == 410
    assert client.get(f"/api/messages/{b_id}", headers=a).json()[-1]["flag"] == "camera"


def test_twilio_sms(client, monkeypatch):
    """v7.0: Twilio Verify sends the code; we don't generate one. Mock the Twilio client methods."""
    from app import sms
    from app.config import settings

    sent = []
    checked = []

    async def fake_send(phone):
        sent.append(phone)
        return True, "pending"

    async def fake_check(phone, code):
        checked.append((phone, code))
        return True, "approved"

    monkeypatch.setattr(settings, "twilio_account_sid", "ACtest")
    monkeypatch.setattr(settings, "twilio_auth_token", "token")
    monkeypatch.setattr(settings, "twilio_verify_sid", "VAtest")
    monkeypatch.setattr(sms, "send_verification", fake_send)
    monkeypatch.setattr(sms, "check_verification", fake_check)
    monkeypatch.setattr(settings, "demo_otp", False)

    r = client.post("/api/auth/start", json={"phone": "+919000000091"}).json()
    assert "demo_code" not in r or r.get("demo_code") is None
    assert sent == ["+919000000091"]
    r = client.post("/api/auth/verify", json={"phone": "+919000000091", "code": "123456"})
    assert r.status_code == 200
    assert checked == [("+919000000091", "123456")]

    # Twilio send failure -> 502
    async def fail_send(phone):
        sent.append(phone)
        return False, "Service unavailable"

    monkeypatch.setattr(sms, "send_verification", fail_send)
    r = client.post("/api/auth/start", json={"phone": "+919000000092"})
    # Night 5 (N5-A1-5): a sentence, and never the provider's own error text (it used to be quoted to any caller)
    assert r.status_code == 502 and "SMS" in r.json()["detail"] and "Service unavailable" not in r.json()["detail"]

    # Health reports Twilio
    assert client.get("/api/health").json()["sms"] == "twilio"


def test_message_yourself(client):
    h = sign_in(client, "+919000000095", "Sara Lee", "sara")
    me = client.get("/api/me", headers=h).json()["id"]
    assert all(c["contact"]["id"] != me for c in client.get("/api/conversations", headers=h).json())
    m = send(client, h, me)
    assert m.status_code == 201 and m.json()["envelope"]["dev"] == me
    up = client.post("/api/attachments", data={"to": me, "kind": "file"}, files={"file": ("note.pdf", b"x", "application/pdf")}, headers=h).json()
    assert send(client, h, me, "file", up["id"]).status_code == 201
    assert client.get(f"/api/attachments/{up['id']}", headers=h).content == b"x"
    conv = client.get("/api/conversations", headers=h).json()
    assert conv[0]["contact"]["id"] == me and conv[0]["contact"]["via"] == "self" and conv[0]["unread"] == 0
    assert conv[0]["last_message"]["envelope"]["dev"] == me
    first = client.get(f"/api/messages/{me}", headers=h).json()[0]
    assert first["text"] is None and first["envelope"]["c"] == m.json()["envelope"]["c"]
    assert client.post("/api/calls", json={"to": me, "kind": "audio"}, headers=h).status_code == 400
    vo = client.post("/api/attachments", data={"to": me, "kind": "viewonce"}, files={"file": ("p.jpg", JPG, "image/jpeg")}, headers=h).json()
    assert send(client, h, me, "viewonce", vo["id"]).status_code == 400


def test_web_link_current_logout_and_spa(client, tmp_path, monkeypatch):
    h = sign_in(client, "+919000000097", "Tara Nair", "tara")
    start = client.post("/api/devices/link/start", json={"name": "Chrome on Windows"}).json()
    client.post("/api/devices/link/approve", json={"code": start["qr_text"]}, headers=h)
    token = client.get(f"/api/devices/link/{start['link_id']}").json()["token"]
    web = {"Authorization": f"Bearer {token}"}
    cur = client.get("/api/devices/current", headers=web).json()
    assert cur["name"] == "Chrome on Windows" and cur["current"] is True
    assert client.get("/api/devices/current", headers=h).json()["kind"] == "phone"  # the registered phone
    assert client.post("/api/devices/logout", headers=h).status_code == 400
    assert client.post("/api/devices/logout", headers=web).json()["ok"]
    assert client.get("/api/me", headers=web).status_code == 401
    assert client.get("/api/me", headers=h).status_code == 200
    # unknown API paths stay JSON 404s; docs still served
    assert client.get("/api/nope").status_code == 404
    assert client.get("/docs").status_code == 200
