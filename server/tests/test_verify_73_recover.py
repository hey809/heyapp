"""7.3 D (VERIFY-CONTRACT.md §7.3 D): identity recovery — the same person on a new phone number.

When POST /api/verify/id finds the document's fingerprint on another live account, and the enrolled face, the name
and the date of birth of BOTH accounts agree, the answer is `recover` with a short-lived signed token. Confirming it
(POST /api/verify/recover, typed DELETE) deletes the OLD account completely — the same code path as
DELETE /api/me — and verifies the new one.

Everything about the token is security-critical, so it is tested from both sides: it must be useless for anybody
else, usable once, dead after 15 minutes, and dead if either account changed after it was handed out."""
import re
from datetime import date, timedelta

import jwt
import pytest
from e2ee_helpers import send, token_of
from sqlalchemy import func, or_, select
from test_features_51 import _blob_exists, _connect, _db, _group_post, _next, _now, _sweep, _upload
from test_two_phones import JPG, sign_in
from test_verify_71_api import _enrolled, _me
from test_verify_api import _face, _id, _id_result, _nobody_else_enrolled, _state, _vec, fake  # noqa: F401  (fixtures)

from app.config import settings
from app.models import (
    AdminAudit, Attachment, Connection, ConnPolicy, ConnRequest, Device, Envelope, Group, GroupMember, GroupMessage,
    Message, RecoveryToken, User, VerifyState,
)
from app.verify import recover as recover_mod

FACE = None  # set per test: the one face shared by the old and the new account
ID_TAKEN = "This ID is already linked to another account"
INVALID = "That recovery request is no longer valid. Take a photo of your ID again."
NAME, DOB = "Anna Eriksson", "1990-05-17"


def _count(client, model, *conds):
    return _db(client, lambda s: s.scalar(select(func.count()).select_from(model).where(*conds)))


def _row(client, token_or_jti):
    jti = token_or_jti if len(token_or_jti) == 32 else jwt.decode(token_or_jti, options={"verify_signature": False})["jti"]
    return _db(client, lambda s: s.get(RecoveryToken, jti))


def _fp(phone: str) -> str:
    import hashlib

    return hashlib.sha256(phone.encode()).hexdigest()  # a document of its own per test, never a real number


def _offer(client, fake_, old_phone, new_phone, *, seed=9100, name=NAME, dob=DOB, template=None, fingerprint=None, **id_kw):
    """An old verified account and the same person on a new number, who has just photographed the same document.
    `seed` is the face the pair shares — one per pair, since the stand-in's faces are compared across accounts."""
    fp = fingerprint or _fp(old_phone)
    old = _enrolled(client, fake_, old_phone, NAME, dob=DOB, template=_vec(seed))
    fake_.id = _id_result(doc_fingerprint=fp)
    assert _id(client, old).json()["status"] == "verified", "the old account must be verified first"
    new = _enrolled(client, fake_, new_phone, name, dob=dob, template=_vec(seed) if template is None else template)
    status, reason = id_kw.pop("status", "verified"), id_kw.pop("reason", None)
    fake_.id = _id_result(status, reason, doc_fingerprint=fp, **id_kw)
    out = _id(client, new).json()
    return old, new, out


def _recover(client, h, token, confirm="DELETE"):
    body = {"token": token}
    if confirm is not None:
        body["confirm"] = confirm
    return client.post("/api/verify/recover", json=body, headers=h)


# ---- the offer -----------------------------------------------------------------------------------------------

def test_the_same_person_on_a_new_number_is_offered_recovery(client, fake):
    old, new, out = _offer(client, fake, "+917320000001", "+917320000002")
    assert out["status"] == "recover"
    assert out["reason"] == "You already have a Hey account on +91••••0001."
    rec = out["recover"]
    assert set(rec) == {"masked_phone", "created_at", "token"}
    assert rec["masked_phone"] == "+91••••0001" and re.fullmatch(r"\+91•{4}\d{4}", rec["masked_phone"])
    old_id = _me(client, old)["id"]
    old_row = _db(client, lambda s: s.get(User, old_id))
    assert rec["created_at"].startswith(old_row.created_at.isoformat()[:19])
    # the normal verified result travels with it, so the app can show what was read
    assert out["name_on_id"] == "Anna Maria Eriksson" and out["dob_match"] == {"result": "match"}
    # nothing has happened yet: the old account is untouched, the new one is not verified
    assert _me(client, old)["id_verified"] is True and _me(client, new)["id_verified"] is False
    st = _state(client, new)
    assert (st.id_status, st.doc_fingerprint, st.review_blob) == ("recover", _fp("+917320000001"), None)
    assert client.get("/api/verify/status", headers=new).json()["id"] == "recover"
    assert _row(client, rec["token"]).used_at is None


def test_no_other_answer_carries_a_recover_block(client, fake):
    h = _enrolled(client, fake, "+917320000003")
    for kw, want in (({}, "verified"), ({"dob": date(1980, 1, 1)}, "failed"), ({"dob": None}, "retry")):
        fake.id = _id_result(**kw)
        out = _id(client, h).json()
        assert out["status"] == want and out["recover"] is None, (kw, out)


@pytest.mark.parametrize("what", ["face", "name", "dob"])
def test_a_face_name_or_birth_date_that_disagrees_is_refused_as_before(client, fake, what):
    """"Any disagree -> failed, This ID is already linked to another account" — today's behaviour."""
    phones = {"face": ("+917320000011", "+917320000012"), "name": ("+917320000013", "+917320000014"),
              "dob": ("+917320000015", "+917320000016")}[what]
    kw = {"face": {"template": _vec(9199)}, "name": {"name": "Bella Other"}, "dob": {"dob": "1991-05-17"}}[what]
    old, new, out = _offer(client, fake, *phones, **kw)
    assert (out["status"], out["reason"]) == ("failed", ID_TAKEN), out
    assert out["recover"] is None
    assert _state(client, new).id_status == "failed" and _me(client, old)["id_verified"] is True
    assert _count(client, RecoveryToken, RecoveryToken.user_id == _me(client, new)["id"]) == 0


def test_a_suspended_account_cannot_be_deleted_by_recovery(client, fake):
    """Otherwise a ban could be shaken off by deleting the banned account and verifying a new one."""
    old, new, _ = _offer(client, fake, "+917320000017", "+917320000018")
    old_id = _me(client, old)["id"]

    async def ban(s):
        (await s.get(User, old_id)).banned_at = _now()
        await s.commit()

    _db(client, ban)
    fake.id = _id_result(doc_fingerprint=_fp("+917320000017"))
    out = _id(client, new).json()
    assert (out["status"], out["reason"]) == ("failed", ID_TAKEN) and out["recover"] is None


def test_recovery_is_not_offered_when_the_card_itself_would_not_verify(client, fake):
    """Recovery lifts only the duplicate-document fail. A card that fails or waits for a person on its own merits
    cannot be turned into a verification by it — otherwise recovery would be a way around every other rule."""
    # a card the document check itself threw out (an expired one) keeps its own answer
    old, new, out = _offer(client, fake, "+917320000019", "+917320000020",
                           status="failed", reason="This ID has expired", expiry="expired")
    assert (out["status"], out["reason"]) == ("failed", "This ID has expired") and out["recover"] is None
    # a card that only gets as far as "review" is not a verification either
    fake.id = _id_result("review", None, match="partial", doc_fingerprint=_fp("+917320000019"))
    out = _id(client, new).json()
    assert (out["status"], out["reason"]) == ("failed", ID_TAKEN) and out["recover"] is None
    # and the same face on a THIRD account is still a case for a person
    fp2 = _fp("+917320000022")
    old2 = _enrolled(client, fake, "+917320000022", NAME, dob=DOB, template=_vec(9101))
    fake.id = _id_result(doc_fingerprint=fp2)
    assert _id(client, old2).json()["status"] == "verified"
    _enrolled(client, fake, "+917320000021", "Cee Lookalike", template=_vec(9101))  # a third account, same face
    new2 = _enrolled(client, fake, "+917320000023", NAME, dob=DOB, template=_vec(9101))
    fake.id = _id_result(doc_fingerprint=fp2)
    out2 = _id(client, new2).json()
    assert (out2["status"], out2["reason"]) == ("failed", ID_TAKEN) and out2["recover"] is None


def test_an_already_verified_account_is_not_offered_recovery(client, fake):
    """It has a badge of its own; the duplicate-document rule stands and its own record is kept."""
    new = _enrolled(client, fake, "+917320000025", NAME, dob=DOB, template=_vec(9102))
    fake.id = _id_result(doc_fingerprint="7f" * 32)
    assert _id(client, new).json()["status"] == "verified"  # verified with a document of its own
    old = _enrolled(client, fake, "+917320000024", NAME, dob=DOB, template=_vec(9102))
    fake.id = _id_result(doc_fingerprint="7e" * 32)
    assert _id(client, old).json()["status"] == "review"  # the same face as the account above: a case for a person
    fake.id = _id_result(doc_fingerprint="7e" * 32)  # and now that account's document on the verified one
    out = _id(client, new).json()
    assert (out["status"], out["reason"]) == ("failed", ID_TAKEN) and out["recover"] is None
    assert _state(client, new).doc_fingerprint == "7f" * 32  # the earlier result stands


# ---- confirming ----------------------------------------------------------------------------------------------

def test_confirming_deletes_the_old_account_completely_and_verifies_the_new_one(client, fake):
    """The deletion is DELETE /api/me's own code path (app/account.py), so nothing of the old account is left:
    its messages, groups, connections and files all go."""
    old, new, out = _offer(client, fake, "+917320000031", "+917320000032")
    old_id, new_id = _me(client, old)["id"], _me(client, new)["id"]
    friend = sign_in(client, "+917320000033", "Old Friend", "oldfriend73")
    friend_id = _me(client, friend)["id"]
    _connect(client, old, friend)
    att = _upload(client, old, friend_id)
    assert send(client, old, friend_id, kind="file", attachment_id=att).status_code == 201
    client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=old)
    avatar = _db(client, lambda s: s.get(User, old_id)).avatar_id
    group = client.post("/api/groups", json={"name": "Old Group", "members": [friend_id]}, headers=old).json()
    assert _group_post(client, old, group["id"]).status_code == 201
    assert _blob_exists(att) and _blob_exists(avatar)

    with client.websocket_connect(f"/api/ws?token={token_of(old)}") as wold:
        r = _recover(client, new, out["recover"]["token"])
        assert r.status_code == 200, r.text
        assert _next(wold, "account_deleted") == {"type": "account_deleted"}

    body = r.json()
    assert (body["status"], body["reason"]) == ("verified", None) and body["recover"] is None
    assert body["doc_type"] == "passport" and body["name_on_id"] == "Anna Maria Eriksson"
    assert body["name_match"]["profile_name"] == NAME and body["dob_match"] == {"result": "match"}
    # the new account is verified and owns the document now
    assert _me(client, new)["id_verified"] is True and _me(client, new)["verified"] is True
    st = _state(client, new)
    assert (st.id_status, st.doc_fingerprint, st.decided_by) == ("verified", _fp("+917320000031"), "recover")
    assert st.dup_face_of is None  # the only other account with that face was the one just deleted
    # the old account is gone, with everything about it
    assert client.get("/api/me", headers=old).status_code == 401
    assert _db(client, lambda s: s.get(User, old_id)) is None
    assert _db(client, lambda s: s.get(VerifyState, old_id)) is None
    assert _count(client, Message, or_(Message.sender_id == old_id, Message.recipient_id == old_id)) == 0
    assert _count(client, GroupMessage, GroupMessage.sender_id == old_id) == 0
    assert _count(client, Connection, or_(Connection.user_low == old_id, Connection.user_high == old_id)) == 0
    assert _count(client, ConnRequest, or_(ConnRequest.from_id == old_id, ConnRequest.to_id == old_id)) == 0
    assert _count(client, ConnPolicy, ConnPolicy.owner_id == old_id) == 0
    assert _count(client, Attachment, or_(Attachment.owner_id == old_id, Attachment.recipient_id == old_id)) == 0
    assert _count(client, GroupMember, GroupMember.user_id == old_id) == 0
    assert _count(client, Group, Group.created_by == old_id) == 0
    assert _count(client, Device, Device.user_id == old_id) == 0
    assert _count(client, Envelope, Envelope.device_id == old_id) == 0
    assert not _blob_exists(att) and not _blob_exists(avatar)
    assert friend_id not in [c["id"] for c in client.get("/api/contacts", headers=new).json()]
    # audited, and the token is spent
    async def audit_rows(s):
        return list((await s.execute(select(AdminAudit).where(AdminAudit.action == "recover", AdminAudit.user_id == old_id))).scalars())

    audit = _db(client, audit_rows)
    assert len(audit) == 1 and audit[0].actor == "recovery" and new_id in (audit[0].reason or "")
    assert _row(client, out["recover"]["token"]).used_at is not None


def test_the_document_is_free_for_nobody_else_afterwards(client, fake):
    """The new account holds the fingerprint once it is verified, so a third person still cannot use the card."""
    old, new, out = _offer(client, fake, "+917320000034", "+917320000035")
    assert _recover(client, new, out["recover"]["token"]).status_code == 200
    third = _enrolled(client, fake, "+917320000036", "Zed Stranger", template=_vec(9299))
    fake.id = _id_result(doc_fingerprint=_fp("+917320000034"), name=NAME)
    assert _id(client, third).json()["reason"] == ID_TAKEN


# ---- the token -----------------------------------------------------------------------------------------------

def test_a_token_minted_for_one_account_cannot_delete_another(client, fake):
    old, new, out = _offer(client, fake, "+917320000041", "+917320000042")
    old_id = _me(client, old)["id"]
    token = out["recover"]["token"]
    assert jwt.decode(token, options={"verify_signature": False})["old"] == old_id
    # a third, unrelated person who got hold of the token
    other = _enrolled(client, fake, "+917320000043", "Nosy Person", template=_vec(9399))
    r = _recover(client, other, token)
    assert (r.status_code, r.json()["detail"]) == (400, INVALID), r.text
    assert _db(client, lambda s: s.get(User, old_id)) is not None
    # and a second recovery's token is no good for this one either
    old2, new2, out2 = _offer(client, fake, "+917320000044", "+917320000045", seed=9103)
    assert _recover(client, new, out2["recover"]["token"]).status_code == 400
    assert _recover(client, new2, token).status_code == 400
    assert _db(client, lambda s: s.get(User, old_id)) is not None
    assert _recover(client, new, token).status_code == 200  # a failed attempt by somebody else did not spend it


def test_a_token_works_once(client, fake):
    old, new, out = _offer(client, fake, "+917320000046", "+917320000047")
    old_id, token = _me(client, old)["id"], out["recover"]["token"]
    assert _recover(client, new, token).status_code == 200
    r = _recover(client, new, token)
    assert (r.status_code, r.json()["detail"]) == (400, INVALID)
    assert _count(client, AdminAudit, AdminAudit.action == "recover", AdminAudit.user_id == old_id) == 1


def test_a_token_dies_after_fifteen_minutes(client, fake):
    old, new, out = _offer(client, fake, "+917320000048", "+917320000049")
    old_id = _me(client, old)["id"]
    assert recover_mod.TOKEN_MINUTES == 15
    row = _row(client, out["recover"]["token"])
    stale = recover_mod.mint(row.id, _me(client, new)["id"], old_id,
                             jwt.decode(out["recover"]["token"], options={"verify_signature": False})["bind"], minutes=-1)
    r = _recover(client, new, stale)
    assert (r.status_code, r.json()["detail"]) == (400, INVALID)
    assert _db(client, lambda s: s.get(User, old_id)) is not None

    async def age(s):  # the row the server keeps expires too, whatever a token says
        (await s.get(RecoveryToken, row.id)).expires_at = _now() - timedelta(minutes=1)
        await s.commit()

    _db(client, age)
    assert _recover(client, new, out["recover"]["token"]).status_code == 400
    assert _db(client, lambda s: s.get(User, old_id)) is not None


def test_a_token_whose_face_no_longer_matches_is_refused(client, fake):
    """The face is checked again at the moment of deletion, not only when the token was handed out."""
    old, new, out = _offer(client, fake, "+917320000051", "+917320000052")
    old_id = _me(client, old)["id"]
    from app.verify.liveness import Liveness
    fake.face = Liveness("passed", None, 0.91, 0.8, template=_vec(9499))  # a different person enrols on the new phone
    assert _face(client, new).json()["status"] == "passed"
    r = _recover(client, new, out["recover"]["token"])
    assert (r.status_code, r.json()["detail"]) == (400, INVALID)
    assert _db(client, lambda s: s.get(User, old_id)) is not None
    assert _me(client, new)["id_verified"] is False


def test_a_token_dies_when_either_account_changes(client, fake):
    old, new, out = _offer(client, fake, "+917320000053", "+917320000054")
    old_id = _me(client, old)["id"]
    assert client.patch("/api/me", json={"dob": "1991-05-17"}, headers=old).status_code == 200
    r = _recover(client, new, out["recover"]["token"])
    assert (r.status_code, r.json()["detail"]) == (400, INVALID)
    assert _db(client, lambda s: s.get(User, old_id)) is not None
    # and the other way round: the new account changes its name after the offer
    old2, new2, out2 = _offer(client, fake, "+917320000055", "+917320000056", seed=9104)
    old2_id = _me(client, old2)["id"]
    assert client.patch("/api/me", json={"name": "Anna Someone Else"}, headers=new2).status_code == 200
    assert _recover(client, new2, out2["recover"]["token"]).status_code == 400
    assert _db(client, lambda s: s.get(User, old2_id)) is not None


def test_rubbish_tokens_and_auth_tokens_are_refused(client, fake):
    old, new, out = _offer(client, fake, "+917320000057", "+917320000058")
    bearer = token_of(new)
    for bad in ("", "x" * 40, out["recover"]["token"][:-3] + "aaa", bearer,
                jwt.encode({"typ": "hey-recover-v1", "jti": "0" * 32, "new": _me(client, new)["id"],
                            "old": _me(client, old)["id"], "bind": "0" * 64}, "another-secret-of-at-least-32-bytes!!", algorithm="HS256")):
        r = _recover(client, new, bad)
        assert r.status_code in (400, 422), (bad[:20], r.status_code)
    # and a recovery token is not an authentication token
    assert client.get("/api/me", headers={"Authorization": "Bearer " + out["recover"]["token"]}).status_code == 401
    assert _recover(client, new, out["recover"]["token"]).status_code == 200


def test_the_confirmation_has_to_be_typed(client, fake):
    old, new, out = _offer(client, fake, "+917320000059", "+917320000060")
    old_id = _me(client, old)["id"]
    for confirm in (None, "delete", "DELETE ", "yes", ""):
        assert _recover(client, new, out["recover"]["token"], confirm).status_code == 422, confirm
    assert _db(client, lambda s: s.get(User, old_id)) is not None
    assert _recover(client, new, out["recover"]["token"]).status_code == 200  # cancelling left both accounts alone


def test_nobody_without_a_token_can_recover(client, fake):
    """(a linked browser's token is refused too: tests/test_verify_api.py::test_phone_token_only covers every
    verification endpoint, /recover included)"""
    old, new, out = _offer(client, fake, "+917320000061", "+917320000062")
    assert client.post("/api/verify/recover", json={"token": out["recover"]["token"], "confirm": "DELETE"}).status_code == 401
    assert _me(client, old)["id_verified"] is True


def test_recovery_attempts_are_rate_limited(client, fake):
    from app.security import recover_limit

    old, new, out = _offer(client, fake, "+917320000063", "+917320000064")
    recover_limit.hits.clear()
    for _ in range(recover_limit.limit):
        assert _recover(client, new, "x" * 40).status_code == 400
    r = _recover(client, new, out["recover"]["token"])
    assert r.status_code == 429
    assert _me(client, new)["id_verified"] is False


def test_an_unconfirmed_recovery_expires_on_its_own(client, fake):
    """Nobody is left in a half-state: once the token is dead the check reads what it really is — the document
    belongs to another account."""
    old, new, out = _offer(client, fake, "+917320000065", "+917320000066")
    assert _state(client, new).id_status == "recover"
    assert _sweep(client, _now() + timedelta(minutes=14))["verify"]["recoveries"] == 0
    assert _sweep(client, _now() + timedelta(minutes=16))["verify"]["recoveries"] == 1
    st = _state(client, new)
    assert (st.id_status, st.id_reason, st.doc_fingerprint) == ("failed", ID_TAKEN, None)
    assert _recover(client, new, out["recover"]["token"]).status_code == 400
    assert client.get("/api/verify/status", headers=new).json()["id"] == "failed"


def test_the_operator_cannot_approve_a_recovery_in_the_meantime(client, fake):
    """Approving it would verify the new account while the old one still holds the document — two accounts, one ID."""
    from app.tools import verify as verify_tool
    import io

    old, new, out = _offer(client, fake, "+917320000067", "+917320000068")
    new_id = _me(client, new)["id"]
    buf = io.StringIO()
    assert client.portal.call(verify_tool.run, ["approve", new_id], buf, False) == 1
    assert "confirm" in buf.getvalue().lower() or "recover" in buf.getvalue().lower()
    assert _state(client, new).id_status == "recover" and _me(client, new)["id_verified"] is False


def test_nothing_of_the_old_account_is_named_in_the_new_accounts_row(client, fake):
    """The pending row says a confirmation is waiting, not whose number it is waiting on."""
    old, new, out = _offer(client, fake, "+917320000069", "+917320000070")
    st = _state(client, new)
    row = {c.name: getattr(st, c.name) for c in VerifyState.__table__.columns}
    assert "+91" not in str(row) and "0069" not in str(row)


# ---- upgrade of an existing database -------------------------------------------------------------------------

def test_an_existing_database_gains_the_recovery_table(tmp_path):
    """7.3 adds one table and no column: an older database gets it from create_all at start-up."""
    import asyncio

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import db
    from app.db import Base

    async def run():
        eng = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/old73.db")
        async with eng.begin() as conn:
            await conn.execute(text("CREATE TABLE users (id VARCHAR(32) PRIMARY KEY, name VARCHAR(80))"))
            await conn.execute(text("INSERT INTO users (id, name) VALUES ('u1', 'Old Person')"))
            await conn.run_sync(Base.metadata.create_all)
            await db.add_missing_columns(conn)
            tables = {r[0] for r in (await conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))).all()}
            cols = {r[1] for r in (await conn.execute(text("PRAGMA table_info(recovery_tokens)"))).all()}
            kept = (await conn.execute(text("SELECT name FROM users"))).one()
        await eng.dispose()
        return tables, cols, kept

    tables, cols, kept = asyncio.run(run())
    assert "recovery_tokens" in tables
    assert cols == {"id", "user_id", "old_user_id", "created_at", "expires_at", "used_at"}
    assert tuple(kept) == ("Old Person",)


def test_the_privacy_page_explains_identity_recovery(client):
    """Deleting somebody's account on a face match is exactly the kind of thing the privacy page has to say out
    loud (app/routers/legal.py)."""
    t = " ".join(client.get("/legal/privacy").text.split())
    for needle in ("If the document is already on another account", "most of the digits hidden",
                   "Nothing happens unless you type DELETE", "deleted for good",
                   "expires after 15 minutes", "nothing about that account"):
        assert needle in t, needle


def test_the_review_site_shows_a_pending_recovery_but_will_not_approve_it(client, fake):
    """7.3 D: approving it would verify this account while the OLD one still holds the document. The case page
    opens (the operator should be able to see what is going on), the two actions refuse."""
    from test_verify_72_admin import HASH, _case, _csrf, _get, _post
    from app.config import settings
    from app.routers import admin

    old, new, out = _offer(client, fake, "+917320000071", "+917320000072")
    new_id, old_id = _me(client, new)["id"], _me(client, old)["id"]
    was, settings.admin_password_hash = settings.admin_password_hash, HASH
    try:
        admin.login_limit.hits.clear()
        client.cookies.clear()
        page = _get(client, "/admin/login")
        assert client.post("/admin/login", data={"password": "operator-test-password", "csrf": _csrf(page.text)},
                           follow_redirects=False).status_code == 303
        html = _case(client, new_id)
        assert "recover" in html
        r = _post(client, f"/admin/case/{new_id}/approve", {}, _csrf(html))
        assert r.status_code == 409 and "identity recovery" in r.text
    finally:
        settings.admin_password_hash = was
        client.cookies.clear()
    assert _state(client, new).id_status == "recover" and _me(client, new)["id_verified"] is False
    assert _db(client, lambda s: s.get(User, old_id)) is not None
    assert _recover(client, new, out["recover"]["token"]).status_code == 200  # the person can still confirm


def test_recovery_needs_a_stronger_face_than_an_ordinary_id_check():
    """Recovery DELETES an account, so it must not fire on a vaguely similar face.

    The owner chose a stricter bar for this one comparison (11 Dec 2026). LFW: same-person scores
    average 0.67, so genuine owners still clear 0.55; a stolen card with a lookalike no longer does.
    """
    from app.verify import face as face_mod
    from app.routers import verify as verify_router

    assert verify_router.RECOVER_FACE > face_mod.MATCH_ID
    assert verify_router.RECOVER_FACE == 0.55
