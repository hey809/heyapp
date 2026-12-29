"""Night 5, AL (team A leader): a signed value of one kind is never accepted as another kind.

Not a fix: every case below was refused on a live server tonight. The server signs four different things with SECRET_KEY, or with a key made from it: API tokens (`sub`),
identity-recovery tokens (`typ`), and the operator site's cookies (`k` = pre / session / image, signed with
SECRET_KEY plus the password hash). Nothing in the type system keeps them apart, only the checks these tests pin:
a new kind of signed value added later must not open a door that an older kind already guards.

Numbers +9190500xxxxx and the "N5al" names are used only here."""

import re
from datetime import timedelta

import jwt
import pytest

from app.config import hash_admin_password, settings
from app.db import utcnow
from app.verify import recover
from test_two_phones import sign_in

PASSWORD = "not-a-real-password-just-for-tests"
_n = iter(range(1000))


def _person(client, name: str) -> tuple[dict, str]:
    h = sign_in(client, f"+9190500{next(_n):05d}", f"N5al {name}", f"n5al_{name.lower()}_{next(_n)}")
    return h, client.get("/api/me", headers=h).json()["id"]


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin(client, monkeypatch):
    """The review site switched on with an obviously fake password (the repository is public)."""
    monkeypatch.setattr(settings, "admin_password_hash", hash_admin_password(PASSWORD, settings.secret_key))
    client.cookies.clear()
    yield client
    client.cookies.clear()


def _admin_cookies(client) -> tuple[str, str]:
    """(pre-login cookie, session cookie) of a real sign-in to /admin."""
    page = client.get("/admin/login")
    assert page.status_code == 200, page.text
    pre = client.cookies.get("hey_admin_pre")
    csrf = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    r = client.post("/admin/login", data={"csrf": csrf, "password": PASSWORD}, follow_redirects=False)
    assert r.status_code == 303, r.text
    session = client.cookies.get("hey_admin")
    assert pre and session
    return pre, session


def test_a_recovery_token_is_not_an_api_token(client):
    """A recovery token is signed with SECRET_KEY exactly like an API token, and names two account ids. It must
    not sign anyone in: not the account it verifies, and not the account it would delete."""
    a, a_id = _person(client, "Keeper")
    _, b_id = _person(client, "Old")
    token = recover.mint("j" * 32, a_id, b_id, "0" * 64)
    assert recover.open_token(token) is not None, "the token under test must be a real recovery token"
    r = client.get("/api/me", headers=_bearer(token))
    assert r.status_code == 401, f"a recovery token opened the API: {r.status_code} {r.text}"
    assert client.get("/api/me", headers=a).status_code == 200


def test_a_server_signed_value_without_a_text_sub_is_refused_not_a_500(client):
    """Whatever else gets signed with SECRET_KEY one day: a `sub` that is not a string is "not a sign-in" (401),
    never a database lookup with an object and a 500."""
    exp = utcnow() + timedelta(minutes=5)
    for sub in ({"id": "x"}, ["x"], 7, None, True):
        token = jwt.encode({"sub": sub, "ver": 0, "exp": exp}, settings.secret_key, algorithm="HS256")
        r = client.get("/api/me", headers=_bearer(token))
        assert r.status_code == 401, (sub, r.status_code, r.text)


def test_operator_cookies_are_not_api_tokens(admin):
    pre, session = _admin_cookies(admin)
    for name, value in (("pre-login cookie", pre), ("session cookie", session)):
        r = admin.get("/api/me", headers=_bearer(value))
        assert r.status_code == 401, f"the operator's {name} opened the API: {r.status_code} {r.text}"


def test_an_api_token_or_a_pre_login_cookie_is_not_an_operator_session(admin):
    """Anyone can get a pre-login cookie (GET /admin/login) and any user has an API token. Neither opens /admin."""
    h, a_id = _person(admin, "Visitor")
    pre, _session = _admin_cookies(admin)
    recovery = recover.mint("k" * 32, a_id, a_id, "0" * 64)
    for name, value in (("API token", h["Authorization"].split()[1]), ("pre-login cookie", pre), ("recovery token", recovery)):
        admin.cookies.clear()
        admin.cookies.set("hey_admin", value, path="/admin")
        r = admin.get("/admin/queue", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].endswith("/admin/login"), \
            f"a {name} was accepted as the operator session: {r.status_code}"
        r = admin.get(f"/admin/case/{a_id}", follow_redirects=False)
        assert r.status_code == 303, f"a {name} opened a case page: {r.status_code}"


def test_an_unsigned_token_is_refused(client):
    """`alg: none` with a real account id and the right versions (the classic). PyJWT is pinned to HS256."""
    h, a_id = _person(client, "Unsigned")
    token = jwt.encode({"sub": a_id, "ver": 0, "dev": a_id, "dver": 0, "exp": utcnow() + timedelta(days=1)}, "", algorithm="none")
    assert client.get("/api/me", headers=_bearer(token)).status_code == 401
    assert client.get("/api/me", headers=h).status_code == 200
