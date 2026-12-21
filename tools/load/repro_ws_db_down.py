#!/usr/bin/env python3
"""Reproduction for docs/CAPACITY.md R7 / DO5 finding F4: when the database pool times out during a WebSocket
handshake, app/errors.py's `_db_down` handler reads `request.method`, which a WebSocket does not have. The handshake
then fails with an AttributeError (HTTP 500 plus a long traceback in the log) instead of a clean close.

Self-contained: a throwaway SQLite database and the app in-process (Starlette TestClient). Exit 1 = the bug is
present, 0 = the handshake is refused cleanly.

    /home/claude/venv/bin/python tools/load/repro_ws_db_down.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
tmp = tempfile.mkdtemp(prefix="do5-repro-")
os.environ.update(DATABASE_URL=f"sqlite+aiosqlite:///{tmp}/r.db", HEY_ENV="development", SECRET_KEY="r" * 48, DATA_DIR=tmp)
sys.path.insert(0, str(REPO / "server"))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.exc import TimeoutError as PoolTimeout  # noqa: E402

from app.main import app  # noqa: E402
from app.routers import ws as ws_router  # noqa: E402


class _NoPool:
    async def __aenter__(self):
        raise PoolTimeout("QueuePool limit of size 5 overflow 10 reached, connection timed out, timeout 10.00")

    async def __aexit__(self, *a):
        return False


def main() -> int:
    ws_router.SessionLocal = lambda: _NoPool()  # every session the socket asks for: pool exhausted
    with TestClient(app, raise_server_exceptions=True) as client:
        try:
            with client.websocket_connect("/api/ws", subprotocols=["hey.v1", "hey.token.x.y.z"]) as s:
                s.receive_text()
        except AttributeError as e:
            print(f"BUG: the WebSocket handshake crashed in the error handler: AttributeError: {e}")
            return 1
        except Exception as e:  # noqa: BLE001  (a clean refusal / close is what we want)
            print(f"ok: handshake refused cleanly ({type(e).__name__}: {str(e)[:120]})")
            return 0
    print("ok: no crash")
    return 0


if __name__ == "__main__":
    sys.exit(main())
