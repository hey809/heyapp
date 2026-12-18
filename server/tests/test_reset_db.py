"""v6.0 database reset tool (python -m app.tools.reset_db). Run in a child process with its own database and data
folder, so the test database of this session is never touched. (PostgreSQL: verifytests/test_reset_postgres.sh.)"""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(args, env):
    return subprocess.run([sys.executable, "-m", "app.tools.reset_db", *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)


def test_reset_sqlite(tmp_path):
    db, data = tmp_path / "db" / "hey.db", tmp_path / "data"
    db.parent.mkdir()
    env = {**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{db}", "DATA_DIR": str(data), "SECRET_KEY": "reset-test-secret-0123456789-0123456789",
           "VERIFY_KEY": "dGVzdC1vbmx5LXZlcmlmeS1rZXktMzItYnl0ZXMhISE="}
    seed = ("import asyncio\nfrom app.db import init_db, SessionLocal\nfrom app.models import User, VerifyState\n"
            "async def go():\n    await init_db()\n    async with SessionLocal() as s:\n"
            "        u = User(phone='+10000000099', name='Gone Soon'); s.add(u); await s.flush()\n"
            "        s.add(VerifyState(user_id=u.id, face_status='passed', id_status='none')); await s.commit()\nasyncio.run(go())\n")
    assert subprocess.run([sys.executable, "-c", seed], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120).returncode == 0
    (data / "attachments").mkdir(parents=True, exist_ok=True)
    (data / "attachments" / "abc123").write_bytes(b"avatar")
    (data / "verify").mkdir()
    (data / "verify" / "r1.bin").write_bytes(b"sealed id image")
    (data / "stray.tmp").write_bytes(b"x")
    (data / ".env").write_text("SECRET=keep-me\n")  # even an .env inside the data folder survives

    def users():
        con = sqlite3.connect(db)
        try:
            return con.execute("select count(*) from users").fetchone()[0], con.execute("select count(*) from verify_state").fetchone()[0]
        finally:
            con.close()

    assert users() == (1, 1)
    r = _run([], env)  # without the flag: says what it would do, changes nothing
    assert r.returncode == 2 and "Nothing was changed" in r.stdout and "--yes-delete-everything" in r.stdout
    assert users() == (1, 1) and (data / "attachments" / "abc123").exists()
    r = _run(["--yes"], env)  # no abbreviation of the flag either
    assert r.returncode != 0 and users() == (1, 1)

    r = _run(["--yes-delete-everything"], env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "sign out and sign in again" in r.stdout
    assert users() == (0, 0)  # the file is new and has the empty tables
    con = sqlite3.connect(db)
    tables = {t[0] for t in con.execute("select name from sqlite_master where type='table'")}
    con.close()
    assert {"users", "messages", "envelopes", "devices", "verify_state", "verify_sessions", "verify_attempts", "meta"} <= tables
    assert not (data / "attachments" / "abc123").exists() and not (data / "verify").exists() and not (data / "stray.tmp").exists()
    assert (data / "attachments").is_dir() and (data / ".env").read_text() == "SECRET=keep-me\n"
    assert _run(["--yes-delete-everything"], env).returncode == 0  # running it on an empty database is fine


def test_reset_refuses_a_dangerous_data_dir(tmp_path):
    env = {**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{tmp_path}/x.db", "DATA_DIR": str(ROOT), "SECRET_KEY": "reset-test-secret-0123456789-0123456789"}
    r = _run(["--yes-delete-everything"], env)
    assert r.returncode != 0 and "refusing" in (r.stdout + r.stderr)
    assert (ROOT / "app" / "main.py").is_file() and (ROOT / "requirements.txt").is_file()
    stray = ROOT / "attachments"  # made by the settings when DATA_DIR pointed at the server folder
    if stray.is_dir() and not any(stray.iterdir()):
        stray.rmdir()


def test_bat_file_is_windows_ready():
    raw = (ROOT / "RESET-DATABASE.bat").read_bytes()
    assert raw.count(b"\r\n") == raw.count(b"\n") > 20  # CRLF on every line
    text = raw.decode("ascii")
    assert 'if not "%ANSWER%"=="DELETE EVERYTHING"' in text and '".venv\\Scripts\\python.exe" -m app.tools.reset_db --yes-delete-everything' in text
    assert "taskkill" not in text.lower()  # it stops nothing by itself
    assert "close the Hey server window" in text
