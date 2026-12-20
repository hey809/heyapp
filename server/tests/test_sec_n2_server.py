"""Security audit, night 2 (21 Dec 2026) — docs/SECURITY-AUDIT.md, section "Night 2".

One test per server finding of that audit. The six written on 20 Dec were strict-xfail until server-qa fixed them in
7f4e0e8, and V1/V2 (verification pass) until 631dcad; they now pass and guard those fixes. Tests added by the verification pass (21 Dec) for gaps that fix left
open are marked `xfail(strict=True)` with the finding id: when the owner closes one, its test passes, strict xfail
turns the suite red, and whoever fixed it removes the marker so the test guards the fix from then on.

Phone numbers +91900990000x / +91900990001x and the "Qx Sectest" names are used only by this file, so people search
in other tests never finds them."""

import contextlib
import pathlib

import pytest
from starlette.websockets import WebSocketDisconnect

from e2ee_helpers import DeviceKeys, link_web, register_phone, send, token_of
from test_two_phones import JPG, sign_in


def _me(client, h):
    return client.get("/api/me", headers=h).json()["id"]


def _otp_token(client, phone):
    """What /auth/verify hands out: a token with no device in it (the app swaps it for a device token next)."""
    code = client.post("/api/auth/start", json={"phone": phone}).json()["demo_code"]
    out = client.post("/api/auth/verify", json={"phone": phone, "code": code})
    assert out.status_code == 200, out.text
    return {"Authorization": f"Bearer {out.json()['token']}"}


def _connect(client, a, b):
    client.post("/api/requests", json={"to": _me(client, b)}, headers=a)
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    assert client.post(f"/api/requests/{rid}/accept", headers=b).status_code == 200


# ---- N2-H1: a sign-in token with no device outlives a new identity and can take the identity back -----------------

def test_old_signin_token_cannot_retake_identity_after_owner_re_registers(client):
    phone = "+919009900001"
    # The attacker once completed the SMS step (SIM swap, a stolen phone showing the code on its lock screen) and
    # kept the token /auth/verify returned. It carries no device, so `_is_phone` treats it as the phone.
    attacker = _otp_token(client, phone)

    # The owner gets the number back, signs in on their new phone and registers a fresh identity key — the
    # documented "re-install / new phone" path, which is supposed to sign every earlier install out.
    owner_signin = _otp_token(client, phone)
    owner, _, _ = register_phone(client, owner_signin, name="Owner's new phone")
    assert client.get("/api/me", headers=owner).status_code == 200

    # The attacker's month-old token should be dead now. Today it still opens the account and can re-register
    # the identity with the attacker's own key — which silently signs the owner's phone out instead.
    mallory = DeviceKeys()
    me = _me(client, owner)
    r = client.post("/api/keys/device", json={"kind": "phone", "name": "x", **mallory.public(), "cert": mallory.self_cert(me)},
                    headers=attacker)
    assert r.status_code in (401, 403), f"stale deviceless token re-registered the identity: {r.status_code}"


def test_signing_in_again_with_the_same_key_kills_earlier_signin_tokens(client):
    phone = "+919009900012"
    owner_first = _otp_token(client, phone)
    owner, _, keys = register_phone(client, owner_first)
    me = _me(client, owner)
    attacker = _otp_token(client, phone)  # read off the lock screen; kept, not used yet
    # The owner notices the stray code and signs in again on their own phone, which still has its keys.
    register_phone(client, _otp_token(client, phone), keys=keys)
    mallory = DeviceKeys()
    r = client.post("/api/keys/device", json={"kind": "phone", "name": "x", **mallory.public(), "cert": mallory.self_cert(me)},
                    headers=attacker)
    assert r.status_code in (401, 403), f"an earlier sign-in token still re-registered the identity: {r.status_code}"


# ---- N2-M1: revoking a device / signing out does not close its live socket ---------------------------------------

def _drain_until(ws, wanted):
    """Frames until one of type `wanted` (returned) or the server closes the socket (None)."""
    while True:
        try:
            ev = ws.receive_json()
        except WebSocketDisconnect:
            return None
        if ev.get("type") in wanted:
            return ev


def test_revoked_device_socket_is_closed(client):
    a = sign_in(client, "+919009900002", "Qx Sectest A", "qx_secn2_a", register=False)
    b = sign_in(client, "+919009900003", "Qx Sectest B", "qx_secn2_b")
    phone_h, _, keys = register_phone(client, a)
    web_h, web_id, _, _ = link_web(client, phone_h, keys)

    with client.websocket_connect(f"/api/ws?token={token_of(web_h)}") as ws:
        # The owner removes the browser from their phone (lost laptop, shared computer).
        assert client.delete(f"/api/devices/{web_id}", headers=phone_h).status_code == 200
        assert client.get("/api/me", headers=web_h).status_code == 401  # the token is dead for HTTP...
        # ...but the socket stays open and keeps streaming who contacts the owner and when.
        client.post("/api/requests", json={"to": _me(client, phone_h)}, headers=b)
        ev = _drain_until(ws, ("requests_changed",))
        assert ev is None, f"revoked device still received: {ev}"


def test_sign_out_everywhere_closes_sockets(client):
    a = sign_in(client, "+919009900004", "Qx Sectest C", "qx_secn2_c")
    b = sign_in(client, "+919009900005", "Qx Sectest D", "qx_secn2_d")
    a_id = _me(client, a)
    with client.websocket_connect(f"/api/ws?token={token_of(a)}") as ws:
        assert client.post("/api/auth/logout", headers=a).status_code == 200
        assert client.get("/api/me", headers=a).status_code == 401
        client.post("/api/requests", json={"to": a_id}, headers=b)
        ev = _drain_until(ws, ("requests_changed",))
        assert ev is None, f"signed-out socket still received: {ev}"


def test_re_registering_the_identity_closes_the_old_installs_socket(client):
    old = sign_in(client, "+919009900010", "Qx Sectest I", "qx_secn2_i")  # the stolen phone, signed in
    b = sign_in(client, "+919009900011", "Qx Sectest J", "qx_secn2_j")
    a_id = _me(client, old)
    with client.websocket_connect(f"/api/ws?token={token_of(old)}") as ws:
        # The owner signs in on a new phone: a new identity key, so the old install is signed out...
        new, _, _ = register_phone(client, _otp_token(client, "+919009900010"), name="New phone")
        assert client.get("/api/me", headers=old).status_code == 401
        assert client.get("/api/me", headers=new).status_code == 200
        # ...over HTTP. Its socket (device id = user id, the same as the new phone's) keeps receiving.
        client.post("/api/requests", json={"to": a_id}, headers=b)
        ev = _drain_until(ws, ("requests_changed",))
        assert ev is None, f"the replaced install's socket still received: {ev}"


# ---- N2-M4: the web catch-all resolves any absolute path the request names (Windows: UNC → NTLM leak) -------------

def test_web_catch_all_never_touches_paths_outside_web_dir(client, monkeypatch):
    from app.main import WEB_DIR

    touched: list[str] = []
    real_resolve = pathlib.Path.resolve

    def spy(self, *args, **kwargs):
        touched.append(str(self))
        return real_resolve(self, *args, **kwargs)

    monkeypatch.setattr(pathlib.Path, "resolve", spy)
    # "%2F" decodes to "/", so the route's `path` is "/etc/hostname" and `WEB_DIR / path` is just "/etc/hostname".
    # On Windows the same request with "%5C%5Cattacker%5Cshare%5Cx" gives "\\attacker\share\x": resolve() and
    # is_file() then reach out over SMB (CVE-2026-48818 is this bug in Starlette's StaticFiles; this is our copy).
    client.get("/%2Fetc%2Fhostname")
    web = str(WEB_DIR.resolve())
    outside = [p for p in touched if not p.startswith(web) and "hostname" in p]
    assert not outside, f"the catch-all resolved a path outside {web}: {outside}"


# ---- N2-L1: a group's photo is served to anyone signed in ----------------------------------------------------------

def test_group_photo_is_for_members_only(client):
    a = sign_in(client, "+919009900006", "Qx Sectest E", "qx_secn2_e")
    b = sign_in(client, "+919009900007", "Qx Sectest F", "qx_secn2_f")
    stranger = sign_in(client, "+919009900008", "Qx Sectest G", "qx_secn2_g")
    _connect(client, a, b)
    g = client.post("/api/groups", json={"name": "Family", "members": [_me(client, b)]}, headers=a)
    assert g.status_code == 201, g.text
    gid = g.json()["id"]
    assert client.post(f"/api/groups/{gid}/avatar", files={"file": ("g.jpg", JPG, "image/jpeg")}, headers=a).status_code == 200
    assert client.get(f"/api/groups/{gid}/avatar", headers=b).status_code == 200  # a member: fine
    r = client.get(f"/api/groups/{gid}/avatar", headers=stranger)
    assert r.status_code == 404, f"non-member got the group photo: {r.status_code}"


# ---- N2-L2: profile/group photos are served with whatever Content-Type the uploader claimed -------------------------

def test_avatar_is_never_served_as_active_content(client):
    a = sign_in(client, "+919009900009", "Qx Sectest H", "qx_secn2_h")
    page = b"<html><script>alert(document.domain)</script></html>"
    up = client.post("/api/me/avatar", files={"file": ("x.html", page, "text/html")}, headers=a)
    if up.status_code != 200:
        return  # refused at upload: also a fix
    r = client.get(f"/api/users/{_me(client, a)}/avatar", headers=a)
    assert r.status_code == 200
    ctype = r.headers.get("content-type", "")
    assert ctype.startswith("image/") and "svg" not in ctype and r.headers.get("x-content-type-options") == "nosniff", ctype


# ---- wave 3 check: sockets that have not authenticated yet ------------------------------------------------------

@pytest.mark.xfail(strict=True, reason="N2-W1 (wave 3 check): /api/ws accepts any number of not-yet-authenticated sockets "
                                       "from one address and holds each for 10 s waiting for the auth frame "
                                       "(server-qa: cap pending sockets per address, e.g. 20, and overall)")
def test_unauthenticated_sockets_are_capped_per_address(client):
    refused = 0
    with contextlib.ExitStack() as stack:
        for _ in range(21):
            try:
                stack.enter_context(client.websocket_connect("/api/ws"))  # no token anywhere: waits for {"type":"auth"}
            except WebSocketDisconnect:
                refused += 1
    assert refused >= 1, "21 sockets from one address all held open before authenticating"


@pytest.mark.xfail(strict=True, reason="N2-W2 (wave 3 check): the client_id repeat is answered before the sender is "
                                       "checked against the chat, so a blocked sender keeps reading the message's "
                                       "state (read receipt) for 24 h (server-qa: run find_repeat after require_allowed "
                                       "/ _require_member)")
def test_a_blocked_sender_gets_no_answer_for_a_repeated_client_id(client):
    a = sign_in(client, "+919009900013", "Qx Sectest K", "qx_secn2_k")
    b = sign_in(client, "+919009900014", "Qx Sectest L", "qx_secn2_l")
    _connect(client, a, b)
    b_id = _me(client, b)
    first = send(client, a, b_id, extra={"client_id": "qxsecn2clientid01"})
    assert first.status_code == 201, first.text
    assert client.post(f"/api/users/{_me(client, a)}/block", headers=b).status_code == 200
    again = send(client, a, b_id, extra={"client_id": "qxsecn2clientid01"})
    assert again.status_code != 201, "a blocked sender was answered with the stored message (and its read state)"
