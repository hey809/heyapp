"""7.2 part B — the operator review site at /admin (VERIFY-CONTRACT.md "7.2", B).

The same data and the same five actions as `python -m app.tools.verify` (list / show / approve / reject / forget), in a
browser the owner can use on a phone. What these tests pin down, in the order the contract asks for it:

  - no ADMIN_PASSWORD in .env -> /admin does not exist (404), even though the web app's catch-all serves everything else;
  - the login: one password, no username, hashed compare, rate-limited, HttpOnly + SameSite=Lax cookie, 8 hours;
  - the queue: the checks waiting for a human, newest first, with the fields the contract lists;
  - the case page: every extracted field next to the profile field, the `why` breakdown (and without one), the images;
  - approve / reject / "delete verification data", each behind a CSRF token and a session, each written to the audit table;
  - the ID photos: only through a short-lived signed URL, never cached, never written to disk.

The model pipeline is the stand-in of test_verify_api.py, so each test says what the models "read".
"""

import json
import re
from html import escape

import pytest
from sqlalchemy import delete, select
from test_features_51 import _db
from test_two_phones import JPG
from test_verify_71_api import _enrolled
from test_verify_api import DOB, _id, _id_result, _nobody_else_enrolled, fake  # noqa: F401  (the two are fixtures)

from app.config import hash_admin_password, settings
from app.models import AdminAudit, User, VerifyState
from app.routers import admin
from app.verify import decide, store

PASSWORD = "operator-test-password"
HASH = hash_admin_password(PASSWORD, settings.secret_key)  # hashing is deliberately slow: do it once for the module
PRESETS = ("Photo too blurry", "Card partly cut off", "Name does not match", "Not a valid ID")


# ---- helpers -------------------------------------------------------------------------------------------------------

async def _clear_audit(s):
    await s.execute(delete(AdminAudit))
    await s.commit()


def _audit(client) -> list[AdminAudit]:
    async def rows(s):
        return list((await s.execute(select(AdminAudit).order_by(AdminAudit.id))).scalars())

    return _db(client, rows)


@pytest.fixture
def off(client):
    """No ADMIN_PASSWORD: the review site is switched off."""
    old, settings.admin_password_hash = settings.admin_password_hash, ""
    client.cookies.clear()
    yield
    settings.admin_password_hash = old


@pytest.fixture
def site(client):
    """ADMIN_PASSWORD set, an empty audit table, no login attempts counted yet."""
    old, settings.admin_password_hash = settings.admin_password_hash, HASH
    admin.login_limit.hits.clear()
    client.cookies.clear()
    _db(client, _clear_audit)
    yield
    settings.admin_password_hash = old
    client.cookies.clear()


def _get(client, path: str):
    return client.get(path, follow_redirects=False)


def _csrf(html: str) -> str:
    m = re.search(r'name="csrf" value="([0-9a-f]{16,})"', html)
    assert m, "no CSRF token on the page"
    return m.group(1)


def _login(client, password: str = PASSWORD):
    """The real flow: open the login page (it hands out the pre-session cookie), then post the form."""
    page = _get(client, "/admin/login")
    csrf = _csrf(page.text) if page.status_code == 200 else "no-page"
    return client.post("/admin/login", data={"password": password, "csrf": csrf}, follow_redirects=False)


@pytest.fixture
def logged_in(client, site):
    r = _login(client)
    assert r.status_code == 303, r.text
    return r


def _case(client, uid: str) -> str:
    r = _get(client, f"/admin/case/{uid}")
    assert r.status_code == 200, r.text
    return r.text


def _post(client, path: str, data: dict, csrf: str | None = None):
    body = dict(data)
    if csrf is not None:
        body["csrf"] = csrf
    return client.post(path, data=body, follow_redirects=False)


def _uid(client, h) -> str:
    return client.get("/api/me", headers=h).json()["id"]


def _in_review(client, fake_, phone: str, name: str = "Anna Eriksson", **id_kw):
    """Somebody whose ID check ended in "review" — through the API, so the photos are stored sealed, as in production.
    Each one gets a document fingerprint of its own (digits are hex too), or the second person's card would count as
    the first person's ID and fail instead (7.1: one ID = one account)."""
    h = _enrolled(client, fake_, phone, name)
    id_kw.setdefault("doc_fingerprint", (phone[-8:] * 8)[:64])
    fake_.id = _id_result("review", None, name=id_kw.pop("name_on_id", "Anna Maria Eriksson"), match="partial", **id_kw)
    assert _id(client, h).json()["status"] == "review"
    return h, _uid(client, h)


def _set_why(client, uid: str, why) -> None:
    async def write(s):
        st = await s.get(VerifyState, uid)
        st.id_why = None if why is None else json.dumps(why)
        await s.commit()

    _db(client, write)


# ---- the feature switch --------------------------------------------------------------------------------------------

def test_admin_is_404_when_no_admin_password_is_set(client, off):
    """The site has to answer the 404 itself: without a route of its own, the web app's catch-all in app/main.py would
    serve the single-page app at /admin and the operator would get a blank Hey screen instead of "not found"."""
    for path in ("/admin", "/admin/login", "/admin/queue", "/admin/audit", "/admin/case/abc", "/admin/img/abc/front"):
        r = _get(client, path)
        assert r.status_code == 404, (path, r.status_code)
        assert r.json()["detail"] == "Not found.", path
    assert _login(client).status_code == 404
    assert _post(client, "/admin/case/abc/approve", {}, "x").status_code == 404


# ---- the login -----------------------------------------------------------------------------------------------------

def test_the_login_page_asks_for_a_password_only_in_heys_look_with_no_external_assets(client, site):
    r = _get(client, "/admin/login")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    html = r.text
    assert 'name="password"' in html and 'type="password"' in html
    assert "username" not in html.lower()  # one password, no username (the contract)
    assert '<form method="post"' in html and _csrf(html)
    # Hey's look, served by this server alone: the Ink header, the fonts from /fonts/, nothing from a CDN, no JavaScript
    assert "#111A2E" in html and "/fonts/figtree_regular.ttf" in html and "/fonts/bricolage_bold.ttf" in html
    assert "http://" not in html and "https://" not in html and "<script" not in html.lower()
    assert '<meta name="viewport"' in html  # usable on a phone
    assert r.headers["cache-control"] == "no-store"
    csp = r.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "img-src 'self'" in csp and "script-src" not in csp
    assert r.headers["x-frame-options"] == "DENY" and r.headers["referrer-policy"] == "no-referrer"


def test_the_login_form_carries_a_csrf_token_too(client, site):
    assert client.post("/admin/login", data={"password": PASSWORD}, follow_redirects=False).status_code == 403
    assert client.post("/admin/login", data={"password": PASSWORD, "csrf": "0" * 64}, follow_redirects=False).status_code == 403
    assert not client.cookies.get(admin.COOKIE)
    assert _login(client).status_code == 303


def test_a_wrong_password_is_rejected_and_then_rate_limited(client, site):
    r = _login(client, "not-the-password")
    assert r.status_code == 401 and "wrong" in r.text.lower()
    assert not client.cookies.get(admin.COOKIE)
    assert _get(client, "/admin").headers["location"] == "/admin/login"  # still not in
    for _ in range(admin.LOGIN_TRIES):
        r = _login(client, "not-the-password")
    assert r.status_code == 429 and "wait" in r.text.lower() and r.headers["content-type"].startswith("text/html")
    assert _login(client).status_code == 429  # even the right password waits: attempts are counted per address
    # every attempt that reached the password is in the audit trail, so a guessing run is visible afterwards
    actions = [a.action for a in _audit(client)]
    assert set(actions) == {"login_failed"} and len(actions) == admin.LOGIN_TRIES
    admin.login_limit.hits.clear()
    assert _login(client).status_code == 303


def test_the_right_password_sets_an_http_only_same_site_cookie_for_eight_hours(client, site):
    r = _login(client)
    assert r.status_code == 303 and r.headers["location"] == "/admin"
    cookie = r.headers["set-cookie"]
    assert f"{admin.COOKIE}=" in cookie and "HttpOnly" in cookie and "SameSite=Lax" in cookie
    assert "Max-Age=28800" in cookie and "Path=/admin" in cookie  # 8 hours, and never sent to the rest of the site
    assert PASSWORD not in cookie and HASH not in cookie
    assert _get(client, "/admin").status_code == 200
    assert [(a.action, a.user_id) for a in _audit(client)] == [("login", None)]
    # changing ADMIN_PASSWORD ends every session that was open
    settings.admin_password_hash = hash_admin_password("a-different-password", settings.secret_key)
    assert _get(client, "/admin").headers["location"] == "/admin/login"


def test_the_cookie_is_marked_secure_on_a_production_server(client, site, monkeypatch):
    # v8.0 (SECURITY-AUDIT.md M2): `Secure` no longer depends on HEY_ENV — it is the default, and the suite turns
    # it off in conftest because TestClient speaks plain HTTP. Turned back on here so this still tests the cookie
    # and not the opt-out. tests/test_admin_session_80.py covers the default and the loopback exemption.
    monkeypatch.setattr(settings, "admin_insecure_cookie", False, raising=False)
    monkeypatch.setattr(settings, "hey_env", "production")
    assert "Secure" in _login(client).headers["set-cookie"]


def test_logging_out_clears_the_session(client, logged_in):
    assert _post(client, "/admin/logout", {}, _csrf(_get(client, "/admin").text)).status_code == 303
    assert _get(client, "/admin").headers["location"] == "/admin/login"
    assert [a.action for a in _audit(client)] == ["login", "logout"]


def test_every_admin_page_sends_a_logged_out_visitor_to_the_login(client, fake, site):
    _, uid = _in_review(client, fake, "+917210000001")
    client.cookies.clear()
    for path in ("/admin", "/admin/queue", "/admin/audit", f"/admin/case/{uid}"):
        r = _get(client, path)
        assert r.status_code == 303 and r.headers["location"] == "/admin/login", path
    for path in (f"/admin/case/{uid}/approve", f"/admin/case/{uid}/reject", f"/admin/case/{uid}/forget"):
        r = _post(client, path, {"reason": "x"}, "anything")
        assert r.status_code == 303 and r.headers["location"] == "/admin/login", path
    st = _db(client, lambda s: s.get(VerifyState, uid))
    assert st.id_status == "review" and st.review_blob and not _audit(client)


# ---- the queue -----------------------------------------------------------------------------------------------------

def test_the_queue_lists_the_checks_waiting_for_a_human_newest_first(client, fake, logged_in):
    h_ok = _enrolled(client, fake, "+917210000010", "Verified Val")
    fake.id = _id_result(name="Verified Val")
    assert _id(client, h_ok).json()["status"] == "verified"
    h_no = _enrolled(client, fake, "+917210000011", "Failed Fred")
    fake.id = _id_result("failed", "Face doesn't match your ID", name="Failed Fred", face="mismatch", score=0.1)
    assert _id(client, h_no).json()["status"] == "failed"
    _, first = _in_review(client, fake, "+917210000012", "Olga Early", name_on_id="Olga Earlie")
    _, second = _in_review(client, fake, "+917210000013", "Nina Newest", name_on_id="Nina Newst")
    html = _get(client, "/admin").text
    assert "Nina Newest" in html and "Olga Early" in html
    assert "Verified Val" not in html and "Failed Fred" not in html  # only what is waiting
    assert html.index("Nina Newest") < html.index("Olga Early")  # newest first
    row = html[html.index("Nina Newest"):html.index("Olga Early")]
    assert "Nina Newst" in row  # the name read off the ID, beside the profile name
    assert "0.61" in row and "match" in row  # the face score and the birth-date comparison
    assert "6 days" in row and "left" in row  # what is left of the 7 days before the automatic deletion
    assert f"/admin/img/{second}/front?t=" in row  # a thumbnail, through a signed URL
    assert f"/admin/case/{second}" in row
    assert "2 waiting" in html
    assert first in html and f"/admin/case/{first}" in html


def test_the_queue_can_also_show_everyone_who_started_verification(client, fake, logged_in):
    h = _enrolled(client, fake, "+917210000020", "Verified Val")
    fake.id = _id_result(name="Verified Val")
    _id(client, h)
    _in_review(client, fake, "+917210000021", "Nina Newest", name_on_id="Nina Newst")
    html = _get(client, "/admin/queue?all=1").text
    assert "Verified Val" in html and "Nina Newest" in html and "verified" in html
    assert "Nothing is waiting" not in html


def test_an_empty_queue_says_so(client, logged_in):
    html = _get(client, "/admin").text
    assert "Nothing is waiting for you" in html
    assert "python -m app.tools.verify" not in html  # the website is the tool now


# ---- the case page -------------------------------------------------------------------------------------------------

def test_the_case_page_shows_every_extracted_field_next_to_the_profile_field(client, fake, logged_in):
    h, uid = _in_review(client, fake, "+917210000030", "Anna Eriksson", name_on_id="Anna Maria Eriksson")
    html = _case(client, uid)
    assert "Anna Eriksson" in html and "Anna Maria Eriksson" in html and "partial" in html
    assert "passport" in html and "UTO" in html and "…02C3" in html and "valid" in html
    assert "0.61" in html  # the face score
    assert ">match<" in html  # the birth date agreed with the profile
    assert "present" in html  # a keyed fingerprint of the document number is held
    assert uid[:8] in html and "@u" in html  # who this is
    # what must never be on the page: the stored fingerprint, a document number, a date of birth
    st = _db(client, lambda s: s.get(VerifyState, uid))
    assert st.doc_fingerprint is None or st.doc_fingerprint not in html
    assert DOB not in html and "L898902C3" not in html
    # the three actions, as plain forms, and the way out of the free-text reason
    assert html.count('<form method="post"') >= 3
    assert f"/admin/case/{uid}/approve" in html and f"/admin/case/{uid}/reject" in html and f"/admin/case/{uid}/forget" in html
    assert "Approve" in html and "Reject" in html and "Delete this person's verification data" in html
    for preset in PRESETS:
        assert preset in html
    assert 'name="reason"' in html and 'name="preset"' in html
    assert "<script" not in html.lower() and "https://" not in html
    # the ID photo, behind a signed URL, and the deletion clock
    assert f"/admin/img/{uid}/front?t=" in html
    assert "7 days" in html and "6 days" in html


def test_the_case_page_explains_why_the_check_is_in_review(client, fake, logged_in):
    _, uid = _in_review(client, fake, "+917210000031")
    why = decide.decide(decide.signals(name="partial", face=0.44, face_found=True, integrity="labelled", expiry="valid",
                                       dob="match", number=True, sharpness=120.0)).why
    _set_why(client, uid, why)
    html = _case(client, uid)
    assert "Why this is in review" in html
    assert escape(why["rule"]) in html  # the deciding rule, verbatim (escaped: it carries ">=")
    assert f"{why['total']:.2f}" in html and str(decide.VERIFY_AT) in html and str(decide.REVIEW_FLOOR) in html
    for signal in ("name", "face", "integrity", "dates", "dob", "number", "sharpness"):
        assert signal in html.lower(), signal
    assert "0.22" in html  # what a partial name contributed


def test_the_case_page_works_when_no_breakdown_was_recorded(client, fake, logged_in):
    """The decision engine is another engineer's work in this release: a row written before it, or by a path that
    records nothing, must still be reviewable."""
    _, uid = _in_review(client, fake, "+917210000032")
    _set_why(client, uid, None)
    html = _case(client, uid)
    assert "No breakdown was recorded" in html and "Approve" in html
    _set_why(client, uid, {"total": 0.5})  # half a breakdown, from some other version
    assert "0.5" in _case(client, uid)
    _set_why(client, uid, "not even a dictionary")
    assert "Approve" in _case(client, uid)


def test_a_case_that_is_not_waiting_or_does_not_exist_says_so(client, fake, logged_in):
    h = _enrolled(client, fake, "+917210000033", "Verified Val")
    fake.id = _id_result(name="Verified Val")
    _id(client, h)
    html = _case(client, _uid(client, h))  # already decided: readable, with nothing to approve
    assert "verified" in html and "This check isn't waiting for you" in html
    assert _get(client, "/admin/case/" + "0" * 32).status_code == 404


# ---- the two decisions ---------------------------------------------------------------------------------------------

def test_approve_sets_the_badge_deletes_the_photos_and_writes_an_audit_row(client, fake, logged_in):
    h, uid = _in_review(client, fake, "+917210000040")
    blob = _db(client, lambda s: s.get(VerifyState, uid)).review_blob
    assert store._review_path(blob).exists()
    r = _post(client, f"/admin/case/{uid}/approve", {}, _csrf(_case(client, uid)))
    assert r.status_code == 303 and r.headers["location"] == "/admin"
    st = _db(client, lambda s: s.get(VerifyState, uid))
    assert (st.id_status, st.id_reason, st.decided_by) == ("verified", None, "operator")
    assert st.review_blob is None and st.review_until is None and not store._review_path(blob).exists()
    assert _db(client, lambda s: s.get(User, uid)).id_verified is True
    assert client.get("/api/verify/status", headers=h).json()["id"] == "verified"
    rows = _audit(client)
    assert [(a.action, a.user_id, a.reason) for a in rows] == [("login", None, None), ("approve", uid, None)]
    assert rows[-1].actor == "operator" and rows[-1].actor_ip and rows[-1].at is not None
    assert "Nothing is waiting for you" in _get(client, "/admin").text


def test_approve_is_refused_when_there_is_no_face_to_tie_the_id_to(client, fake, logged_in):
    """The rule of the command-line tool: without a passed face check, approving would hand out a badge for a face
    nobody ever checked."""
    _, uid = _in_review(client, fake, "+917210000041")

    async def drop_face(s):
        st = await s.get(VerifyState, uid)
        st.face_status, st.face_template = "failed", None
        await s.commit()

    _db(client, drop_face)
    r = _post(client, f"/admin/case/{uid}/approve", {}, _csrf(_case(client, uid)))
    assert r.status_code == 409 and "hasn't passed the face check" in r.text
    assert _db(client, lambda s: s.get(VerifyState, uid)).id_status == "review"
    assert _db(client, lambda s: s.get(User, uid)).id_verified is False
    assert [a.action for a in _audit(client)] == ["login"]  # nothing was decided, so nothing is recorded


def test_reject_stores_the_reason_and_the_person_is_told_the_check_failed(client, fake, logged_in):
    h, uid = _in_review(client, fake, "+917210000042")
    r = _post(client, f"/admin/case/{uid}/reject", {"reason": "The card is cut off at the top"}, _csrf(_case(client, uid)))
    assert r.status_code == 303
    st = _db(client, lambda s: s.get(VerifyState, uid))
    assert (st.id_status, st.id_reason, st.decided_by) == ("failed", "The card is cut off at the top", "operator")
    assert st.review_blob is None
    assert _db(client, lambda s: s.get(User, uid)).id_verified is False
    assert client.get("/api/verify/status", headers=h).json()["id"] == "failed"
    assert [(a.action, a.reason) for a in _audit(client)][-1] == ("reject", "The card is cut off at the top")


def test_reject_takes_a_preset_reason_and_falls_back_to_a_plain_one(client, fake, logged_in):
    _, uid = _in_review(client, fake, "+917210000043")
    assert _post(client, f"/admin/case/{uid}/reject", {"preset": PRESETS[0]}, _csrf(_case(client, uid))).status_code == 303
    assert _db(client, lambda s: s.get(VerifyState, uid)).id_reason == PRESETS[0]
    _, uid2 = _in_review(client, fake, "+917210000044")
    assert _post(client, f"/admin/case/{uid2}/reject", {}, _csrf(_case(client, uid2))).status_code == 303
    assert _db(client, lambda s: s.get(VerifyState, uid2)).id_reason == "Your ID could not be verified"
    _, uid3 = _in_review(client, fake, "+917210000045")
    assert _post(client, f"/admin/case/{uid3}/reject", {"reason": "x" * 200}, _csrf(_case(client, uid3))).status_code == 303
    assert _db(client, lambda s: s.get(VerifyState, uid3)).id_reason == "x" * 80  # the column holds 80


def test_delete_verification_data_removes_everything_and_leaves_the_account(client, fake, logged_in):
    h, uid = _in_review(client, fake, "+917210000046")
    blob = _db(client, lambda s: s.get(VerifyState, uid)).review_blob
    assert _post(client, f"/admin/case/{uid}/forget", {}, _csrf(_case(client, uid))).status_code == 303
    assert _db(client, lambda s: s.get(VerifyState, uid)) is None
    assert not store._review_path(blob).exists()
    u = _db(client, lambda s: s.get(User, uid))
    assert u is not None and u.id_verified is False and u.face_verified is False
    status = client.get("/api/verify/status", headers=h).json()
    assert status["face"] == "none" and status["id"] == "none" and status["consented"] is False
    assert [(a.action, a.user_id) for a in _audit(client)][-1] == ("forget", uid)  # the record of the deletion stays


def test_both_decisions_need_a_csrf_token(client, fake, logged_in):
    _, uid = _in_review(client, fake, "+917210000047")
    good = _csrf(_case(client, uid))
    other = good[:-1] + ("0" if good[-1] != "0" else "1")
    for path, data in ((f"/admin/case/{uid}/approve", {}), (f"/admin/case/{uid}/reject", {"reason": "no"}),
                       (f"/admin/case/{uid}/forget", {}), ("/admin/logout", {})):
        assert _post(client, path, data).status_code == 403, path  # no token at all
        assert _post(client, path, data, "0" * 64).status_code == 403, path  # a token that was never ours
        assert _post(client, path, data, other).status_code == 403, path  # one character off
    st = _db(client, lambda s: s.get(VerifyState, uid))
    assert st.id_status == "review" and st.review_blob
    assert [a.action for a in _audit(client)] == ["login"]
    assert _post(client, f"/admin/case/{uid}/approve", {}, good).status_code == 303


def test_a_csrf_token_from_another_session_is_refused(client, fake, logged_in):
    _, uid = _in_review(client, fake, "+917210000048")
    stolen = _csrf(_case(client, uid))
    client.cookies.clear()
    admin.login_limit.hits.clear()
    assert _login(client).status_code == 303  # a new session: the old page's token must not work in it
    assert _post(client, f"/admin/case/{uid}/approve", {}, stolen).status_code == 403
    assert _db(client, lambda s: s.get(VerifyState, uid)).id_status == "review"


# ---- the images ----------------------------------------------------------------------------------------------------

def _img_url(html: str, uid: str, which: str = "front") -> str:
    m = re.search(rf"(/admin/img/{uid}/{which}\?t=[A-Za-z0-9_.\-]+)", html)
    assert m, f"no signed {which} image URL on the page"
    return m.group(1)


def test_the_id_photo_is_decrypted_per_request_and_never_cached_or_written_to_disk(client, fake, logged_in):
    _, uid = _in_review(client, fake, "+917210000050")
    r = _get(client, _img_url(_case(client, uid), uid))
    assert r.status_code == 200 and r.content == JPG  # exactly the bytes the phone uploaded, straight from memory
    assert r.headers["content-type"] == "image/jpeg"
    assert r.headers["cache-control"] == "no-store" and "etag" not in r.headers
    assert r.headers["x-content-type-options"] == "nosniff"
    # nothing of it reaches the disk: the sealed blob the API wrote is all there is
    assert not list(settings.data_dir.rglob("*.jpg")) and not list(settings.data_dir.rglob("*.jpeg"))
    assert {p.suffix for p in settings.verify_dir.iterdir()} <= {".bin"}


def test_an_image_needs_a_valid_short_lived_signed_token(client, fake, logged_in):
    _, uid = _in_review(client, fake, "+917210000051")
    token = _img_url(_case(client, uid), uid).split("t=")[1]
    assert _get(client, f"/admin/img/{uid}/front").status_code == 403  # no token
    assert _get(client, f"/admin/img/{uid}/front?t={token[:-2]}xx").status_code == 403  # tampered
    assert _get(client, f"/admin/img/{uid}/back?t={token}").status_code == 403  # signed for the other image
    _, other = _in_review(client, fake, "+917210000052", "Other Person")
    assert _get(client, f"/admin/img/{other}/front?t={token}").status_code == 403  # signed for another person
    assert _get(client, f"/admin/img/{uid}/front?t={admin._image_token(uid, 'front', seconds=-10)}").status_code == 403
    assert admin.IMAGE_SECONDS <= 900  # "short-lived"
    client.cookies.clear()
    r = _get(client, f"/admin/img/{uid}/front?t={token}")  # a signed URL on its own is not a way in
    assert r.status_code == 303 and r.headers["location"] == "/admin/login"


def test_a_case_with_no_stored_photos_still_opens(client, fake, logged_in):
    """A name change sends a verified person back to review without any images (app/routers/verify.py, recheck_name)."""
    _, uid = _in_review(client, fake, "+917210000053")

    async def drop_images(s):
        st = await s.get(VerifyState, uid)
        store.delete_review(st.review_blob)
        st.review_blob, st.review_until = None, None
        await s.commit()

    _db(client, drop_images)
    html = _case(client, uid)
    assert "No ID photos are stored" in html and "/admin/img/" not in html and "Approve" in html
    assert _get(client, f"/admin/img/{uid}/front?t={admin._image_token(uid, 'front')}").status_code == 404


# ---- the audit table -----------------------------------------------------------------------------------------------

def test_the_audit_table_records_who_when_what_and_the_reason(client, fake, logged_in):
    _, a = _in_review(client, fake, "+917210000060", "Appr Oved")
    _, b = _in_review(client, fake, "+917210000061", "Rej Ected")
    _, c = _in_review(client, fake, "+917210000062", "For Gotten")
    assert _post(client, f"/admin/case/{a}/approve", {}, _csrf(_case(client, a))).status_code == 303
    assert _post(client, f"/admin/case/{b}/reject", {"preset": PRESETS[3]}, _csrf(_case(client, b))).status_code == 303
    assert _post(client, f"/admin/case/{c}/forget", {}, _csrf(_case(client, c))).status_code == 303
    rows = _audit(client)
    assert [(r.action, r.user_id, r.reason) for r in rows] == [
        ("login", None, None), ("approve", a, None), ("reject", b, PRESETS[3]), ("forget", c, None)]
    assert all(r.actor == "operator" and r.actor_ip for r in rows)
    assert all(r.at is not None for r in rows) and rows[0].at <= rows[-1].at
    html = _get(client, "/admin/audit").text  # and the owner can read it in the browser
    for needle in ("approve", "reject", "forget", PRESETS[3], a[:8], b[:8], c[:8], "operator"):
        assert needle in html, needle


def test_version_is_7_2_0(client):
    assert client.get("/api/health").json()["version"] == "8.0.0"
