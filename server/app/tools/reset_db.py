"""Start over with an EMPTY database (v6.0 fresh start). Close the running server first.

    python -m app.tools.reset_db --yes-delete-everything

What it does, in this order:
  1. PostgreSQL: drops the `public` schema of the Hey database with everything in it and creates it again.
     SQLite: deletes the database file.
  2. Deletes every file under the data folder (DATA_DIR, by default <server>/data): uploads, profile photos, old ID
     photos, encrypted review images.
  3. Creates the empty tables again, exactly as a first start of the server would.
Kept: `.env` (database password, SECRET_KEY, VERIFY_KEY, APNs settings ...), the models, the web app, the code.

There is NO undo and no backup is taken. Afterwards every account is gone: everyone must sign out and sign in again
(or uninstall and reinstall the app) — the old sign-in on their phone belongs to an account that no longer exists.

Without the flag it only says what it would do. It refuses to run while other programs are connected to the
PostgreSQL database (that is the running server): close it, or pass --force."""

import argparse
import asyncio
import shutil
import sys
from pathlib import Path
from typing import TextIO

from ..config import ROOT, settings

FLAG = "--yes-delete-everything"


def _sqlite_file() -> Path | None:
    from sqlalchemy.engine import make_url  # noqa: PLC0415

    db = make_url(settings.database_url).database
    return Path(db).resolve() if db and db != ":memory:" else None


def _safe_data_dir() -> Path:
    """The data folder, after making sure it isn't something we must never empty."""
    d = settings.data_dir.resolve()
    forbidden = {ROOT.resolve(), ROOT.resolve().parent, Path(d.anchor), Path.home().resolve(), (ROOT / "app").resolve(), (ROOT / "models").resolve(), (ROOT / "web").resolve()}
    if d in forbidden or ROOT.resolve().is_relative_to(d):
        raise SystemExit(f"DATA_DIR is {d}: refusing to empty a folder that holds the server itself. Point DATA_DIR at its own folder.")
    return d


def clear_data_dir(out: TextIO) -> int:
    d = _safe_data_dir()
    removed = 0
    if not d.is_dir():
        return 0
    for entry in d.iterdir():
        if entry.name == ".env":
            continue
        if entry.is_dir() and not entry.is_symlink():
            removed += sum(1 for p in entry.rglob("*") if p.is_file())
            shutil.rmtree(entry)
        else:
            entry.unlink()
            removed += 1
    settings.attachments_dir.mkdir(parents=True, exist_ok=True)
    out.write(f"Deleted {removed} stored file(s) under {d}.\n")
    return removed


async def _reset_postgres(out: TextIO, force: bool) -> None:
    from sqlalchemy import text  # noqa: PLC0415
    from sqlalchemy.ext.asyncio import create_async_engine  # noqa: PLC0415

    from ..db import ensure_database  # noqa: PLC0415

    await ensure_database()
    eng = create_async_engine(settings.database_url, isolation_level="AUTOCOMMIT")
    try:
        async with eng.connect() as conn:
            others = (await conn.execute(text(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid()"
            ))).scalar_one()
            if others and not force:
                raise SystemExit(f"{others} other connection(s) to this database are open, so the Hey server is probably still running. "
                                 "Close its window (Ctrl+C), then run this again.")
            tables = (await conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'"))).scalar_one()
            await conn.execute(text("SET lock_timeout = '10s'"))
            await conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
            await conn.execute(text("GRANT ALL ON SCHEMA public TO CURRENT_USER"))
            await conn.execute(text("GRANT USAGE ON SCHEMA public TO PUBLIC"))
            await conn.execute(text("COMMENT ON SCHEMA public IS 'standard public schema'"))
            out.write(f"PostgreSQL: dropped the public schema ({tables} table(s)) and created it again.\n")
    finally:
        await eng.dispose()


def _reset_sqlite(out: TextIO) -> None:
    f = _sqlite_file()
    if f is None:
        return
    for p in (f, f.with_name(f.name + "-wal"), f.with_name(f.name + "-shm"), f.with_name(f.name + "-journal")):
        try:
            p.unlink(missing_ok=True)
        except PermissionError:
            raise SystemExit(f"{p} is in use, so the Hey server is probably still running. Close it, then run this again.") from None
    out.write(f"SQLite: deleted {f}.\n")


async def reset(out: TextIO = sys.stdout, force: bool = False) -> None:
    from ..db import engine, init_db  # noqa: PLC0415

    await engine.dispose()  # no pooled connection of ours may hold the old schema
    if settings.database_url.startswith("postgresql"):
        await _reset_postgres(out, force)
    else:
        _reset_sqlite(out)
    clear_data_dir(out)
    await init_db()
    await engine.dispose()
    out.write("Created the empty tables again.\n\nDone. Start the server as usual. Everyone must sign out and sign in again "
              "(or uninstall and reinstall the app): their accounts no longer exist.\n")


def main(argv: list[str] | None = None, out: TextIO = sys.stdout) -> int:
    p = argparse.ArgumentParser(prog="python -m app.tools.reset_db", description="Delete the whole Hey database and all stored files. No undo.",
                                allow_abbrev=False)  # "--yes" must NOT count as the full flag
    p.add_argument(FLAG, dest="yes", action="store_true", help="really do it")
    p.add_argument("--force", action="store_true", help="don't stop when other connections to the database are open")
    args = p.parse_args(argv)
    kind = "PostgreSQL" if settings.database_url.startswith("postgresql") else "SQLite"
    if not args.yes:
        out.write(f"This would delete EVERYTHING: the {kind} database (all accounts, chats, groups, verifications) and every file under "
                  f"{settings.data_dir}. .env is kept.\nNothing was changed. To really do it: python -m app.tools.reset_db {FLAG}\n")
        return 2
    asyncio.run(reset(out, args.force))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
