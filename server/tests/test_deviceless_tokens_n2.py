"""Night 2, N2-H1 follow-ups (docs/SECURITY-AUDIT.md). The fix: a device-less token (what /auth/verify returns) carries
`pv`, the phone device's token version; registering a new identity bumps it. These pin the edges the security test
(tests/test_sec_n2_server.py) does not: tokens minted before the fix, and that linked browsers are NOT signed out."""

import jwt
from datetime import timedelta
from e2ee_helpers import link_web, register_phone
from test_two_phones import sign_in

from app.config import settings
from app.db import utcnow


def _me(client, h):
    return client.get("/api/me", headers=h).json()["id"]


def _legacy_token(client, h):
    """A device-less token as the server minted it before night 2: no `pv` claim."""
    from app.db import SessionLocal
    from app.models import User

    uid = _me(client, h)

    async def ver():
        async with SessionLocal() as s:
            return (await s.get(User, uid)).token_version

    payload = {"sub": uid, "ver": client.portal.call(ver), "exp": utcnow() + timedelta(days=1)}
    return {"Authorization": "Bearer " + jwt.encode(payload, settings.secret_key, algorithm="HS256")}


def test_a_pre_fix_signin_token_works_only_until_the_account_has_a_phone(client):
    """N2-V2: a token without `pv` is good while the account has no phone yet (an app still in onboarding keeps
    going), and refused from the first registration on."""
    h = sign_in(client, "+919350000001", "Tok Alpha", "tokalpha", register=False)
    legacy = _legacy_token(client, h)
    assert client.get("/api/me", headers=legacy).status_code == 200
    register_phone(client, h)
    assert client.get("/api/me", headers=legacy).status_code == 401


def _drain_until(ws, wanted):
    from starlette.websockets import WebSocketDisconnect

    while True:
        try:
            ev = ws.receive_json()
        except WebSocketDisconnect:
            return None
        if ev.get("type") in wanted:
            return ev


def test_the_registering_phones_own_new_socket_is_not_closed(client):
    """N2-V1 closes sockets opened with an older phone version. The phone that just re-registered opens its socket
    with the token in the answer; that one must keep its events (a 4401 there would sign the app out)."""
    from e2ee_helpers import token_of

    phone = "+919350000003"
    a = sign_in(client, phone, "Tok Gamma", "tokgamma")
    b = sign_in(client, "+919350000004", "Tok Delta", "tokdelta")
    a_id = _me(client, a)
    new, _, keys = register_phone(client, sign_in(client, phone, register=False, verify_all=False))
    with client.websocket_connect(f"/api/ws?token={token_of(new)}") as ws:
        # the app re-registers with its own device token and the same key (e.g. after "not active"): no bump
        me = client.get("/api/me", headers=new).json()["id"]
        r = client.post("/api/keys/device", json={"kind": "phone", "name": "Pixel", **keys.public(), "cert": keys.self_cert(me)},
                        headers=new)
        assert r.status_code == 200, r.text
        client.post("/api/requests", json={"to": a_id}, headers=b)
        assert _drain_until(ws, ("requests_changed",)) is not None
    assert client.get("/api/me", headers=new).status_code == 200


def test_a_linked_browser_survives_a_re_install_and_a_fresh_signin_token_still_works(client):
    a = sign_in(client, "+919350000002", "Tok Beta", "tokbeta", register=False)
    phone, _, keys = register_phone(client, a)
    web, _, _, _ = link_web(client, phone, keys)
    fresh = sign_in(client, "+919350000002", register=False, verify_all=False)
    assert client.get("/api/me", headers=fresh).status_code == 200  # issued after the phone existed: good
    new_phone, _, _ = register_phone(client, fresh)
    assert client.get("/api/me", headers=web).status_code == 200  # waits for "Confirm", not signed out
    assert client.get("/api/me", headers=new_phone).status_code == 200
    assert client.get("/api/me", headers=fresh).status_code == 401  # the sign-in token was swapped for new_phone
