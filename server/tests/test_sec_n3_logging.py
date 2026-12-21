"""Night 3 (SEC1, lead's pass 2): log redaction must not break uvicorn's access-log formatter.

`RedactSecrets` replaced a redacted record's `args` with `()`. uvicorn's AccessFormatter unpacks exactly five args, so
every redacted access line — `GET /api/devices/link/<id>`, which Hey for web polls every 2 s — raised ValueError and
printed a 100-line "--- Logging error ---" instead of the line. Nothing leaked; the access log simply lost those lines."""

import io
import logging

from uvicorn.logging import AccessFormatter

from app.errors import RedactSecrets


def _emit(logger_name, msg, args):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(AccessFormatter('%(client_addr)s - "%(request_line)s" %(status_code)s', use_colors=False))
    handler.addFilter(RedactSecrets())
    errors = []
    handler.handleError = lambda record: errors.append(record)  # what logging calls when formatting raises
    log = logging.getLogger(logger_name)
    log.propagate = False
    log.addHandler(handler)
    try:
        log.info(msg, *args)
    finally:
        log.removeHandler(handler)
    return stream.getvalue(), errors


def test_a_redacted_access_line_is_still_formatted():
    out, errors = _emit("qn3.access", '%s - "%s %s HTTP/%s" %d',
                        ("127.0.0.1:5000", "GET", "/api/devices/link/abcdef0123456789", "1.1", 200))
    assert not errors, "the access formatter raised on a redacted record"
    assert "abcdef0123456789" not in out
    assert "/api/devices/link/[redacted]" in out and "200" in out


def test_a_token_in_a_query_is_still_redacted():
    out, errors = _emit("qn3.access2", '%s - "%s %s HTTP/%s" %d',
                        ("127.0.0.1:5000", "GET", "/api/ws?token=eyJhbGciOi.secret.sig", "1.1", 101))
    assert not errors and "secret" not in out and "token=[redacted]" in out


def test_plain_records_are_redacted_as_before():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(RedactSecrets())
    log = logging.getLogger("qn3.plain")
    log.propagate = False
    log.addHandler(handler)
    try:
        log.warning("socket %s", "?token=abc.def.ghi")
        log.warning("first frame %r", {"type": "auth", "token": "abc.def.ghi"})
    finally:
        log.removeHandler(handler)
    text = stream.getvalue()
    assert "abc.def.ghi" not in text and text.count("[redacted]") == 2
