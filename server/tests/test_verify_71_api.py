"""7.1 identity rules at the API (VERIFY-CONTRACT.md "7.1"): date of birth on the profile (private, 13+), the ID's
birth date must equal it, one ID = one account (keyed fingerprint, never the number), another ID for the same person,
the same face on two accounts goes to the operator, the status additions, the operator tool. The models are the
stand-in of test_verify_api.py: each test says what the pipeline "read"."""
import io
import re
from datetime import date

import pytest
from test_features_51 import _db
from test_two_phones import sign_in
from test_verify_api import CONSENT, DOB, _face, _id, _id_result, _nobody_else_enrolled, _person, _state, _vec, fake  # noqa: F401

from app.models import User, VerifyAttempt, VerifyState
from app.tools import verify as verify_tool
from app.verify import decide, store
from app.verify.liveness import Liveness

FP1 = "a1" * 32
FP2 = "b2" * 32
DOB_UNREAD = decide.DOB_UNREAD  # 7.3 C: a birth date that could not be read is a retry
_seed = iter(range(7100, 7999))


def _me(client, h):
    return client.get("/api/me", headers=h).json()


def _enrolled(client, fake_, phone, name="Anna Eriksson", dob=DOB, template=None):
    """A consenting person with a passed face check. Everybody gets a face of their own unless `template` is given."""
    h = _person(client, phone, name, dob=dob)
    fake_.face = Liveness("passed", None, 0.91, 0.8, template=template if template is not None else _vec(next(_seed)))
    assert _face(client, h).json()["status"] == "passed"
    return h


def _show(client, ref) -> str:
    out = io.StringIO()
    assert client.portal.call(verify_tool.run, ["show", ref], out, False) == 0
    return out.getvalue()


# ---- date of birth on the profile ---------------------------------------------------------------------------------

def test_dob_is_set_with_patch_me_and_returned_only_to_me(client):
    h = sign_in(client, "+916171000001", "Dob Person", "dobperson", verify_all=False, dob=None)
    assert _me(client, h)["dob"] is None
    r = client.patch("/api/me", json={"dob": "1990-05-17"}, headers=h)
    assert r.status_code == 200 and r.json()["dob"] == "1990-05-17"
    assert _me(client, h)["dob"] == "1990-05-17"
    assert client.patch("/api/me", json={"headline": "x"}, headers=h).json()["dob"] == "1990-05-17"  # untouched by other edits


def test_dob_must_make_the_person_at_least_13(client):
    h = sign_in(client, "+916171000002", "Young Person", "youngperson", verify_all=False, dob=None)
    today = date.today()
    for bad in (today.replace(year=today.year - 12).isoformat(), today.replace(year=today.year - 5).isoformat()):
        r = client.patch("/api/me", json={"dob": bad}, headers=h)
        assert r.status_code == 422 and r.json()["detail"] == "You must be at least 13 to use Hey", r.text
    assert _me(client, h)["dob"] is None
    thirteen = date(today.year - 13, today.month, 1).isoformat()  # 13 this month (or earlier): allowed
    assert client.patch("/api/me", json={"dob": thirteen}, headers=h).status_code == 200


def test_dob_must_be_a_real_past_date(client):
    h = sign_in(client, "+916171000003", "Odd Person", "oddperson", verify_all=False, dob=None)
    for bad in ("1850-01-01", "17-05-1990", "1990-02-30", "soon", 19900517):
        assert client.patch("/api/me", json={"dob": bad}, headers=h).status_code == 422, bad
    assert _me(client, h)["dob"] is None


def test_dob_is_never_shown_to_other_people(client):
    a = sign_in(client, "+916171000004", "Private Dob", "privatedob")
    b = sign_in(client, "+916171000005", "Curious Cat", "curiouscat")
    client.patch("/api/me", json={"dob": "1987-03-29"}, headers=a)
    a_id = _me(client, a)["id"]
    req = client.post("/api/requests", json={"to": a_id}, headers=b)
    seen = [client.get("/api/people", params={"q": "Private"}, headers=b), client.get(f"/api/people/{a_id}", headers=b), req,
            client.get("/api/requests", headers=a), client.get("/api/requests", headers=b)]
    rid = client.get("/api/requests", headers=a).json()["incoming"][0]["id"]
    seen += [client.post(f"/api/requests/{rid}/accept", headers=a), client.get("/api/contacts", headers=b), client.get(f"/api/people/{a_id}", headers=b),
             client.get("/api/conversations", headers=b)]
    for r in seen:
        assert r.status_code < 300, r.text
        assert "1987-03-29" not in r.text and '"dob"' not in r.text and "birth" not in r.text, r.request.url
    from app import schemas
    for model in (schemas.PersonOut, schemas.ProfileOut, schemas.ContactOut, schemas.GroupMemberOut, schemas.WorldUserOut):
        assert "dob" not in model.model_fields


# ---- /api/verify/id needs it --------------------------------------------------------------------------------------

def test_id_check_needs_the_dob_first(client, fake):
    h = _enrolled(client, fake, "+916171000010", dob=None)
    assert client.get("/api/verify/status", headers=h).json()["dob_set"] is False
    fake.id = _id_result()
    r = _id(client, h)
    assert r.status_code == 409 and r.json()["detail"] == "Add your date of birth first"
    assert not any(c[0] == "id" for c in fake.calls)  # nothing was read
    assert client.get("/api/verify/status", headers=h).json()["attempts_left"] == 5  # and it didn't cost an attempt
    client.patch("/api/me", json={"dob": DOB}, headers=h)
    assert client.get("/api/verify/status", headers=h).json()["dob_set"] is True
    assert _id(client, h).json()["status"] == "verified"


def test_matching_dob_verifies_and_is_reported(client, fake):
    h = _enrolled(client, fake, "+916171000011")
    fake.id = _id_result(dob=date(1990, 5, 17))
    out = _id(client, h).json()
    assert out["status"] == "verified" and out["dob_match"] == {"result": "match"}
    assert _me(client, h)["id_verified"] is True and _state(client, h).dob_result == "match"


def test_different_dob_fails_with_the_contract_reason(client, fake):
    h = _enrolled(client, fake, "+916171000012")
    fake.id = _id_result(dob=date(1990, 5, 18))
    out = _id(client, h).json()
    assert (out["status"], out["reason"], out["dob_match"]) == ("failed", "Date of birth doesn't match your profile", {"result": "mismatch"})
    assert _me(client, h)["id_verified"] is False
    st = client.get("/api/verify/status", headers=h).json()
    assert st["id"] == "failed" and _state(client, h).id_reason == "Date of birth doesn't match your profile"
    # the person corrects the profile and tries again
    client.patch("/api/me", json={"dob": "1990-05-18"}, headers=h)
    assert _id(client, h).json()["status"] == "verified"


def test_an_unreadable_dob_is_reported_and_asks_for_a_sharper_photo(client, fake):
    """7.1 sent such a card to a human; 7.2 (§7.2 A.1) decided it on everything else and verified it. 7.3 C reverses
    that: without a birth date nothing can be verified, so this card (passport, check digits hold, name match,
    face 0.61) comes back as a retry and nothing is stored. A date that DISAGREES is still a hard fail (the test
    above), and `dob_match` still reports what happened. The whole rule lives in tests/test_verify_73_dob.py."""
    h = _enrolled(client, fake, "+916171000013")
    fake.id = _id_result(dob=None)
    out = _id(client, h).json()
    assert (out["status"], out["reason"], out["dob_match"]) == ("retry", DOB_UNREAD, {"result": "unknown"})
    st = _state(client, h)
    assert st.id_status == "none" and st.review_blob is None and st.dob_result is None
    assert _me(client, h)["id_verified"] is False


def test_aadhaar_with_only_a_year_of_birth(client, fake):
    h = _enrolled(client, fake, "+916171000014")
    fake.id = _id_result(dob=None, dob_year=1990, doc_type="aadhaar", country="IND", mrz=None)
    out = _id(client, h, "aadhaar").json()
    assert out["status"] == "verified" and out["dob_match"] == {"result": "match"}
    h2 = _enrolled(client, fake, "+916171000015")
    fake.id = _id_result(dob=None, dob_year=1991, doc_type="aadhaar", country="IND", mrz=None)
    out = _id(client, h2, "aadhaar").json()
    assert (out["status"], out["reason"], out["dob_match"]["result"]) == ("failed", "Date of birth doesn't match your profile", "mismatch")


def test_other_failures_keep_their_own_reason(client, fake):
    h = _enrolled(client, fake, "+916171000016")
    fake.id = _id_result("failed", "Name doesn't match your profile", name="Maria Svensson", match="mismatch", dob=date(1971, 1, 1))
    out = _id(client, h).json()
    assert (out["status"], out["reason"], out["dob_match"]["result"]) == ("failed", "Name doesn't match your profile", "mismatch")
    fake.id = _id_result("retry", "Photo is blurry", name=None, match="mismatch", face="no_face", score=0.0, counted=False, dob=None)
    out = _id(client, h).json()
    assert (out["status"], out["reason"], out["dob_match"]["result"]) == ("retry", "Photo is blurry", "unknown")


def test_changing_dob_after_verification_takes_the_badge(client, fake):
    h = _enrolled(client, fake, "+916171000017")
    fake.id = _id_result()
    assert _id(client, h).json()["status"] == "verified"
    assert client.patch("/api/me", json={"dob": DOB}, headers=h).json()["id_verified"] is True  # the same date: nothing happens
    me = client.patch("/api/me", json={"dob": "1991-05-17"}, headers=h).json()
    assert me["id_verified"] is False and me["verified"] is False and me["face_verified"] is True
    st = _state(client, h)
    assert (st.id_status, st.id_reason, st.decided_by) == ("failed", "Your date of birth no longer matches your ID", "dob_change")
    assert client.patch("/api/me", json={"dob": DOB}, headers=h).json()["id_verified"] is False  # changing back doesn't restore it
    fake.id = _id_result()
    assert _id(client, h).json()["status"] == "verified"  # verifying again does


# ---- one ID = one account -----------------------------------------------------------------------------------------

def test_the_same_document_cannot_verify_a_second_account(client, fake):
    a = _enrolled(client, fake, "+916171000020")
    fake.id = _id_result(doc_fingerprint=FP1)
    assert _id(client, a).json()["status"] == "verified"
    assert _state(client, a).doc_fingerprint == FP1
    b = _enrolled(client, fake, "+916171000021")
    out = _id(client, b).json()
    assert (out["status"], out["reason"]) == ("failed", "This ID is already linked to another account")
    assert _me(client, b)["id_verified"] is False and _state(client, b).doc_fingerprint is None
    assert _me(client, a)["id_verified"] is True  # the first holder is not touched
    assert _id(client, a).json()["status"] == "verified"  # and can show the same document again
    # a different document is fine for the second person
    fake.id = _id_result(doc_fingerprint=FP2)
    assert _id(client, b).json()["status"] == "verified"


def test_a_document_without_a_readable_number_is_allowed_twice(client, fake):
    fake.id = _id_result(doc_fingerprint=None)
    for phone in ("+916171000022", "+916171000023"):
        h = _enrolled(client, fake, phone)
        assert _id(client, h).json()["status"] == "verified"
        assert _state(client, h).doc_fingerprint is None


def test_a_document_waiting_for_review_is_taken_too(client, fake):
    a = _enrolled(client, fake, "+916171000024")
    fake.id = _id_result("review", None, match="partial", doc_fingerprint="c3" * 32)
    assert _id(client, a).json()["status"] == "review"
    b = _enrolled(client, fake, "+916171000025")
    fake.id = _id_result(doc_fingerprint="c3" * 32)
    assert _id(client, b).json()["reason"] == "This ID is already linked to another account"


def test_deleting_the_account_frees_the_document(client, fake):
    a = _enrolled(client, fake, "+916171000026")
    fake.id = _id_result(doc_fingerprint="d4" * 32)
    assert _id(client, a).json()["status"] == "verified"
    b = _enrolled(client, fake, "+916171000027")
    assert _id(client, b).json()["status"] == "failed"
    assert client.request("DELETE", "/api/me", json={"confirm": "DELETE"}, headers=a).status_code == 200
    assert _id(client, b).json()["status"] == "verified"


def test_a_failed_check_does_not_take_the_document(client, fake):
    a = _enrolled(client, fake, "+916171000028")
    fake.id = _id_result("failed", "Face doesn't match your ID", face="mismatch", score=0.1, doc_fingerprint="e5" * 32)
    assert _id(client, a).json()["status"] == "failed"
    assert _state(client, a).doc_fingerprint is None  # somebody waving another person's card doesn't lock them out
    b = _enrolled(client, fake, "+916171000029")
    fake.id = _id_result(doc_fingerprint="e5" * 32)
    assert _id(client, b).json()["status"] == "verified"


def test_only_a_fingerprint_is_stored_never_a_number_or_a_birth_date(client, fake):
    h = _enrolled(client, fake, "+916171000030")
    fake.id = _id_result(doc_fingerprint=store.fingerprint("passport", "UTO", "L898902C3"), dob=date(1990, 5, 17))
    assert _id(client, h).json()["status"] == "verified"
    st = _state(client, h)
    assert re.fullmatch(r"[0-9a-f]{64}", st.doc_fingerprint)
    row = {c.name: getattr(st, c.name) for c in VerifyState.__table__.columns}
    assert not any("L898902C3" in str(v) or "1990-05-17" in str(v) for v in row.values())
    assert not {"dob", "birth", "date_of_birth", "id_number", "document_number"} & set(row)


# ---- the same person with another ID ------------------------------------------------------------------------------

def test_same_person_can_verify_with_another_id_which_replaces_the_record(client, fake):
    a = _enrolled(client, fake, "+916171000040")
    fake.id = _id_result(doc_fingerprint="f6" * 32, doc_type="passport")
    assert _id(client, a).json()["status"] == "verified"
    fake.id = _id_result(doc_fingerprint="a7" * 32, doc_type="driving_licence", country="IND", mrz=None, name="Anna Eriksson")
    assert _id(client, a).json()["status"] == "verified"
    st = _state(client, a)
    assert (st.doc_type, st.country, st.doc_fingerprint, st.name_on_id) == ("driving_licence", "IND", "a7" * 32, "Anna Eriksson")
    assert _me(client, a)["id_verified"] is True
    # the passport is no longer tied to this account
    b = _enrolled(client, fake, "+916171000041")
    fake.id = _id_result(doc_fingerprint="f6" * 32)
    assert _id(client, b).json()["status"] == "verified"


def test_another_id_must_pass_name_face_and_dob_or_the_earlier_result_stands(client, fake):
    a = _enrolled(client, fake, "+916171000042")
    fake.id = _id_result(doc_fingerprint="b8" * 32)
    assert _id(client, a).json()["status"] == "verified"
    fake.id = _id_result(doc_fingerprint="c9" * 32, dob=date(1985, 1, 1), doc_type="driving_licence")
    out = _id(client, a).json()
    assert (out["status"], out["reason"]) == ("failed", "Date of birth doesn't match your profile")
    st = _state(client, a)
    assert (st.id_status, st.doc_fingerprint, st.doc_type) == ("verified", "b8" * 32, "passport") and _me(client, a)["id_verified"] is True


# ---- the same face on two accounts --------------------------------------------------------------------------------

def test_same_face_on_two_accounts_goes_to_the_operator(client, fake):
    face = _vec(4242)
    a = _enrolled(client, fake, "+916171000050", template=face)
    fake.id = _id_result()
    assert _id(client, a).json()["status"] == "verified"  # the first account is alone: nothing to notice
    b = _enrolled(client, fake, "+916171000051", "Bella Other", template=face)
    a_id, b_id = _me(client, a)["id"], _me(client, b)["id"]
    assert _state(client, b).dup_face_of == a_id and _me(client, b)["face_verified"] is True  # noted at enrolment, never blocked
    fake.id = _id_result(name="Bella Other")
    out = _id(client, b).json()
    assert (out["status"], out["reason"]) == ("review", None)
    st = _state(client, b)
    assert st.id_status == "review" and st.review_blob and _me(client, b)["id_verified"] is False
    assert _me(client, a)["id_verified"] is True  # nobody is blocked automatically
    shown = _show(client, b_id)
    assert "Duplicate face" in shown and a_id in shown and b_id in shown
    assert b_id in _show(client, a_id)  # and from the other side
    # the operator decides
    assert client.portal.call(verify_tool.run, ["approve", b_id], io.StringIO(), False) == 0
    assert _me(client, b)["id_verified"] is True


def test_a_merely_similar_face_is_not_flagged(client, fake):
    import numpy as np

    base, other = _vec(5151), _vec(5152)
    near = 0.5 * base + np.sqrt(1 - 0.25) * (other - (other @ base) * base) / np.linalg.norm(other - (other @ base) * base)  # cosine 0.50
    a = _enrolled(client, fake, "+916171000052", template=base)
    b = _enrolled(client, fake, "+916171000053", template=near.astype(np.float32))
    assert _state(client, b).dup_face_of is None
    fake.id = _id_result()
    assert _id(client, b).json()["status"] == "verified" and _id(client, a).json()["status"] == "verified"


def test_duplicate_face_appearing_after_enrolment_is_caught_at_the_id_check(client, fake):
    face = _vec(6161)
    b = _enrolled(client, fake, "+916171000054", template=face)  # enrols first, alone
    a = _enrolled(client, fake, "+916171000055", template=face)  # the second account with that face
    fake.id = _id_result()
    out = _id(client, b).json()  # the first one's ID check now sees the other account too
    assert out["status"] == "review" and _state(client, b).dup_face_of == _me(client, a)["id"]


# ---- operator tool ------------------------------------------------------------------------------------------------

def test_operator_show_has_dob_match_and_fingerprint_presence_not_value(client, fake):
    h = _enrolled(client, fake, "+916171000060")
    fake.id = _id_result(doc_fingerprint="ab" * 32)
    _id(client, h)
    shown = _show(client, _me(client, h)["id"])
    assert re.search(r"DOB match\s+match", shown) and re.search(r"Fingerprint\s+present", shown)
    # not even a 12-character prefix of it ("abab" alone also matches by chance inside a random hex account id)
    assert "ab" * 32 not in shown and "ab" * 6 not in shown and DOB not in shown
    assert re.search(r"Duplicate face\s+none", shown)
    h2 = _enrolled(client, fake, "+916171000061")
    fake.id = _id_result(doc_fingerprint=None)  # a card with no readable number
    _id(client, h2)
    shown = _show(client, _me(client, h2)["id"])
    assert re.search(r"DOB match\s+match", shown) and re.search(r"Fingerprint\s+none", shown)
    # 7.3 C: a card whose birth date could not be read never reaches the operator — it is a retry, nothing is stored
    fake.id = _id_result(dob=None, doc_fingerprint=None)
    assert _id(client, h2).json()["status"] == "retry"
    assert re.search(r"DOB match\s+match", _show(client, _me(client, h2)["id"]))  # the earlier result stands


# ---- upgrade of an existing database ------------------------------------------------------------------------------

def test_a_7_0_database_gets_the_new_columns(tmp_path):
    import asyncio

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import db

    async def run():
        eng = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/old.db")
        async with eng.begin() as conn:
            await conn.execute(text("CREATE TABLE users (id VARCHAR(32) PRIMARY KEY, name VARCHAR(80))"))
            await conn.execute(text("CREATE TABLE verify_state (user_id VARCHAR(32) PRIMARY KEY, id_status VARCHAR(8))"))
            await conn.execute(text("CREATE TABLE verify_sessions (id VARCHAR(32) PRIMARY KEY)"))
            await conn.execute(text("INSERT INTO users (id, name) VALUES ('u1', 'Old Person')"))
            await db.add_missing_columns(conn)
            await db.add_missing_columns(conn)  # running it again changes nothing
            users = {r[1] for r in (await conn.execute(text("PRAGMA table_info(users)"))).all()}
            vs = {r[1] for r in (await conn.execute(text("PRAGMA table_info(verify_state)"))).all()}
            kept = (await conn.execute(text("SELECT name, dob FROM users"))).one()
        await eng.dispose()
        return users, vs, kept

    users, vs, kept = asyncio.run(run())
    assert "dob" in users and {"doc_fingerprint", "dob_result", "dup_face_of"} <= vs
    assert tuple(kept) == ("Old Person", None)


# ---- what we tell people ------------------------------------------------------------------------------------------

def test_privacy_page_says_what_7_1_collects(client):
    t = " ".join(client.get("/legal/privacy").text.split())
    for needle in ("Date of birth", "never shown to other people", "at least 13", "compare the date of birth on it with the date of birth on your profile",
                   # 8.0 legal review: the page no longer says the fingerprint "cannot be turned back into the
                   # number" with no qualification — HMAC over a 12-digit Aadhaar number is one-way only while
                   # VERIFY_KEY stays secret, so the page now says "without that secret key" and explains that the
                   # key is the protection. tests/test_legal_pages.py guards the retreat from the absolute claim.
                   "keyed fingerprint", "without that secret key", "only one account",
                   "compare your face template with the templates of other accounts", "never store your Aadhaar number"):
        assert needle in t, needle
    # two 7.0 sentences that are no longer true
    assert "we never store your date of birth" not in t and "no searching for a face across accounts" not in t
    assert "never blocked automatically" in t


def test_version_is_current(client):
    # 7.3 bumped it (strict view-once, identity recovery, Log in/Sign up); these 7.1 rules all still hold,
    # except that a birth date which cannot be read is now a retry (7.3 C, tests/test_verify_73_dob.py).
    assert client.get("/api/health").json()["version"] == "8.0.0"
