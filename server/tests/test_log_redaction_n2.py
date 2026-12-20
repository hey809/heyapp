"""N2-W4 (docs/SECURITY-AUDIT.md, Wave 3 check): the log redaction covers every logger and the traceback.

Python applies a LOGGER's filters only to records made on that exact logger, so the first version (filters on
`uvicorn*` and `hey`) let `hey.auth`, `hey.errors` and every other child through, and it only rewrote getMessage(),
not exception text. The filter now sits on the HANDLERS (root and uvicorn's), which see every propagated record,
and redacts the traceback text too, plus the first-frame and subprotocol forms of the token."""

import io
import logging

from app.errors import install_log_redaction

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.c2lnbmF0dXJl"


def _capture():
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    h.setFormatter(logging.Formatter("%(name)s %(message)s"))
    root = logging.getLogger()
    root.addHandler(h)
    install_log_redaction()
    return buf, h


def test_a_child_logger_is_redacted():
    buf, h = _capture()
    try:
        logging.getLogger("hey.auth.sub").warning("opened /api/ws?token=%s from %s", JWT, "203.0.113.4")
    finally:
        logging.getLogger().removeHandler(h)
    out = buf.getvalue()
    assert JWT not in out and "token=[redacted]" in out and "203.0.113.4" in out


def test_a_traceback_is_redacted():
    buf, h = _capture()
    try:
        try:
            raise ValueError(f"bad url /api/ws?token={JWT} and frame {{\"type\": \"auth\", \"token\": \"{JWT}\"}}")
        except ValueError:
            logging.getLogger("hey.errors").exception("unexpected")
    finally:
        logging.getLogger().removeHandler(h)
    out = buf.getvalue()
    assert "Traceback" in out and "ValueError" in out
    assert JWT not in out, out


def test_the_first_frame_and_subprotocol_forms_are_redacted():
    buf, h = _capture()
    try:
        log = logging.getLogger("some.library")
        log.warning('frame {"type": "auth", "token": "%s"}', JWT)
        log.warning("offered ['hey.v1', 'hey.token.%s']", JWT)
        log.warning("dict %s", {"token": JWT})
    finally:
        logging.getLogger().removeHandler(h)
    out = buf.getvalue()
    assert JWT not in out, out
    assert out.count("[redacted]") == 3
