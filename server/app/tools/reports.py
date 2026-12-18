"""Review reports and suspend accounts (v5.2, App Store guideline 1.2). Run from the server folder, with the same .env:

    python -m app.tools.reports list [--all]          open reports, newest first (--all: resolved ones too)
    python -m app.tools.reports show <id>             one report: who, why, the messages the reporter disclosed
    python -m app.tools.reports resolve <id> [--ban]  close it; --ban also suspends the reported account
    python -m app.tools.reports unban <user id>       lift a suspension

<id> may be the first 8 characters of a report id. A suspended account gets 403 "This account has been suspended."
on every request and at sign-in, disappears from people search, and its push tokens are cleared; its open sockets are
closed by the running server within 30 seconds. Apple expects objectionable content to be acted on within 24 hours."""

import argparse
import asyncio
import json
import sys
from typing import TextIO

from sqlalchemy import func, select, update

from ..db import SessionLocal, as_utc, init_db, utcnow
from ..models import Device, Report, User

REASONS = {"spam": "Spam", "harassment": "Harassment", "illegal": "Illegal content", "other": "Other"}


def _when(dt) -> str:
    return as_utc(dt).strftime("%Y-%m-%d %H:%M UTC") if dt else "-"


def _who(u: User | None, uid: str | None) -> str:
    if uid is None:
        return "(anonymised: the reporter deleted their account)"
    if u is None:
        return f"(deleted account) {uid}"
    tag = f" @{u.username}" if u.username else ""
    banned = "  [SUSPENDED]" if u.banned_at else ""
    return f"{u.name or '(no name)'}{tag}  id={u.id}{banned}"


async def _find(session, ref: str) -> Report | None:
    r = await session.get(Report, ref)
    if r:
        return r
    rows = list((await session.execute(select(Report).where(Report.id.like(f"{ref}%")).limit(2))).scalars())
    return rows[0] if len(rows) == 1 else None


async def cmd_list(session, out: TextIO, show_all: bool) -> int:
    q = select(Report).order_by(Report.created_at.desc())
    if not show_all:
        q = q.where(Report.status == "open")
    rows = list((await session.execute(q.limit(500))).scalars())
    if not rows:
        out.write("No open reports.\n" if not show_all else "No reports.\n")
        return 0
    users = {u.id: u for u in (await session.execute(select(User).where(User.id.in_({r.user_id for r in rows})))).scalars()}
    for r in rows:
        n = len(json.loads(r.messages or "[]"))
        where = " in a group" if r.group_id else ""
        status = r.status if r.status == "open" else f"{r.status} ({r.resolution})"
        out.write(f"{r.id[:8]}  {_when(r.created_at)}  {status:<20} {REASONS.get(r.reason, r.reason):<16} "
                  f"{_who(users.get(r.user_id), r.user_id)}{where}  messages={n}\n")
    return 0


async def cmd_show(session, out: TextIO, ref: str) -> int:
    r = await _find(session, ref)
    if not r:
        out.write(f"No report {ref}.\n")
        return 1
    reported = await session.get(User, r.user_id)
    reporter = await session.get(User, r.reporter_id) if r.reporter_id else None
    others = (await session.execute(select(func.count()).select_from(Report).where(Report.user_id == r.user_id, Report.id != r.id))).scalar_one()
    out.write(f"Report     {r.id}\n")
    out.write(f"Filed      {_when(r.created_at)}\n")
    out.write(f"Status     {r.status}{f' ({r.resolution}, {_when(r.resolved_at)})' if r.resolved_at else ''}\n")
    out.write(f"Reason     {REASONS.get(r.reason, r.reason)}\n")
    out.write(f"Reported   {_who(reported, r.user_id)}\n")
    out.write(f"Reporter   {_who(reporter, r.reporter_id)}\n")
    out.write(f"Other reports about this person: {others}\n")
    subject = json.loads(r.subject or "{}")
    if subject:
        group = subject.pop("group", None)
        if group:
            out.write(f"Group      {group.get('name')} ({group.get('kind')}) id={r.group_id}\n")
        out.write("Profile when reported:\n")
        for k, v in subject.items():
            if v not in ("", None, False):
                out.write(f"  {k}: {v}\n")
    if r.note:
        out.write(f"Note from the reporter:\n  {r.note}\n")
    msgs = json.loads(r.messages or "[]")
    out.write(f"Messages disclosed by the reporter ({len(msgs)}); server_check says whether the server knows that message:\n")
    for m in msgs:
        out.write(f"  #{m.get('id')} [{m.get('kind')}] {m.get('sent_at') or '-'}  server_check={m.get('server_check')}\n")
        for line in (m.get("text") or "").splitlines() or [""]:
            out.write(f"      {line}\n")
    return 0


async def ban_user(session, user: User, reason: str) -> None:
    user.banned_at = utcnow()
    user.ban_reason = reason
    await session.execute(update(Device).where(Device.user_id == user.id).values(push_token=None, voip_token=None, push_platform=None))


async def cmd_resolve(session, out: TextIO, ref: str, ban: bool) -> int:
    r = await _find(session, ref)
    if not r:
        out.write(f"No report {ref}.\n")
        return 1
    if ban:
        u = await session.get(User, r.user_id)
        if not u:
            out.write("The reported account no longer exists (deleted); resolving without a ban.\n")
            ban = False
        elif u.banned_at is None:
            await ban_user(session, u, f"report {r.id}: {r.reason}")
            out.write(f"Suspended {_who(u, u.id)}\n")
        else:
            out.write("That account was already suspended.\n")
    r.status = "resolved"
    r.resolution = "banned" if ban else "dismissed"
    r.resolved_at = utcnow()
    await session.commit()
    out.write(f"Report {r.id[:8]} resolved ({r.resolution}).\n")
    return 0


async def cmd_unban(session, out: TextIO, user_id: str) -> int:
    u = await session.get(User, user_id)
    if not u:
        out.write(f"No user {user_id}.\n")
        return 1
    u.banned_at = None
    u.ban_reason = None
    await session.commit()
    out.write(f"Suspension lifted: {_who(u, u.id)}\n")
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m app.tools.reports", description="Review Hey reports and suspend accounts.")
    sub = p.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list", help="open reports, newest first")
    ls.add_argument("--all", action="store_true", help="include resolved reports")
    sh = sub.add_parser("show", help="one report in full")
    sh.add_argument("id")
    rs = sub.add_parser("resolve", help="close a report (and optionally suspend the reported account)")
    rs.add_argument("id")
    rs.add_argument("--ban", action="store_true", help="suspend the reported account")
    ub = sub.add_parser("unban", help="lift a suspension")
    ub.add_argument("user_id")
    return p


async def run(argv: list[str], out: TextIO = sys.stdout, init: bool = True) -> int:
    args = parser().parse_args(argv)
    if init:
        await init_db()  # same additive upgrade as the server: works even before the server ran v5.2 once
    async with SessionLocal() as session:
        if args.cmd == "list":
            return await cmd_list(session, out, args.all)
        if args.cmd == "show":
            return await cmd_show(session, out, args.id)
        if args.cmd == "resolve":
            return await cmd_resolve(session, out, args.id, args.ban)
        return await cmd_unban(session, out, args.user_id)


def main() -> None:
    from ..db import engine  # noqa: PLC0415

    async def _main() -> int:
        try:
            return await run(sys.argv[1:])
        finally:
            await engine.dispose()

    raise SystemExit(asyncio.run(_main()))


if __name__ == "__main__":
    main()
