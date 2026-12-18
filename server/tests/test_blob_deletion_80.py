"""H2 (docs/SECURITY-AUDIT.md): deleting an account must not leave encrypted blobs on disk forever.

`/legal/delete-account` tells people deletion "immediately and permanently removes your account, profile, …", and
Google Play requires that page. Two things made it quietly untrue:

  1. `delete_blobs` was a bare loop. `unlink(missing_ok=True)` forgives a missing file and nothing else, so one
     `OSError` on one blob aborted the loop and left every remaining blob on disk. The owner deploys on Windows,
     where a concurrent `FileResponse` serving that very attachment makes `unlink` raise — so this is the likely
     case, not the exotic one.
  2. It runs AFTER the commit. The rows are already gone, so nothing could ever find those files again: there was
     no orphan reconciliation anywhere in the server.

The fix is both halves: one failure may not stop the others, and a sweeper pass collects whatever was left behind.
"""

from datetime import timedelta

from test_two_phones import JPG, sign_in

from app.config import settings
from app.db import SessionLocal, utcnow


def _me_id(client, h):
    return client.get("/api/me", headers=h).json()["id"]


def _blobs_on_disk() -> set[str]:
    return {p.name for p in settings.attachments_dir.iterdir() if p.is_file()}


def _db(client, fn):
    async def run():
        async with SessionLocal() as s:
            return await fn(s)

    return client.portal.call(run)


# ---- 1. one unlink failure may not strand the rest ---------------------------------------------------

def test_one_locked_file_does_not_strand_every_other_blob(client, monkeypatch):
    """The Windows case: the second blob cannot be unlinked, so the third and fourth used to survive untouched."""
    from app import lifecycle
    from app.routers import attachments as att_mod

    seen: list[str] = []
    real = att_mod.delete_blob

    def flaky(att_id: str):
        seen.append(att_id)
        if len(seen) == 2:
            raise PermissionError(32, "The process cannot access the file because it is being used by another process")
        return real(att_id)

    monkeypatch.setattr(att_mod, "delete_blob", flaky)
    monkeypatch.setattr(lifecycle, "delete_blob", flaky, raising=False)

    failed = lifecycle.delete_blobs(["a1", "a2", "a3", "a4"])
    assert seen == ["a1", "a2", "a3", "a4"], f"the loop stopped at the failure instead of carrying on: {seen}"
    assert list(failed) == ["a2"], f"the caller is not told which blob was left behind: {failed}"


def test_deleting_an_account_removes_its_files_from_disk(client):
    """The ordinary path, end to end: upload, send, delete the account, nothing of theirs left in the folder."""
    a = sign_in(client, "+916300000001", "Del Eter", "deleter80")
    b = sign_in(client, "+916300000002", "Kee Per", "keeper80")
    client.post("/api/requests", json={"to": _me_id(client, b)}, headers=a)
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    client.post(f"/api/requests/{rid}/accept", headers=b)
    client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=a)
    up = client.post("/api/attachments", files={"file": ("f.bin", b"encrypted-blob-bytes", "application/octet-stream")},
                     data={"to": _me_id(client, b), "kind": "file"}, headers=a)
    assert up.status_code == 201, up.text
    att_id = up.json()["id"]
    assert att_id in _blobs_on_disk()

    assert client.request("DELETE", "/api/me", json={"confirm": "DELETE"}, headers=a).status_code == 200
    assert att_id not in _blobs_on_disk(), "the uploaded blob outlived the account that owned it"


# ---- 2. reconciliation: whatever was left behind is collected later -----------------------------------

def test_the_sweeper_collects_blobs_with_no_attachment_row(client):
    """The second half of the fix. A blob whose row is gone can never be found by id again, so the only way back
    is to walk the folder. Proven by planting one, exactly as a failed unlink would leave it."""
    from app.lifecycle import purge_orphan_blobs

    orphan = settings.attachments_dir / ("0" * 32)
    orphan.write_bytes(b"stranded-after-a-failed-unlink")
    # Older than the grace period: a blob written seconds ago may belong to an upload still in flight.
    old = (utcnow() - timedelta(days=1)).timestamp()
    import os

    os.utime(orphan, (old, old))
    assert orphan.name in _blobs_on_disk()

    removed = _db(client, lambda s: purge_orphan_blobs(s, utcnow()))
    # >= 1, not == 1: in a full run an earlier test may have left a genuine orphan of its own for this pass to find.
    assert removed >= 1, f"the orphan was not collected: {removed}"
    assert orphan.name not in _blobs_on_disk()


def test_the_sweeper_never_touches_a_blob_that_still_has_a_row(client):
    """The dangerous failure mode of a folder-walking cleaner is deleting live data."""
    from app.lifecycle import purge_orphan_blobs

    a = sign_in(client, "+916300000003", "Live Blob", "liveblob80")
    b = sign_in(client, "+916300000004", "Live Peer", "livepeer80")
    client.post("/api/requests", json={"to": _me_id(client, b)}, headers=a)
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    client.post(f"/api/requests/{rid}/accept", headers=b)
    up = client.post("/api/attachments", files={"file": ("f.bin", b"still-referenced", "application/octet-stream")},
                     data={"to": _me_id(client, b), "kind": "file"}, headers=a)
    att_id = up.json()["id"]
    import os

    path = settings.attachments_dir / att_id
    old = (utcnow() - timedelta(days=1)).timestamp()
    os.utime(path, (old, old))  # old enough to be considered, but it has a row

    _db(client, lambda s: purge_orphan_blobs(s, utcnow()))
    assert att_id in _blobs_on_disk(), "the sweeper deleted a blob that an attachment row still points at"
    assert client.get(f"/api/attachments/{att_id}", headers=a).status_code == 200


def test_a_blob_from_an_upload_still_in_flight_is_left_alone(client):
    """An upload writes the file after flushing the row but before the commit, so a brand-new file with no visible
    row is normal. Deleting it would corrupt a live upload; the grace period is what prevents that."""
    from app.lifecycle import purge_orphan_blobs

    fresh = settings.attachments_dir / ("1" * 32)
    fresh.write_bytes(b"being-uploaded-right-now")
    try:
        removed = _db(client, lambda s: purge_orphan_blobs(s, utcnow()))
        assert fresh.name in _blobs_on_disk(), "a blob written seconds ago was collected as an orphan"
        assert removed == 0
    finally:
        fresh.unlink(missing_ok=True)  # never leave a planted file for later tests, pass or fail


def test_a_sweep_reports_what_it_collected(client):
    """The owner runs this alone at night: the pass has to show up in the sweep stats, not just happen."""
    from app.lifecycle import sweep_once

    stats = client.portal.call(sweep_once, utcnow())
    assert "orphan_blobs" in stats, f"the sweeper does not report orphan blob collection: {sorted(stats)}"


# ---- 3. the same treatment for the encrypted review images -------------------------------------------

def test_deleting_a_review_image_survives_a_locked_file(client, monkeypatch):
    """`store.delete_review` had the same bare unlink. These are photographs of government ID."""
    from app.verify import store

    name = "deadbeefdeadbeefdeadbeefdeadbeef"
    settings.verify_dir.mkdir(parents=True, exist_ok=True)
    planted = settings.verify_dir / f"{name}.bin"
    planted.write_bytes(b"sealed")

    def boom(self, missing_ok=False):
        raise PermissionError(32, "locked")

    try:
        monkeypatch.setattr("pathlib.Path.unlink", boom)
        assert store.delete_review(name) is False, "a failed delete must be reported, not swallowed"
    finally:
        # The point of the test is that the file SURVIVES the failed delete — so it has to be removed here, or the
        # review folder is left non-empty for every later test that checks nothing was kept (test_verify_api.py).
        monkeypatch.undo()
        planted.unlink(missing_ok=True)
    assert store.delete_review(name) is True  # and once the lock is gone, it works
