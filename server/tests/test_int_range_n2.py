"""Night 2 QA: a number a client sends that no database column can hold is the client's mistake, not a 500.

Every integer column is `Integer` — 64-bit in SQLite, but int4 (max 2 147 483 647) in PostgreSQL. FastAPI accepts
any size of integer in a path, a query, a form or a JSON body, so before this a message id like
99999999999999999999 reached the database: SQLite raised `OverflowError` (a bare 500), and PostgreSQL's driver
raised an error the server answers as "can't reach its database" (503) — wrong on both, and a 503 makes the apps
retry. A value between 2^31 and 2^63 failed only on PostgreSQL, which the laptop never shows.

Worst of all, POST /api/reports looked up each disclosed message id, so one odd id in a report lost the whole report
— a person reporting abuse got "Something went wrong" and nothing reached the operator.

Each test uses `prod_client` (exceptions become responses, as in production) and expects a 4xx with a sentence.
"""

import pytest
from e2ee_helpers import DeviceKeys, envelopes_from_bundles, my_device_id
from test_errors_80 import _sentence, prod_client  # noqa: F401  (fixture)
from test_two_phones import sign_in

HUGE = "99999999999999999999999"  # more than 64 bits: SQLite cannot bind it
OVER_INT4 = str(2**31)  # fits SQLite, not a PostgreSQL integer column


def _me(client, h):
    return client.get("/api/me", headers=h).json()["id"]


def _connect(client, a, b):
    client.post("/api/requests", json={"to": _me(client, b)}, headers=a)
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    assert client.post(f"/api/requests/{rid}/accept", headers=b).status_code == 200


@pytest.fixture(scope="module")
def pair(client):
    a = sign_in(client, "+919330000001", "Range Alpha", "rangealpha")
    b = sign_in(client, "+919330000002", "Range Beta", "rangebeta")
    _connect(client, a, b)
    g = client.post("/api/groups", json={"name": "Ranges", "members": [_me(client, b)]}, headers=a).json()
    return a, b, g["id"]


def _client_error(r):
    assert 400 <= r.status_code < 500, f"{r.status_code}: {r.text}"
    _sentence(r)


@pytest.mark.parametrize("value", [HUGE, OVER_INT4])
@pytest.mark.parametrize("method,path", [
    ("POST", "/api/messages/{n}/opened"),
    ("POST", "/api/messages/{n}/flag"),
    ("DELETE", "/api/messages/{n}"),
    ("POST", "/api/messages/{n}/send-now"),
    ("POST", "/api/messages/{n}/pin"),
    ("DELETE", "/api/messages/{n}/pin"),
    ("DELETE", "/api/groups/{g}/messages/{n}"),
    ("POST", "/api/groups/{g}/messages/{n}/send-now"),
    ("POST", "/api/groups/{g}/messages/{n}/pin"),
    ("DELETE", "/api/groups/{g}/messages/{n}/pin"),
])
def test_a_message_id_too_big_for_the_database_is_a_client_error(client, prod_client, pair, method, path, value):  # noqa: F811
    a, _, gid = pair
    r = prod_client.request(method, path.format(n=value, g=gid), headers=a, json={"reason": "camera"})
    _client_error(r)


@pytest.mark.parametrize("value", [HUGE, OVER_INT4])
def test_paging_and_read_marks_with_a_huge_id_are_client_errors(client, prod_client, pair, value):  # noqa: F811
    a, b, gid = pair
    b_id = _me(client, b)
    _client_error(prod_client.get(f"/api/messages/{b_id}?before={value}", headers=a))
    _client_error(prod_client.get(f"/api/groups/{gid}/messages?before={value}", headers=a))
    _client_error(prod_client.post("/api/messages/read", json={"with_user": b_id, "up_to": int(value)}, headers=a))
    _client_error(prod_client.post(f"/api/groups/{gid}/read?up_to={value}", headers=a))


@pytest.mark.parametrize("value", [int(HUGE), 2**31])
def test_a_prekey_id_too_big_for_the_database_is_a_client_error(client, prod_client, value):  # noqa: F811
    h = sign_in(client, "+919330000003", "Range Gamma", "rangegamma", register=False)
    me_id = _me(client, h)
    keys = DeviceKeys(spk_id=1)
    body = {"kind": "phone", "name": "Pixel", **keys.public(), "cert": keys.self_cert(me_id)}
    body["spk_id"] = value
    _client_error(prod_client.post("/api/keys/device", json=body, headers=h))


@pytest.mark.parametrize("value", [int(HUGE), 2**31])
def test_an_envelope_with_a_huge_prekey_id_is_a_client_error(client, prod_client, pair, value):  # noqa: F811
    a, b, _ = pair
    b_id = _me(client, b)
    me = _me(client, a)
    bundles = [client.get(f"/api/keys/{uid}", headers=a).json() for uid in {b_id, me}]
    envs = envelopes_from_bundles(bundles, my_device_id(client, a))
    envs[0]["spk"] = value
    _client_error(prod_client.post("/api/messages", json={"to": b_id, "kind": "text", "envelopes": envs}, headers=a))


@pytest.mark.parametrize("value", [HUGE, OVER_INT4])
def test_an_upload_with_a_huge_duration_is_a_client_error(client, prod_client, pair, value):  # noqa: F811
    a, b, gid = pair
    r = prod_client.post("/api/attachments", data={"to": _me(client, b), "kind": "audio", "duration_ms": value},
                         files={"file": ("a.bin", b"sealed", "application/octet-stream")}, headers=a)
    _client_error(r)
    r = prod_client.post(f"/api/groups/{gid}/attachments?kind=audio&duration_ms={value}",
                         files={"file": ("a.bin", b"sealed", "application/octet-stream")}, headers=a)
    _client_error(r)


@pytest.mark.parametrize("bad_id", [int(HUGE), HUGE, 2**31, -5])
def test_a_report_with_an_impossible_message_id_is_still_filed(client, prod_client, pair, bad_id):  # noqa: F811
    """The id is the reporter's device's claim; the server only checks it. An id that can't exist is `not_found`,
    and the report itself — the part that matters — is recorded."""
    a, b, _ = pair
    r = prod_client.post("/api/reports", json={"user_id": _me(client, b), "reason": "harassment",
                                               "messages": [{"id": bad_id, "kind": "text", "text": "abuse"}]}, headers=a)
    assert r.status_code == 201, r.text

    import json

    from app.db import SessionLocal
    from app.models import Report

    async def check():
        async with SessionLocal() as s:
            row = await s.get(Report, r.json()["id"])
            return json.loads(row.messages)

    msgs = client.portal.call(check)
    assert msgs[0]["server_check"] == "not_found"


def test_filing_a_report_leaves_an_operator_line_in_the_log(client, pair, caplog):
    """The terms promise review within 24 hours, so a new report must reach the operator's eyes without anyone
    polling `python -m app.tools.reports list`. One WARNING line per report on logger hey.reports, with the report
    id and reason — and nothing a reporter disclosed (no note, no message text, no phone number)."""
    import logging

    a, b, _ = pair
    caplog.set_level(logging.INFO, logger="hey.reports")
    r = client.post("/api/reports", json={"user_id": _me(client, b), "reason": "spam", "note": "secret-note-xyz",
                                          "messages": [{"id": 1, "text": "secret-text-xyz"}]}, headers=a)
    assert r.status_code == 201, r.text
    lines = [rec for rec in caplog.records if rec.name == "hey.reports"]
    assert lines and lines[-1].levelno >= logging.WARNING, [x.getMessage() for x in caplog.records]
    msg = lines[-1].getMessage()
    assert r.json()["id"] in msg and "spam" in msg
    assert "secret-note-xyz" not in msg and "secret-text-xyz" not in msg and "+9193" not in msg
