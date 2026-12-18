"""M2 (docs/SECURITY-AUDIT.md): the /admin session cookie.

/admin holds photographs of government ID. Two things were wrong with the session that opens it:

  1. `Secure` was set only when `HEY_ENV == "production"`, and `HEY_ENV` defaults to `development` when unset — so
     a deployed-but-unconfigured server sent the operator's session cookie in clear over plain HTTP.
  2. Logging out only called `delete_cookie`. The signed session stayed valid for its full 8 hours, so an operator
     who signed out of a borrowed or shared machine had not actually ended anything: anyone holding that cookie
     value could keep using it.
"""

import re

import pytest

from app.config import settings, hash_admin_password

PASSWORD = "not-a-real-password-just-for-tests"


@pytest.fixture
def admin(client, monkeypatch):
    """Switch the review site on with an obviously fake password (the repository is public)."""
    monkeypatch.setattr(settings, "admin_password_hash", hash_admin_password(PASSWORD, settings.secret_key))
    client.cookies.clear()
    return client


def _sign_in(client):
    page = client.get("/admin/login")
    assert page.status_code == 200, page.text
    csrf = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    r = client.post("/admin/login", data={"csrf": csrf, "password": PASSWORD}, follow_redirects=False)
    assert r.status_code in (200, 303), r.text
    return r


def _session_cookie_header(response):
    for name, value in response.headers.items():
        if name.lower() == "set-cookie" and value.startswith("hey_admin="):
            return value
    return ""


# ---- 1. Secure by default ----------------------------------------------------------------------------

def test_the_session_cookie_is_secure_by_default(admin, monkeypatch):
    """HEY_ENV unset means `development`, and that must no longer be what decides this."""
    monkeypatch.setattr(settings, "hey_env", "development")
    monkeypatch.setattr(settings, "admin_insecure_cookie", False, raising=False)
    header = _session_cookie_header(_sign_in(admin))
    assert header, "no session cookie was set at all"
    assert "Secure" in header, f"the operator session cookie went out without Secure: {header}"
    assert "HttpOnly" in header and "SameSite=Lax" in header, header


def test_a_loopback_server_still_works_over_plain_http(admin, monkeypatch):
    """The owner runs this from a Windows laptop on http://localhost. Secure there would lock them out of their own
    review site, so a request that arrived over loopback HTTP is exempt — it cannot be read off a network."""
    monkeypatch.setattr(settings, "hey_env", "development")
    monkeypatch.setattr(settings, "admin_insecure_cookie", False, raising=False)  # prove the loopback rule itself
    page = admin.get("http://127.0.0.1/admin/login")
    csrf = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    r = admin.post("http://127.0.0.1/admin/login", data={"csrf": csrf, "password": PASSWORD}, follow_redirects=False)
    header = _session_cookie_header(r)
    assert header, "no session cookie was set at all"
    assert "Secure" not in header, f"a loopback HTTP sign-in cannot set a Secure cookie: {header}"


def test_the_opt_out_is_explicit(admin, monkeypatch):
    """A tunnel or a reverse proxy on plain HTTP needs a way out, but it has to be asked for in so many words."""
    monkeypatch.setattr(settings, "hey_env", "development")
    monkeypatch.setattr(settings, "admin_insecure_cookie", True, raising=False)
    assert "Secure" not in _session_cookie_header(_sign_in(admin))


# ---- 2. logout really ends the session -----------------------------------------------------------------

def test_logging_out_revokes_the_session_server_side(admin):
    """The point of the finding: a cookie the operator has signed out of must stop working even if someone else
    still has its value. Signing out is re-checked by presenting the cookie again by hand."""
    _sign_in(admin)
    token = admin.cookies.get("hey_admin")
    assert token, "no session cookie to test with"

    queue = admin.get("/admin/queue", follow_redirects=False)
    assert queue.status_code == 200, "the session should work before signing out"

    page = admin.get("/admin/queue", follow_redirects=False).text
    csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    out = admin.post("/admin/logout", data={"csrf": csrf}, follow_redirects=False)
    assert out.status_code in (200, 303), out.text

    # The browser dropped the cookie; an attacker holding its value would not have.
    admin.cookies.clear()
    admin.cookies.set("hey_admin", token)
    after = admin.get("/admin/queue", follow_redirects=False)
    assert after.status_code in (303, 307), \
        f"the signed-out session cookie still opens the review site ({after.status_code})"
    assert "/admin/login" in after.headers.get("location", "")


def test_a_session_issued_after_signing_out_still_works(admin):
    """Revocation must not be a one-way switch that locks the operator out of their own site afterwards."""
    _sign_in(admin)
    page = admin.get("/admin/queue", follow_redirects=False).text
    csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    admin.post("/admin/logout", data={"csrf": csrf}, follow_redirects=False)
    admin.cookies.clear()

    _sign_in(admin)
    again = admin.get("/admin/queue", follow_redirects=False)
    assert again.status_code == 200, "signing in again after a sign-out has to work"


def test_revocation_survives_a_restart(admin, client):
    """An in-memory set would forget on restart, and the signed cookie would come back to life for the rest of its
    8 hours. The revocation point is kept in the database, so a new process honours it."""
    from app.db import SessionLocal
    from app.routers.admin import _session_epoch

    _sign_in(admin)
    token = admin.cookies.get("hey_admin")
    page = admin.get("/admin/queue", follow_redirects=False).text
    csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    admin.post("/admin/logout", data={"csrf": csrf}, follow_redirects=False)

    async def read():
        async with SessionLocal() as s:
            return await _session_epoch(s)

    assert client.portal.call(read) is not None, "the revocation point was not written down anywhere durable"
    admin.cookies.clear()
    admin.cookies.set("hey_admin", token)
    assert admin.get("/admin/queue", follow_redirects=False).status_code in (303, 307)
