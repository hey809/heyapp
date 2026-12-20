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


def test_a_pre_fix_signin_token_works_until_the_identity_is_re_registered(client):
    h = sign_in(client, "+919350000001", "Tok Alpha", "tokalpha", register=False)
    legacy = _legacy_token(client, h)
    assert client.get("/api/me", headers=legacy).status_code == 200  # no phone yet: an onboarding app keeps going
    phone, _, _ = register_phone(client, h)
    assert client.get("/api/me", headers=legacy).status_code == 200  # first registration: version 0, still fine
    again = sign_in(client, "+919350000001", register=False, verify_all=False)
    register_phone(client, again)  # re-install: new identity
    assert client.get("/api/me", headers=legacy).status_code == 401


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
