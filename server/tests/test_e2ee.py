"""End-to-end encryption on the server (PROTOCOL.md §4, §5): keys, linking, bundles, envelopes, per-device delivery,
prekey rotation, identity re-issue and the one-time v5 switch-over. Keys and signatures are real (PyNaCl); envelope
contents are dummies because the server never opens them."""

from e2ee_helpers import (
    DeviceKeys,
    dummy_envelope,
    group_send,
    link_web,
    register_phone,
    send,
    token_of,
)
from test_two_phones import JPG, sign_in


def _me(client, h):
    return client.get("/api/me", headers=h).json()["id"]


def _connect(client, a, b):
    client.post("/api/requests", json={"to": _me(client, b)}, headers=a)
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    assert client.post(f"/api/requests/{rid}/accept", headers=b).status_code == 200


def _next(ws, want=("message", "group_message")):
    while True:
        ev = ws.receive_json()
        if ev.get("type") in want:
            return ev


def test_health_reports_e2ee(client):
    h = client.get("/api/health").json()
    assert h["version"] == "8.0.0" and h["e2ee"] is True and h["push"] is False


def test_phone_registration_and_token_refresh(client):
    old = sign_in(client, "+919000000301", "Anil Kumar", "anil", register=False)
    me = _me(client, old)
    keys = DeviceKeys()
    body = {"kind": "phone", "name": "Galaxy S24", **keys.public(), "cert": keys.self_cert(me)}

    # bad signatures are refused
    assert client.post("/api/keys/device", json={**body, "spk_sig": DeviceKeys().spk_sig()}, headers=old).status_code == 400
    assert client.post("/api/keys/device", json={**body, "cert": keys.self_cert("someone-else")}, headers=old).status_code == 400
    assert client.post("/api/keys/device", json={k: v for k, v in body.items() if k != "cert"}, headers=old).status_code == 400

    r = client.post("/api/keys/device", json=body, headers=old)
    assert r.status_code == 200, r.text
    out = r.json()
    dev = out["device"]
    assert dev["id"] == me and dev["kind"] == "phone" and dev["active"] is True and dev["name"] == "Galaxy S24" and dev["current"] is True
    assert dev["sign_pk"] == keys.sign_pk and len(dev["fingerprint"]) == 27  # 20 bytes base64url
    new = {"Authorization": f"Bearer {out['token']}"}
    assert client.get("/api/devices/current", headers=new).json()["id"] == me

    bundle = client.get(f"/api/keys/{me}", headers=new).json()
    assert bundle == {"user_id": me, "identity_pk": keys.sign_pk, "devices": [
        {"device_id": me, "kind": "phone", "sign_pk": keys.sign_pk, "cert": body["cert"], "spk_id": 1, "spk_pk": keys.spk_pk(), "spk_sig": keys.spk_sig()}
    ]}

    # the old token (no `dev`) still works for everything except sending
    assert client.get("/api/me", headers=old).status_code == 200
    assert client.get("/api/conversations", headers=old).status_code == 200
    r = client.post("/api/messages", json={"to": me, "kind": "text", "text": "hi"}, headers=old)
    assert r.status_code == 400 and r.json()["detail"] == "Update Hey to keep messaging."
    assert send(client, new, me).status_code == 201
    assert client.get(f"/api/messages/{me}", headers=old).json()[-1]["envelope"] is None
    assert client.get(f"/api/messages/{me}", headers=new).json()[-1]["envelope"]["dev"] == me

    # re-registering with the same key keeps the identity (and the token)
    again = client.post("/api/keys/device", json=body, headers=new)
    assert again.status_code == 200 and client.get("/api/me", headers=new).status_code == 200


def test_link_certify_and_bundle(client):
    a = sign_in(client, "+919000000311", "Bela Shah", "bela", register=False)
    a, _, a_keys = register_phone(client, a)
    a_id = _me(client, a)
    b = sign_in(client, "+919000000312", "Chirag Mehta", "chirag")
    _connect(client, a, b)

    web, web_id, web_keys, appr = link_web(client, a, a_keys, certify=False)
    assert appr["keys"] == {"device_id": web_id, "sign_pk": web_keys.sign_pk}
    assert appr["kind"] == "web" and appr["active"] is False
    # not active yet: not in the bundle, can't send
    assert [d["device_id"] for d in client.get(f"/api/keys/{a_id}", headers=b).json()["devices"]] == [a_id]
    assert send(client, web, a_id).status_code == 400
    # only the phone certifies, and only with a cert from the account identity key
    cert = a_keys.cert_for(web_id, web_keys.sign_pk)
    assert client.post("/api/keys/certify", json={"device_id": web_id, "cert": cert}, headers=web).status_code == 403
    assert client.post("/api/keys/certify", json={"device_id": web_id, "cert": web_keys.cert_for(web_id, web_keys.sign_pk)}, headers=a).status_code == 400
    assert client.post("/api/keys/certify", json={"device_id": web_id, "cert": cert}, headers=b).status_code == 404  # not b's device
    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as ws:
        r = client.post("/api/keys/certify", json={"device_id": web_id, "cert": cert}, headers=a)
        assert r.status_code == 200 and r.json()["active"] is True
        assert _next(ws, ("devices_changed",))["type"] == "devices_changed"

    devs = {d["id"]: d for d in client.get("/api/devices", headers=a).json()}
    assert devs[web_id]["active"] is True and devs[web_id]["kind"] == "web" and devs[a_id]["kind"] == "phone"
    assert devs[web_id]["fingerprint"] and devs[web_id]["fingerprint"] != devs[a_id]["fingerprint"]
    bundle = client.get(f"/api/keys/{a_id}", headers=b).json()
    assert bundle["identity_pk"] == a_keys.sign_pk
    assert {d["device_id"]: d["kind"] for d in bundle["devices"]} == {a_id: "phone", web_id: "web"}
    assert [d for d in bundle["devices"] if d["device_id"] == web_id][0]["cert"] == cert

    # a link start with half the keys, or a bad prekey signature, is refused
    assert client.post("/api/devices/link/start", json={"name": "X", "sign_pk": web_keys.sign_pk}).status_code == 400
    bad = {**DeviceKeys().public(), "spk_sig": web_keys.spk_sig()}
    assert client.post("/api/devices/link/start", json={"name": "X", **bad}).status_code == 400

    # revoking drops it from bundles at once
    client.delete(f"/api/devices/{web_id}", headers=a)
    assert [d["device_id"] for d in client.get(f"/api/keys/{a_id}", headers=b).json()["devices"]] == [a_id]


def test_bundle_visibility(client):
    a = sign_in(client, "+919000000321", "Deepa Nair", "deepa")
    b = sign_in(client, "+919000000322", "Eshan Gupta", "eshan")
    c = sign_in(client, "+919000000323", "Fatima Shaikh", "fatima")
    d = sign_in(client, "+919000000324", "Gaurav Joshi", "gaurav")
    a_id, b_id, c_id, d_id = (_me(client, h) for h in (a, b, c, d))

    assert client.get(f"/api/keys/{a_id}", headers=a).status_code == 200  # myself
    assert client.get(f"/api/keys/{b_id}", headers=a).status_code == 403  # a stranger
    assert client.get("/api/keys/nobody", headers=a).status_code == 404
    # pending request, either direction
    client.post("/api/requests", json={"to": b_id}, headers=a)
    assert client.get(f"/api/keys/{b_id}", headers=a).status_code == 200
    assert client.get(f"/api/keys/{a_id}", headers=b).status_code == 200
    # declined → gone again
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    client.post(f"/api/requests/{rid}/decline", headers=b)
    assert client.get(f"/api/keys/{b_id}", headers=a).status_code == 403
    # connection
    _connect(client, a, c)
    assert client.get(f"/api/keys/{c_id}", headers=a).status_code == 200
    # fellow group member (c and d aren't connected, but share a group made by a)
    _connect(client, a, d)
    g = client.post("/api/groups", json={"name": "Keys", "members": [c_id, d_id]}, headers=a).json()
    assert client.get(f"/api/keys/{d_id}", headers=c).status_code == 200
    assert client.get(f"/api/keys/{c_id}", headers=b).status_code == 403
    keys = client.get(f"/api/groups/{g['id']}/keys", headers=c).json()
    assert {k["user_id"] for k in keys} == {a_id, c_id, d_id} and all(k["devices"] for k in keys)
    assert client.get(f"/api/groups/{g['id']}/keys", headers=b).status_code == 404  # members only
    # after leaving, no shared group: keys hidden again
    client.post(f"/api/groups/{g['id']}/leave", headers=d)
    assert client.get(f"/api/keys/{d_id}", headers=c).status_code == 403


def test_envelope_set_is_checked_and_each_device_gets_its_own(client):
    a = sign_in(client, "+919000000331", "Hari Prasad", "hari", register=False)
    a, _, a_keys = register_phone(client, a)
    b = sign_in(client, "+919000000332", "Indu Rao", "indu")
    a_id, b_id = _me(client, a), _me(client, b)
    _connect(client, a, b)
    a_web, a_web_id, _, _ = link_web(client, a, a_keys)

    full = [dummy_envelope(a_id, b_id), dummy_envelope(a_web_id, b_id), dummy_envelope(b_id, b_id)]

    def post(envs, h=b, **extra):
        return client.post("/api/messages", json={"to": a_id, "kind": "text", "envelopes": envs, **extra}, headers=h)

    # missing a device (a's web, e.g. a stale bundle) → clients refetch and resend
    r = post(full[:1] + full[2:])
    assert r.status_code == 400 and r.json()["detail"] == "Missing a device — refresh keys and retry"
    r = post(full[:2])  # missing the sender's own phone
    assert r.status_code == 400 and r.json()["detail"] == "Missing a device — refresh keys and retry"
    assert post(full + [dummy_envelope("not-a-device", b_id)]).status_code == 400  # unknown device
    assert post(full + [full[0]]).status_code == 400  # duplicate
    assert post([dict(e, from_dev=a_id) for e in full]).status_code == 400  # claims another sender device
    assert post(full, text="plaintext").status_code == 422  # text is gone
    assert post([dict(full[0], n="short")] + full[1:]).status_code == 422
    r = post(full)
    assert r.status_code == 201, r.text
    msg = r.json()
    assert msg["text"] is None and msg["envelope"]["dev"] == b_id and msg["envelope"]["c"] == full[2]["c"]

    # each device sees only its own envelope
    on_phone = client.get(f"/api/messages/{b_id}", headers=a).json()[-1]
    on_web = client.get(f"/api/messages/{b_id}", headers=a_web).json()[-1]
    assert on_phone["id"] == on_web["id"] == msg["id"]
    assert on_phone["envelope"] == {"dev": a_id, "from_dev": b_id, "eph": full[0]["eph"], "spk": 1, "n": full[0]["n"], "c": full[0]["c"]}
    assert on_web["envelope"]["dev"] == a_web_id and on_web["envelope"]["c"] == full[1]["c"]
    conv_web = client.get("/api/conversations", headers=a_web).json()[0]
    assert conv_web["last_message"]["envelope"]["dev"] == a_web_id

    # a contact who hasn't opened the new Hey (no keys yet) can't be messaged
    c = sign_in(client, "+919000000333", "Jaya Bose", "jaya", register=False)
    _connect(client, a, c)
    r = send(client, a, _me(client, c))
    assert r.status_code == 400 and "hasn't opened the new Hey" in r.json()["detail"]


def test_websocket_delivers_per_device_envelopes(client):
    a = sign_in(client, "+919000000341", "Kavya Iyer", "kavya", register=False)
    a, _, a_keys = register_phone(client, a)
    b = sign_in(client, "+919000000342", "Lokesh Pal", "lokesh")
    a_id, b_id = _me(client, a), _me(client, b)
    _connect(client, a, b)
    a_web, a_web_id, _, _ = link_web(client, a, a_keys)

    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as ws_phone, \
            client.websocket_connect(f"/api/ws?token={token_of(a_web)}") as ws_web, \
            client.websocket_connect(f"/api/ws?token={token_of(b)}") as ws_b:
        assert send(client, b, a_id).status_code == 201
        assert _next(ws_phone)["message"]["envelope"]["dev"] == a_id
        assert _next(ws_web)["message"]["envelope"]["dev"] == a_web_id
        assert _next(ws_b)["message"]["envelope"]["dev"] == b_id  # the sender's own copy
        # sent from a's web: a's phone gets its copy too
        assert send(client, a_web, b_id).status_code == 201
        ev = _next(ws_phone)
        assert ev["message"]["envelope"] == {**ev["message"]["envelope"], "dev": a_id, "from_dev": a_web_id}
        assert _next(ws_web)["message"]["envelope"]["dev"] == a_web_id
        assert _next(ws_b)["message"]["envelope"]["dev"] == b_id
        # group messages too
        g = client.post("/api/groups", json={"name": "Duo", "members": [b_id]}, headers=a).json()
        assert group_send(client, b, g["id"]).status_code == 201
        assert _next(ws_phone)["message"]["envelope"]["dev"] == a_id
        assert _next(ws_web)["message"]["envelope"]["dev"] == a_web_id
        assert _next(ws_b)["message"]["envelope"]["dev"] == b_id
        # a group message missing a member's device is refused
        r = client.post(f"/api/groups/{g['id']}/messages", json={"kind": "text", "envelopes": [dummy_envelope(b_id, b_id), dummy_envelope(a_id, b_id)]}, headers=b)
        assert r.status_code == 400 and r.json()["detail"] == "Missing a device — refresh keys and retry"
    grp = client.get(f"/api/groups/{g['id']}", headers=a_web).json()
    assert grp["last_message"]["envelope"]["dev"] == a_web_id
    assert [x["last_message"]["envelope"] for x in client.get("/api/groups", headers=a).json() if x["id"] == g["id"]][0]["dev"] == a_id


def test_prekey_rotation_and_web_refresh(client):
    a = sign_in(client, "+919000000351", "Manoj Das", "manoj", register=False)
    a, _, a_keys = register_phone(client, a)
    a_id = _me(client, a)
    web, web_id, web_keys, _ = link_web(client, a, a_keys)

    new = a_keys.rotate()
    assert client.post("/api/keys/prekey", json={**new, "spk_sig": web_keys.spk_sig(new["spk_id"])}, headers=a).status_code == 400  # wrong key
    r = client.post("/api/keys/prekey", json=new, headers=a)
    assert r.status_code == 200 and r.json()["id"] == a_id
    phone = [d for d in client.get(f"/api/keys/{a_id}", headers=a).json()["devices"] if d["device_id"] == a_id][0]
    assert phone["spk_id"] == 2 and phone["spk_pk"] == new["spk_pk"]
    old_id = {"spk_id": 1, "spk_pk": a_keys.spk_pk(), "spk_sig": a_keys.spk_sig(1)}
    assert client.post("/api/keys/prekey", json=old_id, headers=a).status_code == 400  # ids don't go backwards
    # an old phone token without a device can't rotate
    old = sign_in(client, "+919000000351", register=False, verify_all=False)
    assert client.post("/api/keys/prekey", json=new, headers=old).status_code == 400

    # the web device rotates via /api/keys/prekey, or refreshes via /api/keys/device with kind "web"
    assert client.post("/api/keys/prekey", json=web_keys.rotate(), headers=web).status_code == 200
    refresh = web_keys.rotate()
    r = client.post("/api/keys/device", json={"kind": "web", "sign_pk": web_keys.sign_pk, **refresh}, headers=web)
    assert r.status_code == 200 and r.json()["device"]["id"] == web_id
    other = DeviceKeys()
    assert client.post("/api/keys/device", json={"kind": "web", **other.public()}, headers=web).status_code == 400  # different sign_pk
    assert client.post("/api/keys/device", json={"kind": "web", **other.public()}, headers=a).status_code == 400  # the phone isn't web
    assert client.post("/api/keys/device", json={"kind": "phone", **other.public(), "cert": other.self_cert(a_id)}, headers=web).status_code == 403
    w = [d for d in client.get(f"/api/keys/{a_id}", headers=a).json()["devices"] if d["device_id"] == web_id][0]
    assert w["spk_id"] == 3 and w["spk_pk"] == refresh["spk_pk"]


def test_phone_reinstall_reissues_identity(client):
    a = sign_in(client, "+919000000361", "Neha Kulkarni", "neha", register=False)
    a, _, a_keys = register_phone(client, a)
    b = sign_in(client, "+919000000362", "Om Shetty", "oms")
    a_id = _me(client, a)
    _connect(client, a, b)
    web, web_id, web_keys, _ = link_web(client, a, a_keys)
    assert len(client.get(f"/api/keys/{a_id}", headers=b).json()["devices"]) == 2

    # the app is re-installed: sign in again, new keys
    fresh = sign_in(client, "+919000000361", register=False, verify_all=False)
    fresh, dev, new_keys = register_phone(client, fresh)
    assert dev["active"] is True
    bundle = client.get(f"/api/keys/{a_id}", headers=b).json()
    assert bundle["identity_pk"] == new_keys.sign_pk != a_keys.sign_pk
    assert [d["device_id"] for d in bundle["devices"]] == [a_id]  # the web device waits for a new cert
    assert client.get("/api/me", headers=a).status_code == 401  # the old install's device token is gone
    assert {d["id"]: d["active"] for d in client.get("/api/devices", headers=fresh).json()}[web_id] is False
    assert send(client, web, _me(client, b)).status_code == 400
    # a cert made with the old identity no longer works; one from the new identity does
    assert client.post("/api/keys/certify", json={"device_id": web_id, "cert": a_keys.cert_for(web_id, web_keys.sign_pk)}, headers=fresh).status_code == 400
    assert client.post("/api/keys/certify", json={"device_id": web_id, "cert": new_keys.cert_for(web_id, web_keys.sign_pk)}, headers=fresh).status_code == 200
    assert len(client.get(f"/api/keys/{a_id}", headers=b).json()["devices"]) == 2


def test_switchover_runs_exactly_once(client):
    from sqlalchemy import select, text

    from app.config import settings
    from app.db import E2EE_SWITCHOVER_KEY, SessionLocal, engine, run_switchover
    from app.models import Attachment, Envelope, GroupMessage, Message

    a = sign_in(client, "+919000000371", "Pooja Reddy", "pooja")
    b = sign_in(client, "+919000000372", "Rahul Sinha", "rahul")
    a_id, b_id = _me(client, a), _me(client, b)
    _connect(client, a, b)
    up = client.post("/api/attachments", data={"to": b_id, "kind": "file"}, files={"file": ("x.pdf", b"x", "application/pdf")}, headers=a).json()
    assert send(client, a, b_id, "file", up["id"]).status_code == 201
    g = client.post("/api/groups", json={"name": "Old times", "members": [b_id]}, headers=a).json()
    assert group_send(client, a, g["id"]).status_code == 201
    client.post(f"/api/groups/{g['id']}/avatar", files={"file": ("g.jpg", JPG, "image/jpeg")}, headers=a)
    assert (settings.attachments_dir / up["id"]).exists()

    async def counts():
        async with SessionLocal() as s:
            msgs = len((await s.execute(select(Message.id))).all())
            gms = [m.kind for m in (await s.execute(select(GroupMessage).where(GroupMessage.group_id == g["id"]))).scalars()]
            envs = len((await s.execute(select(Envelope.id))).all())
            att = await s.get(Attachment, up["id"])
            return msgs, gms, envs, att

    async def rerun():
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM meta WHERE key = :k"), {"k": E2EE_SWITCHOVER_KEY})
            first = await run_switchover(conn)
            second = await run_switchover(conn)
        return first, second

    async def run_again():
        async with engine.begin() as conn:
            return await run_switchover(conn)

    # already done at startup → nothing happens
    assert client.portal.call(run_again) is False
    msgs, gms, envs, att = client.portal.call(counts)
    assert msgs >= 1 and "text" in gms and envs >= 1 and att is not None

    # pretend this database is upgrading now: it runs once, and only once
    assert client.portal.call(rerun) == (True, False)
    msgs, gms, envs, att = client.portal.call(counts)
    assert msgs == 0 and gms == ["system"] and envs == 0 and att is None
    assert not (settings.attachments_dir / up["id"]).exists()
    assert client.get(f"/api/groups/{g['id']}/avatar", headers=b).status_code == 200  # group photo kept
    # (v6.0: /api/me/id-photo no longer stores anything, so there is no ID photo to keep)
    assert client.get(f"/api/groups/{g['id']}/messages", headers=b).json()[0]["text"].startswith("Pooja Reddy created")
