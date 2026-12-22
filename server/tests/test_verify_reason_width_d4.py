"""Day 4: every ID reason the server can store must fit verify_state.id_reason (PostgreSQL enforces the length;
SQLite does not, which is how a VARCHAR(80) column met ~105-character reasons and failed only on PostgreSQL)."""
from app import models
from app.verify import decide


def test_every_reason_fits_the_column():
    width = models.VerifyState.__table__.c.id_reason.type.length
    reasons = {k: v for k, v in vars(decide).items() if isinstance(v, str) and (k.endswith("_REASON") or k.endswith("_MISMATCH") or k in {"ID_TAKEN"})}
    assert reasons, "no reason constants found"
    too_long = {k: len(v) for k, v in reasons.items() if len(v) > width}
    assert not too_long, f"reasons longer than verify_state.id_reason ({width}): {too_long}"
