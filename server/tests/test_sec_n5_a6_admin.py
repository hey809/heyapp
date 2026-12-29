"""Night 5, A6: the operator review site (/admin) attacked as a browser would meet it.

What is pinned here, each one after it was tried against a private server:

  - N5-A6-2: a form value that is not text (a lone surrogate, smuggled in with `charset=unicode_escape` on a
    multipart form) crashed POST /admin/login with a 500 and a traceback, with no sign-in and, for the CSRF field,
    before the login limiter counted anything;
  - every route under /admin that changes something refuses a request without its CSRF token, and the list of such
    routes is spelled out, so a new action cannot be added without this test being told;
  - nothing a user controls (profile name, @username, the name read off an ID, the engine's reason, the audit
    reason) reaches the operator's browser as markup, on any of the four pages;
  - every /admin page is sent with the headers that keep it out of frames, caches, other windows and other sites;
  - /admin never tells a browser that another site may read it with the operator's cookie;
  - the login limit cannot be stepped around with a new pre-session cookie or another spelling of the address.
"""

import json
import re
from html import escape
from html.parser import HTMLParser

import pytest
from sqlalchemy import select
from test_features_51 import _db
from test_verify_72_admin import (  # noqa: F401  (site and logged_in are fixtures)
    PASSWORD,
    _audit,
    _case,
    _csrf,
    _get,
    _in_review,
    _login,
    _post,
    logged_in,
    site,
)
from test_verify_api import _nobody_else_enrolled, fake  # noqa: F401  (fixtures)

from app.models import AdminAudit, User, VerifyState
from app.routers import admin

# A value that breaks out of text, of a double-quoted attribute and of a single-quoted one, and then tries the three
# usual ways to run a script. It fits the wide columns; NARROW fits the 8-character ones and TINY the 3-character one.
HOSTILE = "\"'><script>alert(1)</script><img src=x onerror=alert(2)>"
NARROW = "<i>\"'&"
TINY = "<i>"


# ---- N5-A6-2: a form value that is not text ------------------------------------------------------------------------

def _multipart(fields: dict[str, bytes], charset: str) -> tuple[bytes, dict]:
    boundary = "XBOUND"
    body = b"".join(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'.encode() + v + b"\r\n"
                    for k, v in fields.items()) + f"--{boundary}--\r\n".encode()
    return body, {"Content-Type": f"multipart/form-data; boundary={boundary}; charset={charset}"}


@pytest.mark.parametrize("charset, raw", [("unicode_escape", rb"\ud800"), ("utf-7", b"+2AA-")])
def test_a_password_that_is_not_text_is_a_wrong_password_not_a_crash(client, site, charset, raw):
    """`charset=unicode_escape` makes the form parser hand over a lone surrogate, which cannot be encoded as UTF-8:
    hashing it raised UnicodeEncodeError (500, and a traceback in the log for every request)."""
    csrf = _csrf(_get(client, "/admin/login").text)
    body, headers = _multipart({"csrf": csrf.encode(), "password": raw}, charset)
    r = client.post("/admin/login", content=body, headers=headers, follow_redirects=False)
    assert r.status_code == 401, r.text[:200]
    assert not client.cookies.get(admin.COOKIE)
    assert [a.action for a in _audit(client)] == ["login_failed"]  # counted and recorded like any wrong password


@pytest.mark.parametrize("charset, raw", [("unicode_escape", rb"\ud800"), ("utf-7", b"+2AA-")])
def test_a_csrf_value_that_is_not_text_is_a_stale_form_not_a_crash(client, site, charset, raw):
    _get(client, "/admin/login")  # the pre-session cookie
    body, headers = _multipart({"csrf": raw, "password": PASSWORD.encode()}, charset)
    r = client.post("/admin/login", content=body, headers=headers, follow_redirects=False)
    assert r.status_code == 403, r.text[:200]
    assert not client.cookies.get(admin.COOKIE) and not _audit(client)


def test_a_decision_form_that_is_not_text_is_refused_cleanly(client, fake, logged_in):
    """The same value in the forms behind the session: the CSRF field, and the reason the person would be shown."""
    _, uid = _in_review(client, fake, "+917210600001")
    good = _csrf(_case(client, uid))
    body, headers = _multipart({"csrf": rb"\ud800"}, "unicode_escape")
    assert client.post(f"/admin/case/{uid}/approve", content=body, headers=headers, follow_redirects=False).status_code == 403
    body, headers = _multipart({"csrf": good.encode(), "reason": rb"bad \ud800 photo"}, "unicode_escape")
    r = client.post(f"/admin/case/{uid}/reject", content=body, headers=headers, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]
    st = _db(client, lambda s: s.get(VerifyState, uid))
    assert st.id_status == "failed" and st.id_reason.startswith("bad ") and st.id_reason.endswith(" photo")
    st.id_reason.encode("utf-8")  # what was stored is text again: the app can be sent it


# ---- CSRF: every route that changes something ----------------------------------------------------------------------

# Every route under /admin that is not a plain GET. A new one fails this test until it is added here, and whoever adds
# it has to say that it checks the token (the loop below then proves it).
STATE_CHANGING = {
    ("POST", "/admin/login"),
    ("POST", "/admin/logout"),
    ("POST", "/admin/case/{user_id}/approve"),
    ("POST", "/admin/case/{user_id}/reject"),
    ("POST", "/admin/case/{user_id}/forget"),
}


def _admin_routes() -> set[tuple[str, str]]:
    return {(m, r.path) for r in admin.router.routes for m in (r.methods or ()) if m not in ("GET", "HEAD", "OPTIONS")}


def test_the_list_of_state_changing_admin_routes_is_complete():
    assert _admin_routes() == STATE_CHANGING, \
        "a route that changes something was added to /admin: add it to STATE_CHANGING and make sure it calls _check_csrf"


def test_every_state_changing_route_refuses_a_missing_or_foreign_csrf_token(client, fake, logged_in):
    _, uid = _in_review(client, fake, "+917210600002")
    good = _csrf(_case(client, uid))
    before = len(_audit(client))
    for method, template in sorted(STATE_CHANGING - {("POST", "/admin/login")}):
        path = template.replace("{user_id}", uid)
        for token in (None, "", "0" * 64, good.upper(), good + "0", good[:-1]):
            r = _post(client, path, {"reason": "x"}, token)
            assert r.status_code == 403, (path, token, r.status_code)
        # the token in the address instead of the form, and as a header: neither is a form field
        assert client.post(f"{path}?csrf={good}", data={}, follow_redirects=False).status_code == 403, path
        assert client.post(path, data={}, headers={"X-CSRF-Token": good}, follow_redirects=False).status_code == 403, path
        # and a JSON body is not a form either
        assert client.post(path, json={"csrf": good}, follow_redirects=False).status_code == 403, path
    st = _db(client, lambda s: s.get(VerifyState, uid))
    assert st.id_status == "review" and st.review_blob, "a refused request changed the case"
    assert len(_audit(client)) == before, "a refused request was written down as a decision"
    assert _get(client, "/admin").status_code == 200, "a refused request ended the session"


def test_a_get_never_changes_anything(client, fake, logged_in):
    """SameSite=Lax sends the session cookie on a top-level GET from another site, so no GET may act."""
    _, uid = _in_review(client, fake, "+917210600003")
    before = len(_audit(client))
    for path in (f"/admin/case/{uid}/approve", f"/admin/case/{uid}/reject", f"/admin/case/{uid}/forget", "/admin/logout"):
        r = _get(client, path)
        assert r.status_code in (404, 405), (path, r.status_code)
    st = _db(client, lambda s: s.get(VerifyState, uid))
    assert st.id_status == "review" and st.review_blob and len(_audit(client)) == before
    assert _get(client, "/admin").status_code == 200  # still signed in


# ---- XSS: what users control, in front of the operator -------------------------------------------------------------

class _Tags(HTMLParser):
    """Every element and attribute on a page, as a browser would build them."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict]] = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


ACTIVE = {"script", "iframe", "object", "embed", "base", "link", "svg", "math", "frame", "frameset", "applet", "audio", "video"}


def _assert_inert(html: str, where: str) -> None:
    parser = _Tags()
    parser.feed(html)
    names = {t for t, _ in parser.tags}
    assert not names & ACTIVE, f"{where}: active elements {sorted(names & ACTIVE)}"
    assert "i" not in names, f"{where}: a hostile <i> was rendered as an element"
    for tag, attrs in parser.tags:
        handlers = [a for a in attrs if a.lower().startswith("on")]
        assert not handlers, f"{where}: <{tag}> carries {handlers}"
        for name in ("href", "src", "action"):
            value = (attrs.get(name) or "").strip().lower()
            assert not value.startswith(("javascript:", "data:", "vbscript:")), f"{where}: <{tag} {name}={value[:40]}>"
            if value:
                assert value.startswith(("/admin", "#")), f"{where}: <{tag} {name}> leaves the review site: {value[:60]}"
        if tag == "img":
            assert (attrs.get("src") or "").startswith("/admin/img/"), f"{where}: an image from {attrs.get('src')!r}"
        if tag == "meta":
            assert "http-equiv" not in attrs, f"{where}: a meta http-equiv"
    assert HOSTILE not in html and NARROW not in html and "<script" not in html.lower(), f"{where}: raw markup"


def _poison(client, uid: str) -> None:
    async def write(s):
        u = await s.get(User, uid)
        st = await s.get(VerifyState, uid)
        u.name, u.username = HOSTILE[:80], "a\"'><i>"
        st.name_on_id, st.id_reason = HOSTILE, HOSTILE
        st.doc_type, st.id_number_masked, st.id_expiry, st.decided_by = NARROW, NARROW, NARROW, NARROW
        st.country, st.consent_version = TINY, NARROW
        st.name_result = st.face_result = st.dob_result = st.id_expiry_state = NARROW
        st.dup_face_of = f"{HOSTILE},{uid[:8]}"
        st.id_why = json.dumps({
            "total": 0.5, "verify_at": 0.7, "review_floor": 0.4, "rule": HOSTILE, "hard_fail": HOSTILE, "scored": False,
            "points": {"name": 0.2, "face": HOSTILE, HOSTILE: 0.1, NARROW: HOSTILE},
            "signals": {"name": HOSTILE, "face_band": NARROW, "face": 0.31, HOSTILE: HOSTILE, NARROW: [HOSTILE]},
        })
        s.add(AdminAudit(actor=HOSTILE[:40], actor_ip=NARROW, action=NARROW, user_id=HOSTILE[:32], reason=HOSTILE))  # each as wide as its column
        s.add(AdminAudit(actor="operator", actor_ip="10.0.0.1", action="reject", user_id=uid, reason=HOSTILE))
        await s.commit()

    _db(client, write)


def test_nothing_a_user_controls_reaches_the_operator_as_markup(client, fake, logged_in):
    """The name on an ID is OCR of a photograph the user took; the profile name and @username are typed by them.
    Written straight into the database here, past every validator, because the page must hold on its own."""
    _, uid = _in_review(client, fake, "+917210600004")
    _poison(client, uid)
    pages = {
        "queue": _get(client, "/admin"),
        "everyone": _get(client, "/admin/queue?all=1"),
        "case": _get(client, f"/admin/case/{uid}"),
        "audit": _get(client, "/admin/audit"),
    }
    for where, r in pages.items():
        assert r.status_code == 200, (where, r.status_code)
        _assert_inert(r.text, where)
    assert escape(HOSTILE) in pages["case"].text and escape(HOSTILE) in pages["queue"].text
    assert escape(HOSTILE) in pages["audit"].text  # the reason column
    # the refusal pages draw the same case again with a banner (409): they must hold too
    _db(client, _no_face(uid))
    r = _post(client, f"/admin/case/{uid}/approve", {}, _csrf(pages["case"].text))
    assert r.status_code == 409
    _assert_inert(r.text, "case, approval refused")


def _no_face(uid: str):
    async def write(s):
        st = await s.get(VerifyState, uid)
        st.face_status = "none"
        await s.commit()

    return write


def test_a_hostile_profile_name_typed_through_the_api_is_inert_too(client, fake, logged_in):
    """The same through the front door: whatever PATCH /api/me lets a name keep is still only text on /admin."""
    h, uid = _in_review(client, fake, "+917210600005")
    r = client.patch("/api/me", json={"name": "Anna <img src=x onerror=alert(1)>"}, headers=h)
    assert r.status_code in (200, 400, 422)
    for path in ("/admin", "/admin/queue?all=1", f"/admin/case/{uid}"):
        _assert_inert(_get(client, path).text, path)


# ---- headers on every answer ---------------------------------------------------------------------------------------

def _assert_admin_headers(r, where: str) -> None:
    h = r.headers
    assert h.get("cache-control") == "no-store", where
    csp = h.get("content-security-policy", "")
    for part in ("default-src 'none'", "frame-ancestors 'none'", "base-uri 'none'", "form-action 'self'"):
        assert part in csp, (where, part)
    assert "script-src" not in csp and "unsafe-eval" not in csp and "*" not in csp, (where, csp)
    assert h.get("x-frame-options") == "DENY" and h.get("x-content-type-options") == "nosniff", where
    assert h.get("referrer-policy") == "no-referrer", where
    assert "noindex" in h.get("x-robots-tag", ""), where
    # Night 5: another site that opens /admin in a new window keeps no handle on it, and nothing on another origin
    # may load an /admin answer (an ID photograph) as its own image or script.
    assert h.get("cross-origin-opener-policy") == "same-origin", where
    assert h.get("cross-origin-resource-policy") == "same-origin", where


def test_every_admin_answer_carries_the_full_set_of_headers(client, fake, logged_in):
    _, uid = _in_review(client, fake, "+917210600006")
    case = _get(client, f"/admin/case/{uid}")
    image = _get(client, re.search(rf"(/admin/img/{uid}/front\?t=[A-Za-z0-9_.\-]+)", case.text).group(1))
    assert image.status_code == 200
    answers = {"queue": _get(client, "/admin"), "everyone": _get(client, "/admin/queue?all=1"), "case": case,
               "audit": _get(client, "/admin/audit"), "image": image, "slash": _get(client, "/admin/")}
    client.cookies.clear()
    answers["login page"] = _get(client, "/admin/login")
    answers["sent to the login"] = _get(client, "/admin/audit")
    for where, r in answers.items():
        _assert_admin_headers(r, where)


# ---- other sites ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("origin", ["https://evil.example", "https://sibling.hey.example", "null"])
def test_admin_never_lets_another_site_read_it_with_the_operators_cookie(client, fake, logged_in, origin):
    """The API answers `Access-Control-Allow-Origin` for every site on purpose (tokens travel in a header, not in a
    cookie). /admin is the one place that signs in with a cookie, so the answer must never ALSO say that credentials
    are allowed: without that line a browser hands a cookie-bearing answer to no other site."""
    for path in ("/admin", "/admin/audit", "/admin/login"):
        r = client.get(path, headers={"Origin": origin}, follow_redirects=False)
        assert "access-control-allow-credentials" not in r.headers, (path, origin)
    pre = client.options("/admin/logout", headers={"Origin": origin, "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-credentials" not in pre.headers


# ---- the login limit -----------------------------------------------------------------------------------------------

def test_the_login_limit_cannot_be_reset_with_a_new_form_or_another_spelling(client, site):
    for _ in range(admin.LOGIN_TRIES):
        client.cookies.clear()  # a new pre-session cookie and a new form for every guess
        assert _login(client, "not-the-password").status_code == 401
    client.cookies.clear()
    assert _login(client, "not-the-password").status_code == 429
    csrf = _csrf(_get(client, "/admin/login").text)
    for path in ("/admin/%6Cogin", "/admin/login?again=1", "/admin/./login"):
        r = client.post(path, data={"password": PASSWORD, "csrf": csrf}, follow_redirects=False)
        assert r.status_code == 429, (path, r.status_code)
    assert not client.cookies.get(admin.COOKIE)
    assert [a.action for a in _audit(client)] == ["login_failed"] * admin.LOGIN_TRIES
    assert not _db(client, _sessions_recorded), "a sign-in got through the limit"


async def _sessions_recorded(s):
    return list((await s.execute(select(AdminAudit).where(AdminAudit.action == "login"))).scalars())
