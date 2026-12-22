"""8.0 store readiness (VERIFY-CONTRACT.md "## 8.0 — store readiness"), the server half.

A. Explicit consent: `POST /api/auth/verify` records `terms_version`, the pages declare a version string,
   `GET /api/legal/version` serves it, and `GET /api/me` says whether what the person accepted is still current.
B. Legal pages that match the built product, plus the WEB page Google Play requires for account deletion
   (`/legal/delete-account`), reachable without signing in.

The test that matters most here is `test_a_legal_page_cannot_change_without_a_new_version`: it pins the wording of
each versioned page to the version it declares, so a page body can never drift away from the version the apps
record. Read the comment on PUBLISHED before changing a page.
"""

from datetime import date, datetime, timedelta, timezone

import pytest
from test_features_51 import _db

from app.config import settings
from app.models import User
from app.routers import legal

# ---------------------------------------------------------------------------------------------------------------
# The wording of every version of a versioned page that has ever been served.
#
# `legal.page_digest(page)` hashes the page body as it is written today, with the operator's own details
# (LEGAL_COMPANY, LEGAL_ADDRESS, CONTACT_EMAIL, LEGAL_JURISDICTION, BACKUP_DAYS) left unfilled, so that filling
# them in .env does not change the digest but editing a sentence does. The declared version string is part of the
# body (the page prints it), so bumping the version changes the digest too.
#
# CHANGING A PAGE: give it a NEW dated version in app/routers/legal.py and ADD a line here. Never re-point a
# version that is already out in the world — an app that recorded "2026-12-16" recorded the wording below.
PUBLISHED: dict[str, dict[str, str]] = {
    "privacy": {
        "2026-12-16": "67dfa5c2471a1c02",  # 8.0
        # 8.0 legal review: the wording now matches the code it describes, and three claims that were absolute
        # became honest (a face template can yield a rough likeness; the document fingerprint is only as one-way as
        # the key; a call's encryption cannot be checked by comparing safety numbers). Added: profile photos are not
        # end-to-end encrypted, the limits of forward secrecy, a linked browser's weaker key storage, Twilio by
        # name, what a call notification really carries, and how to withdraw biometric consent without losing the
        # account. See docs/legal/REVIEW-NOTES.md.
        # Plus the three the security audit (docs/SECURITY-AUDIT.md) asked for: view-once is not a lock (B1), what
        # a deletion does about a file it cannot remove at that moment (H2), and the photo-visibility setting the
        # image endpoint now really enforces (H1). Plus the trust review: place locks use location on the phone
        # only, Notification previews, Android push not yet through Google, what Cloudflare sees, message length,
        # and honest server-log retention.
        # This digest was re-pointed several times on 18 Dec 2026 while the version was being written, BEFORE any
        # server served it. Once a server has served 2026-12-18, it is frozen like 2026-12-16 above.
        "2026-12-18": "b71c408008b35da4",
        # Night 2 claims audit (docs/trust/CLAIMS-CHECK.md, docs/store/CONFLICTS.md #9, #16): Android notifications go
        # through Google's Firebase Cloud Messaging where the operator has set it up (the FCM client shipped), and
        # "safety numbers" became the pair alias the apps actually show; and the honest limit that a group's member
        # list is not signed (security audit, Night 2). Not yet served by any server when this digest was set.
        "2026-12-20": "0f2e5f0f1b8ab87e",
        # Day 4: the owner asked for every em dash to be removed from what the apps show. Punctuation only, the
        # meaning of every sentence is unchanged (commas, colons, full stops and parentheses instead).
        "2026-12-22": "dabe19c10740d458",
    },
    "terms": {
        "2026-12-16": "249a7b762f7adc4d",  # 8.0
        # 8.0 legal review: withdrawing biometric consent, the age constant, Notification previews.
        "2026-12-18": "e68b38a7111cbda6",
        # Night 2 (CONFLICTS.md #14): a suspended account is told that it is suspended, not why — the server stores
        # no reason; write to the operator to ask.
        "2026-12-20": "f8fbac49f7f785ca",
        # Day 4: em dashes removed (punctuation only, same meaning).
        "2026-12-22": "67340af2e633c622",
    },
}


# ---- helpers -----------------------------------------------------------------------------------------------

def _sign_in(client, phone, terms_version=None):
    """/auth/start + /auth/verify, optionally ticking the 8.0 consent checkbox. Returns (headers, user id)."""
    start = client.post("/api/auth/start", json={"phone": phone}).json()
    body = {"phone": phone, "code": start["demo_code"]}
    if terms_version is not None:
        body["terms_version"] = terms_version
    r = client.post("/api/auth/verify", json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    return {"Authorization": f"Bearer {out['token']}"}, out["user"]["id"]


def _user(client, user_id):
    return _db(client, lambda s: s.get(User, user_id))


# ---- A. consent recording -------------------------------------------------------------------------------------

def test_auth_verify_records_the_accepted_terms_version(client):
    """The checkbox the apps now show is only worth something if the acceptance is written down."""
    before = datetime.now(timezone.utc)
    _, uid = _sign_in(client, "+918000000001", terms_version="2026-12-16")
    u = _user(client, uid)
    assert u.terms_accepted_version == "2026-12-16"
    assert u.terms_accepted_at is not None
    at = u.terms_accepted_at if u.terms_accepted_at.tzinfo else u.terms_accepted_at.replace(tzinfo=timezone.utc)
    assert before - timedelta(seconds=5) <= at <= datetime.now(timezone.utc) + timedelta(seconds=5)


def test_an_app_that_sends_no_terms_version_is_still_signed_in_and_records_nothing(client):
    """7.x apps are still installed; they must keep working, and must not be recorded as having accepted."""
    h, uid = _sign_in(client, "+918000000002")
    u = _user(client, uid)
    assert u.terms_accepted_version is None and u.terms_accepted_at is None
    assert client.get("/api/me", headers=h).status_code == 200


def test_re_accepting_the_same_version_keeps_the_first_acceptance_time(client):
    """`terms_accepted_at` is when THAT version was accepted, so signing in again every month must not move it."""
    _, uid = _sign_in(client, "+918000000003", terms_version="2026-12-16")
    first = _user(client, uid).terms_accepted_at
    _sign_in(client, "+918000000003", terms_version="2026-12-16")
    assert _user(client, uid).terms_accepted_at == first
    # a different version is a new acceptance
    _sign_in(client, "+918000000003", terms_version="2027-06-01")
    u = _user(client, uid)
    assert u.terms_accepted_version == "2027-06-01" and u.terms_accepted_at != first


def test_a_blank_or_oversized_terms_version_is_refused(client):
    """It is stored as given, so it is length-capped at the edge and never written empty."""
    start = client.post("/api/auth/start", json={"phone": "+918000000004"}).json()
    r = client.post("/api/auth/verify", json={"phone": "+918000000004", "code": start["demo_code"], "terms_version": "x" * 33})
    assert r.status_code == 422, r.text
    start = client.post("/api/auth/start", json={"phone": "+918000000004"}).json()
    r = client.post("/api/auth/verify", json={"phone": "+918000000004", "code": start["demo_code"], "terms_version": "   "})
    assert r.status_code == 422, r.text


def test_the_legal_version_endpoint_is_public_and_serves_both_pages(client):
    """The sign-in screen needs it before there is any token."""
    r = client.get("/api/legal/version")
    assert r.status_code == 200, r.text
    assert r.json() == {"terms": legal.LEGAL_VERSIONS["terms"], "privacy": legal.LEGAL_VERSIONS["privacy"]}
    assert set(r.json()) == {"terms", "privacy"}


def test_me_says_whether_the_accepted_terms_are_current(client):
    """The three cases the re-consent screen turns on (VERIFY-CONTRACT.md §8.0 A)."""
    current = legal.LEGAL_VERSIONS["terms"]
    # 1. never accepted
    h, uid = _sign_in(client, "+918000000005")
    assert client.get("/api/me", headers=h).json()["terms_current"] is False
    # 2. accepted an old version
    async def accept_an_old_one(session):
        u = await session.get(User, uid)
        u.terms_accepted_version, u.terms_accepted_at = "2026-01-01", datetime.now(timezone.utc)
        await session.commit()

    _db(client, accept_an_old_one)
    assert client.get("/api/me", headers=h).json()["terms_current"] is False
    # 3. accepted the current one
    h2, _ = _sign_in(client, "+918000000006", terms_version=current)
    assert client.get("/api/me", headers=h2).json()["terms_current"] is True


def test_auth_verify_already_reports_terms_current_in_its_own_answer(client):
    """The app signs in and gets MeOut back inside AuthOut; it must not need a second call to know."""
    start = client.post("/api/auth/start", json={"phone": "+918000000007"}).json()
    r = client.post("/api/auth/verify", json={"phone": "+918000000007", "code": start["demo_code"],
                                              "terms_version": legal.LEGAL_VERSIONS["terms"]})
    assert r.json()["user"]["terms_current"] is True
    start = client.post("/api/auth/start", json={"phone": "+918000000008"}).json()
    r = client.post("/api/auth/verify", json={"phone": "+918000000008", "code": start["demo_code"]})
    assert r.json()["user"]["terms_current"] is False


# ---- re-consent while already signed in --------------------------------------------------------------------
# /auth/verify only runs at sign-in, so an app that is ALREADY signed in when a new version is published has
# nowhere to record the tick: it would show "We've updated our Terms" on every launch for ever. POST
# /api/legal/accept is that write path. Additive: an app that only uses /auth/verify is unaffected.

def test_a_signed_in_app_can_accept_a_new_version_without_signing_out(client):
    current = legal.LEGAL_VERSIONS["terms"]
    h, uid = _sign_in(client, "+918000000009", terms_version="2026-01-01")
    assert client.get("/api/me", headers=h).json()["terms_current"] is False
    r = client.post("/api/legal/accept", json={"terms_version": current}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "terms_current": True, "terms": current}
    assert client.get("/api/me", headers=h).json()["terms_current"] is True
    assert _user(client, uid).terms_accepted_version == current


def test_accepting_terms_needs_a_token(client):
    r = client.post("/api/legal/accept", json={"terms_version": legal.LEGAL_VERSIONS["terms"]})
    assert r.status_code == 401, r.text


def test_accepting_the_same_version_again_does_not_move_the_time(client):
    current = legal.LEGAL_VERSIONS["terms"]
    h, uid = _sign_in(client, "+918000000010", terms_version=current)
    first = _user(client, uid).terms_accepted_at
    assert client.post("/api/legal/accept", json={"terms_version": current}, headers=h).status_code == 200
    assert _user(client, uid).terms_accepted_at == first


def test_accepting_a_blank_or_oversized_version_is_refused(client):
    h, _ = _sign_in(client, "+918000000011")
    for bad in ("", "   ", "x" * 33):
        r = client.post("/api/legal/accept", json={"terms_version": bad}, headers=h)
        assert r.status_code == 422, (bad, r.text)
    r = client.post("/api/legal/accept", json={"terms_version": "2026-12-16", "extra": 1}, headers=h)
    assert r.status_code == 422, r.text


def test_a_7_3_database_gains_the_consent_columns(tmp_path):
    """8.0 adds two columns to `users` and no table; an existing database must get them on restart (app/db.py),
    without touching the accounts already in it."""
    import asyncio

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import db, models  # noqa: F401  (importing models registers the tables on Base.metadata)
    from app.db import Base

    async def run():
        eng = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/old.db")
        async with eng.begin() as conn:
            # The three tables an upgrading database already has, each missing the columns 8.0 adds. `username` and
            # `alias_code` are on `users` because a real 7.3 table has them, and since v8.0 `add_missing_columns`
            # creates their unique indexes on EVERY dialect, not just SQLite.
            await conn.execute(text(
                "CREATE TABLE users (id VARCHAR(32) PRIMARY KEY, name VARCHAR(80), username VARCHAR(32), "
                "alias_code VARCHAR(16))"
            ))
            await conn.execute(text("CREATE TABLE verify_state (user_id VARCHAR(32) PRIMARY KEY)"))
            await conn.execute(text("CREATE TABLE verify_sessions (id VARCHAR(32) PRIMARY KEY)"))
            await conn.execute(text("INSERT INTO users (id, name) VALUES ('u1', 'Old Person')"))
            # Exactly the order `init_db` uses, and since v8.0 the order MATTERS: `add_missing_columns` now creates
            # indexes on `connections`, `messages`, `group_messages` and `devices`, so every table has to exist
            # before it runs. `create_all` skips the three tables above, so they stay as an old database left them.
            await conn.run_sync(Base.metadata.create_all)
            await db.add_missing_columns(conn)
            await db.add_missing_columns(conn)  # running it again changes nothing
            cols = {r[1] for r in (await conn.execute(text("PRAGMA table_info(users)"))).all()}
            kept = (await conn.execute(text("SELECT name, terms_accepted_version, terms_accepted_at FROM users"))).one()
        await eng.dispose()
        return cols, kept

    cols, kept = asyncio.run(run())
    assert {"terms_accepted_version", "terms_accepted_at"} <= cols
    assert tuple(kept) == ("Old Person", None, None)  # an account from 7.3 simply has not accepted yet


# ---- the version cannot drift away from the wording -------------------------------------------------------------

def test_a_legal_page_cannot_change_without_a_new_version(client):
    """THE test of §8.0 A: the apps record a version string and show a re-consent screen when it changes, so a page
    whose wording changed while its version stayed put would silently leave every user consented to text they were
    never shown. Each published version is pinned to the exact wording it was published with."""
    for page, published in PUBLISHED.items():
        version = legal.LEGAL_VERSIONS[page]
        digest = legal.page_digest(page)
        assert version in published, (
            f"/legal/{page} declares version {version!r}, which has never been published.\n"
            f"If you changed the wording, that is right — now add  {version!r}: {digest!r}  to PUBLISHED in "
            f"{__file__}."
        )
        assert published[version] == digest, (
            f"/legal/{page} was published as version {version!r} with wording {published[version]!r}, but the page "
            f"body now hashes to {digest!r}: the wording changed and the version did not.\n"
            f"Give the page a NEW dated version in app/routers/legal.py (LEGAL_VERSIONS) and add that version with "
            f"{digest!r} to PUBLISHED. Do not re-point a version that apps have already recorded."
        )


def test_each_page_prints_the_version_it_declares(client):
    """The page and GET /api/legal/version must never disagree: the app shows one and records the other."""
    served = client.get("/api/legal/version").json()
    for page in ("privacy", "terms"):
        version = legal.LEGAL_VERSIONS[page]
        assert served[page] == version
        text = client.get(f"/legal/{page}").text
        assert f"Version {version}" in text, f"/legal/{page} does not print its own version"


def test_the_versions_are_sane_dates(client):
    today = date.today()
    for page, version in legal.LEGAL_VERSIONS.items():
        d = date.fromisoformat(version)  # raises if it is not YYYY-MM-DD
        assert d <= today, f"/legal/{page} declares a version in the future: {version}"


# ---- B. the pages ----------------------------------------------------------------------------------------------

def test_the_delete_account_page_is_public_html_and_names_the_contact_email(client, monkeypatch):
    """Google Play requires a WEB page for account deletion, reachable without signing in, for any app with
    accounts (VERIFY-CONTRACT.md §8.0 C)."""
    monkeypatch.setattr(settings, "contact_email", "privacy@example.com")
    r = client.get("/legal/delete-account")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    t = " ".join(r.text.split())
    assert "privacy@example.com" in t and "mailto:privacy@example.com" in t
    for needle in ("Delete your Hey account", "Settings", "Delete account", "DELETE",
                   "If you no longer have the app", "30 days"):
        assert needle in t, needle
    # Hey styling, no external assets
    assert "/fonts/figtree_regular.ttf" in r.text and "#111A2E" in r.text
    assert "http://" not in r.text and "https://" not in r.text
    assert 'name="viewport"' in r.text


def test_the_delete_account_page_is_linked_from_the_other_legal_pages(client):
    for page in ("privacy", "terms", "support", "delete-account"):
        assert '/legal/delete-account"' in client.get(f"/legal/{page}").text


def test_an_unfilled_placeholder_is_an_obvious_todo_even_in_production(client, monkeypatch):
    """A production server with LEGAL_COMPANY unset must render something obviously incomplete, never a blank."""
    monkeypatch.setattr(settings, "hey_env", "production")
    for name in ("legal_company", "legal_address", "contact_email", "legal_jurisdiction"):
        monkeypatch.setattr(settings, name, "")
    for page in ("privacy", "terms", "support", "delete-account"):
        t = client.get(f"/legal/{page}").text
        assert "TODO" in t, f"/legal/{page} hides its unfilled placeholders"
        assert "LEGAL_COMPANY" in t and "CONTACT_EMAIL" in t, f"/legal/{page} does not say what is missing"
        assert "[Company legal name]" in t
        # nothing silently blank
        assert "operated by , " not in t and "operated by ." not in t
        assert "Contact: ." not in t and "<p></p>" not in t
    t = client.get("/legal/privacy").text
    assert "Privacy policy" in t and len(t) > 8000  # still the whole policy, not a stub


def test_a_page_with_a_todo_banner_is_not_cached(client, monkeypatch):
    """A page still showing placeholders must not sit in a CDN for five minutes after the operator fixes .env."""
    for name in ("legal_company", "legal_address", "contact_email", "legal_jurisdiction"):
        monkeypatch.setattr(settings, name, "")
    for page in ("privacy", "terms", "support", "delete-account"):
        assert client.get(f"/legal/{page}").headers["cache-control"] == "no-cache", page
    for name, value in (("legal_company", "A Ltd"), ("legal_address", "Somewhere"),
                        ("contact_email", "a@example.com"), ("legal_jurisdiction", "India")):
        monkeypatch.setattr(settings, name, value)
    for page in ("privacy", "terms", "support", "delete-account"):
        assert client.get(f"/legal/{page}").headers["cache-control"] == "public, max-age=300", page


def test_a_filled_in_server_shows_no_todo(client, monkeypatch):
    monkeypatch.setattr(settings, "legal_company", "Peacehaven Labs Private Limited")
    monkeypatch.setattr(settings, "legal_address", "12 Example Road, Pune 411001, India")
    monkeypatch.setattr(settings, "contact_email", "privacy@example.com")
    monkeypatch.setattr(settings, "legal_jurisdiction", "India")
    for page in ("privacy", "terms", "support", "delete-account"):
        t = client.get(f"/legal/{page}").text
        assert "TODO" not in t, f"/legal/{page} still shows a TODO with everything filled in"
        assert "Peacehaven Labs Private Limited" in t


# ---- B. the privacy page says what this server actually does -----------------------------------------------------

PRIVACY_DECLARES = [
    # what is collected
    ("phone number", "Phone number"),
    ("profile", "@username"),
    ("date of birth", "Date of birth"),
    ("connections", "Connections"),
    ("groups", "Groups and communities"),
    ("envelopes", "sealed envelope"),
    ("metadata", "who sent a message to whom"),
    ("metadata: size", "the size of files"),
    ("metadata: when", "when, its type"),
    ("call log", "who called whom"),
    ("devices", "public encryption keys"),
    ("push tokens", "Push notifications"),
    ("reports", "Reports"),
    ("consent record", "which version of these terms you accepted"),
    ("admin audit", "every decision the operator makes"),
    ("server logs", "Server logs"),
    # verification
    ("face template", "face template"),
    # The page used to say the template "cannot be turned back into a photograph". It now says what is true: Hey
    # never does it, the template is encrypted, and a rough likeness can be rebuilt from numbers of this kind by
    # someone with the tools. tests/test_legal_pages.py guards the retreat from the absolute claim.
    ("face template is not a photo", "It is not a photograph"),
    ("encrypted template", "encrypted with a key that is kept apart from the database"),
    ("id images retention", "at most 7 days"),
    ("name from the ID", "the name on your ID"),
    ("dob from the ID", "compare the date of birth on it with the date of birth on your profile"),
    ("document fingerprint", "keyed fingerprint"),
    # Likewise: HMAC over a 12-digit Aadhaar number is one-way only while the key is secret.
    ("fingerprint is one-way while the key is secret", "without that secret key"),
    ("one ID one account", "only one account"),
    ("duplicate face check", "compare your face template with the templates of other accounts"),
    ("no automatic block", "never blocked automatically"),
    ("no Aadhaar number", "never store your Aadhaar number"),
    ("explicit consent", "explicit consent"),
    ("withdraw", "Withdrawing consent"),
    ("3 year limit", "3 years"),
    # identity recovery = account deletion
    ("recovery", "If the document is already on another account"),
    ("recovery: masked", "most of the digits hidden"),
    ("recovery: typed DELETE", "Nothing happens unless you type DELETE"),
    ("recovery: irreversible", "deleted for good"),
    ("recovery: 15 minutes", "expires after 15 minutes"),
    ("recovery: tells nothing", "nothing about that account"),
    # view-once camera / screenshot detection
    ("view-once", "view-once"),
    ("on the viewer's own phone", "on that phone"),
    ("no image leaves the phone", "no picture of you and nothing from your camera is sent"),
    ("only a flag", "only that the photo was closed"),
    # age
    ("13+", "at least 13"),
    ("under 13 refused", "under 13"),
    # what Hey cannot see
    ("cannot read messages", "cannot read"),
    ("not in the call media path", "never pass through the Hey server"),
]


@pytest.mark.parametrize("what,needle", PRIVACY_DECLARES, ids=[w for w, _ in PRIVACY_DECLARES])
def test_the_privacy_page_declares_what_8_0_collects(client, what, needle):
    assert needle in " ".join(client.get("/legal/privacy").text.split()), what


def test_the_privacy_page_has_a_what_hey_cannot_see_section(client):
    t = " ".join(client.get("/legal/privacy").text.split())
    assert "What Hey cannot see" in t
    # The headings of the section's bullets. The intro used to repeat them in a sentence; it now says where the
    # limits of each promise are instead, and each promise is made (and bounded) in its own bullet.
    for needle in ("The contents of your messages.", "What is said or shown in a call.",
                   "Your face, from the face template."):
        assert needle in t, needle


TERMS_DECLARES = [
    ("version + re-consent", "we will give these terms a new version"),
    ("13+", "at least 13"),
    ("e2ee", "end-to-end encrypted"),
    ("zero tolerance", "Zero tolerance"),
    ("reports in 24 hours", "within 24 hours"),
    ("verification optional", "Verification is optional"),
    ("identity recovery warning", "deleted for good"),
    ("view-once is not a promise", "cannot promise that a view-once photo"),
    ("push", "notification"),
    ("delete your account", "/legal/delete-account"),
    ("privacy link", "/legal/privacy"),
]


@pytest.mark.parametrize("what,needle", TERMS_DECLARES, ids=[w for w, _ in TERMS_DECLARES])
def test_the_terms_cover_what_the_contract_asks_for(client, what, needle):
    assert needle in " ".join(client.get("/legal/terms").text.split()), what


def test_version_is_current(client):
    assert client.get("/api/health").json()["version"] == "8.0.0"
