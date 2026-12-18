"""8.0 — `python -m app.tools.account`, the operator's way to honour a deletion request from someone who can no
longer open the app.

/legal/delete-account tells people they may write in and have the account deleted within 30 days. Until now the
only deletion path was DELETE /api/me, which needs the account holder's own token, so that promise could not be
kept. This tool runs the SAME code (app/account.py delete_account) and writes an audit row saying who ran it, when
and why.
"""

import io

import pytest
from test_appstore_52 import TOKEN_B, _count
from test_features_51 import _blob_exists, _connect, _db, _me, _upload, send
from test_two_phones import JPG, sign_in

from app.models import AdminAudit, Attachment, Connection, Device, Envelope, Message, Report, User, VerifyState


def _cli(client, *argv):
    from app.tools.account import run

    out = io.StringIO()
    code = client.portal.call(run, list(argv), out, False)
    return code, out.getvalue()


def _audit(client, user_id):
    from sqlalchemy import select

    async def run(s):
        return list((await s.execute(select(AdminAudit).where(AdminAudit.user_id == user_id))).scalars())

    return _db(client, run)


# ---- find ------------------------------------------------------------------------------------------------------

def test_find_shows_the_account_and_what_would_go(client):
    a = sign_in(client, "+918200000001", "Asha Leaving", "ashaleaving80")
    b = sign_in(client, "+918200000002", "Bikram Stays", "bikramstays80")
    a_id, b_id = _me(client, a), _me(client, b)
    _connect(client, a, b)
    send(client, a, b_id)
    code, out = _cli(client, "find", "+918200000001")
    assert code == 0, out
    assert a_id in out and "Asha Leaving" in out and "@ashaleaving80" in out and "+918200000001" in out
    assert "1 message" in out or "messages" in out
    assert "connection" in out.lower() and "device" in out.lower()


def test_find_normalises_the_number_people_write_in_an_email(client):
    sign_in(client, "+918200000003", "Chandni Spaces", "chandnispaces80")
    for written in ("+91 82000 00003", "+91-8200000003", "918200000003"):
        code, out = _cli(client, "find", written)
        assert code == 0, (written, out)
        assert "Chandni Spaces" in out


def test_find_on_an_unknown_number_says_so(client):
    code, out = _cli(client, "find", "+918209999999")
    assert code == 1
    assert "No Hey account" in out and "918209999999" in out


# ---- delete ----------------------------------------------------------------------------------------------------

def test_delete_without_yes_changes_nothing(client):
    a = sign_in(client, "+918200000011", "Devi Safe", "devisafe80")
    a_id = _me(client, a)
    code, out = _cli(client, "delete", "+918200000011", "--reason", "asked by email")
    assert code == 2, out
    assert "--yes" in out
    assert _db(client, lambda s: s.get(User, a_id)) is not None
    assert _audit(client, a_id) == []


def test_delete_needs_a_reason_for_the_audit_trail(capsys):
    """A deletion with no reason would leave an audit row that explains nothing, so argparse refuses outright.
    Driven through the parser rather than `run`, because argparse exits the process on a usage error."""
    from app.tools.account import parser

    assert parser().parse_args(["delete", "+918200000012", "--yes", "--reason", "ok"]).reason == "ok"
    with pytest.raises(SystemExit):
        parser().parse_args(["delete", "+918200000012", "--yes"])
    assert "--reason" in capsys.readouterr().err


def test_delete_removes_everything_the_self_serve_path_does(client):
    a = sign_in(client, "+918200000021", "Farida Gone", "faridagone80")
    b = sign_in(client, "+918200000022", "Gopal Stays", "gopalstays80")
    c = sign_in(client, "+918200000023", "Hema Reports", "hemareports80")
    a_id, b_id, c_id = _me(client, a), _me(client, b), _me(client, c)
    _connect(client, a, b)
    client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=a)
    avatar_id = _db(client, lambda s: s.get(User, a_id)).avatar_id
    assert avatar_id and _blob_exists(avatar_id)
    att = _upload(client, a, b_id)
    assert send(client, a, b_id, kind="file", attachment_id=att).status_code == 201
    assert send(client, b, a_id).status_code == 201
    client.post("/api/push/register", json={"platform": "ios", "token": TOKEN_B}, headers=a)
    # verification data, as if they had verified
    async def add_verify(s):
        s.add(VerifyState(user_id=a_id, face_status="passed", id_status="verified", face_template="sealed"))
        await s.commit()

    _db(client, add_verify)
    # a report about them, and one they filed
    about_a = client.post("/api/reports", json={"user_id": a_id, "reason": "spam", "note": "x"}, headers=c).json()["id"]
    by_a = client.post("/api/reports", json={"user_id": c_id, "reason": "spam", "note": "y"}, headers=a).json()["id"]

    code, out = _cli(client, "delete", "+918200000021", "--yes", "--reason", "emailed us, phone lost")
    assert code == 0, out
    assert "Deleted" in out and a_id in out

    assert _db(client, lambda s: s.get(User, a_id)) is None
    assert _count(client, Message, Message.sender_id == a_id) == 0
    assert _count(client, Message, Message.recipient_id == a_id) == 0
    assert _count(client, Connection, Connection.user_low == a_id) + _count(client, Connection, Connection.user_high == a_id) == 0
    assert _count(client, Device, Device.user_id == a_id) == 0
    assert _count(client, Envelope, Envelope.device_id == a_id) == 0
    assert _count(client, Attachment, Attachment.owner_id == a_id) == 0
    assert _count(client, VerifyState, VerifyState.user_id == a_id) == 0
    assert not _blob_exists(avatar_id)
    # the other account is untouched
    assert _db(client, lambda s: s.get(User, b_id)) is not None
    # reports follow the same rule as DELETE /api/me
    assert _db(client, lambda s: s.get(Report, about_a)) is not None
    assert _db(client, lambda s: s.get(Report, by_a)).reporter_id is None
    # and the number is free again
    again = sign_in(client, "+918200000021", verify_all=False)
    assert _me(client, again) != a_id


def test_delete_writes_an_audit_row_saying_who_when_and_why(client):
    a = sign_in(client, "+918200000031", "Imran Audit", "imranaudit80")
    a_id = _me(client, a)
    code, out = _cli(client, "delete", "+918200000031", "--yes", "--reason", "deletion request by email 2026-12-16")
    assert code == 0, out
    [row] = _audit(client, a_id)
    assert row.action == "delete"
    assert row.user_id == a_id
    assert row.reason == "deletion request by email 2026-12-16"
    assert row.actor.startswith("cli:")
    assert row.at is not None
    # it outlives the account, which is the point of an audit trail
    assert _db(client, lambda s: s.get(User, a_id)) is None


def test_the_audit_row_holds_no_phone_number_or_name(client):
    a = sign_in(client, "+918200000032", "Jyoti Private", "jyotiprivate80")
    a_id = _me(client, a)
    _cli(client, "delete", "+918200000032", "--yes", "--reason", "requested")
    [row] = _audit(client, a_id)
    blob = f"{row.actor}|{row.action}|{row.reason}|{row.user_id}"
    assert "918200000032" not in blob and "Jyoti" not in blob


def test_a_long_reason_is_cut_to_fit_the_column(client):
    a = sign_in(client, "+918200000033", "Kabir Long", "kabirlong80")
    a_id = _me(client, a)
    assert _cli(client, "delete", "+918200000033", "--yes", "--reason", "r" * 400)[0] == 0
    [row] = _audit(client, a_id)
    assert len(row.reason) <= 200


def test_deleting_an_unknown_number_is_a_clean_failure(client):
    code, out = _cli(client, "delete", "+918209999998", "--yes", "--reason", "nothing there")
    assert code == 1
    assert "No Hey account" in out
    assert _audit(client, None) == []
