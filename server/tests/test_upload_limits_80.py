"""Uploads: a rate per account, a storage quota per account, and abandoned uploads cleared away.

Before 8.0, POST /api/attachments (and the group version) had no limit at all except 60 MB per file. "Message
yourself" is always allowed, so ONE signed-in account could upload 60 MB blobs to itself without end and never send
a message with any of them: nothing ever removed an upload that was not sent. That is a full disk — an outage for
everyone — for the price of a phone number.

Each limit answers with one sentence the app can show (429 for "too fast", 413 for "too much").
"""

from datetime import timedelta

import pytest
from test_privacy_61 import _connect, _me_id
from test_two_phones import sign_in

from app.config import settings
from app.db import SessionLocal, utcnow
from app.routers import attachments as att_mod


def _up(client, h, to, data=b"x" * 10):
    return client.post("/api/attachments", files={"file": ("f.bin", data, "application/octet-stream")},
                       data={"to": to, "kind": "file"}, headers=h)


def _sentence(r):
    d = r.json().get("detail")
    assert isinstance(d, str) and d.strip(), r.text
    return d


@pytest.fixture
def me(client):
    h = sign_in(client, f"+91930000{_me.counter:04d}", f"Up Loader{_me.counter}", f"uploader{_me.counter}x80")
    _me.counter += 1
    return h, _me_id(client, h)


class _me:
    counter = 1


def test_uploading_too_fast_is_refused_with_a_sentence(client, me, monkeypatch):
    monkeypatch.setattr(att_mod.upload_limit, "limit", 3)
    h, uid = me
    codes = [_up(client, h, uid).status_code for _ in range(5)]
    assert codes == [201, 201, 201, 429, 429], codes
    r = _up(client, h, uid)
    assert "files" in _sentence(r).lower()


def test_files_uploaded_and_never_sent_have_a_ceiling(client, me, monkeypatch):
    """The disk-filling case: upload, never send. Counted per account, released once a file is sent."""
    monkeypatch.setattr(settings, "max_pending_upload_bytes", 25)
    h, uid = me
    assert _up(client, h, uid, b"a" * 10).status_code == 201
    assert _up(client, h, uid, b"b" * 10).status_code == 201
    r = _up(client, h, uid, b"c" * 10)  # 30 > 25 waiting to be sent
    assert r.status_code == 413, r.text
    assert "sent" in _sentence(r).lower()


def test_an_account_has_a_storage_quota(client, me, monkeypatch):
    monkeypatch.setattr(settings, "max_account_storage_bytes", 25)
    h, uid = me
    assert _up(client, h, uid, b"a" * 20).status_code == 201
    r = _up(client, h, uid, b"b" * 10)
    assert r.status_code == 413, r.text
    _sentence(r)


def test_a_deleted_file_frees_its_space(client, monkeypatch):
    """Otherwise the quota is a slow, permanent lock-out: the only way to free space is deleting what you sent."""
    from e2ee_helpers import send

    monkeypatch.setattr(settings, "max_account_storage_bytes", 25)
    a = sign_in(client, "+919310000001", "Quo Ta", "quota80x")
    b = sign_in(client, "+919310000002", "Quo Tb", "quotb80x")
    _connect(client, a, b)
    b_id = _me_id(client, b)
    att = _up(client, a, b_id, b"a" * 20).json()["id"]
    msg = send(client, a, b_id, kind="file", attachment_id=att)
    assert msg.status_code == 201, msg.text
    assert _up(client, a, b_id, b"b" * 10).status_code == 413
    assert client.delete(f"/api/messages/{msg.json()['id']}", headers=a).status_code == 200
    assert _up(client, a, b_id, b"b" * 10).status_code == 201


def test_another_account_is_not_affected(client, monkeypatch):
    monkeypatch.setattr(att_mod.upload_limit, "limit", 1)
    a = sign_in(client, "+919310000003", "Rate One", "rateone80x")
    b = sign_in(client, "+919310000004", "Rate Two", "ratetwo80x")
    assert _up(client, a, _me_id(client, a)).status_code == 201
    assert _up(client, a, _me_id(client, a)).status_code == 429
    assert _up(client, b, _me_id(client, b)).status_code == 201


def test_group_uploads_have_the_same_limits(client, monkeypatch):
    monkeypatch.setattr(settings, "max_pending_upload_bytes", 15)
    a = sign_in(client, "+919310000005", "Grp Up", "grpup80x")
    b = sign_in(client, "+919310000006", "Grp Peer", "grppeer80x")
    _connect(client, a, b)
    g = client.post("/api/groups", json={"name": "Uploads", "members": [_me_id(client, b)]}, headers=a).json()

    def gup(data):
        return client.post(f"/api/groups/{g['id']}/attachments", files={"file": ("f.bin", data, "application/octet-stream")},
                           headers=a)

    assert gup(b"a" * 10).status_code == 201
    r = gup(b"b" * 10)
    assert r.status_code == 413, r.text
    _sentence(r)


def test_uploads_abandoned_for_a_day_are_cleared(client, me):
    """An app that crashed between upload and send leaves a file nobody will ever send. The sweeper removes it —
    row and bytes — after a day, and leaves a fresh one alone."""
    from sqlalchemy import update

    from app.lifecycle import sweep_once
    from app.models import Attachment

    h, uid = me
    old = _up(client, h, uid).json()["id"]
    fresh = _up(client, h, uid).json()["id"]

    async def age():
        async with SessionLocal() as s:
            await s.execute(update(Attachment).where(Attachment.id == old).values(created_at=utcnow() - timedelta(days=2)))
            await s.commit()

    client.portal.call(age)
    stats = client.portal.call(sweep_once, utcnow())
    assert stats.get("unsent_uploads", 0) >= 1, stats

    async def rows():
        async with SessionLocal() as s:
            return {a for a in (old, fresh) if await s.get(Attachment, a)}

    assert client.portal.call(rows) == {fresh}
    assert not (settings.attachments_dir / old).exists()
    assert (settings.attachments_dir / fresh).exists()
