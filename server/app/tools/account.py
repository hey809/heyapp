"""v8.0 — delete an account on request. Run from the server folder, with the same .env:

    python -m app.tools.account find <phone>                        who is on this number, and what would go
    python -m app.tools.account delete <phone> --yes --reason "…"   delete the account and everything about it

`/legal/delete-account` tells people they can delete the account themselves in the app (Settings → Delete account)
and that, if they no longer have the app, they may write in and we will delete it within 30 days. That promise
needs a way to keep it: DELETE /api/me needs the account holder's own token, which is exactly what someone with a
lost phone does not have. This tool is that way.

It runs the SAME code as DELETE /api/me — `app.account.delete_account` — so nothing can drift between what the app
deletes and what the operator deletes: messages both ways with their envelopes, files and blobs, group messages the
person sent, uploads, connections, permissions, requests, blocks, calls, devices with their push tokens, link
requests, sign-in codes, Fun Room presence, and all verification data (the encrypted face template, the ID check
result, the consent record, ID images awaiting review). Groups they were in continue without them; reports ABOUT
them are kept for the operator; reports they FILED are kept with the reporter removed. See app/account.py.

Every deletion writes one row to the audit trail (`admin_audit`, the same table the operator review site uses):
when, `cli:<the operating-system user who ran it>`, the account id, and the reason typed on the command line. The
row has no foreign key, so it outlives the account — which is the point of an audit trail. It holds the account id
and the reason, never the phone number or the name.

CHECK THE NUMBER FIRST. Run `find` and read it back to the person, or send a one-time code to the number and have
them quote it: an email address is not proof that a phone number is yours, and this cannot be undone.
"""

import argparse
import asyncio
import getpass
import sys
from typing import TextIO

from sqlalchemy import func, or_, select

from ..db import SessionLocal, as_utc, init_db
from ..models import AdminAudit, Attachment, Call, Connection, Device, GroupMember, Message, User, VerifyState
from ..security import normalise_phone

REASON_MAX = 200  # AdminAudit.reason
ACTOR_MAX = 40  # AdminAudit.actor


def _when(dt) -> str:
    return as_utc(dt).strftime("%Y-%m-%d %H:%M UTC") if dt else "-"


def _actor() -> str:
    """Who ran it, as far as the machine knows. Not proof of identity — it is a note in the audit trail."""
    try:
        who = getpass.getuser()
    except Exception:  # noqa: BLE001  (no password database, a service account, Windows oddities)
        who = "unknown"
    return f"cli:{who}"[:ACTOR_MAX]


async def _user_for(session, phone: str) -> User | None:
    return (await session.execute(select(User).where(User.phone == phone))).scalar_one_or_none()


async def _count(session, model, *conds) -> int:
    return int((await session.execute(select(func.count()).select_from(model).where(*conds))).scalar_one())


async def _summary(session, u: User) -> list[str]:
    """What `delete` would remove, so the operator can see they have the right account before doing it."""
    messages = await _count(session, Message, or_(Message.sender_id == u.id, Message.recipient_id == u.id))
    conns = await _count(session, Connection, or_(Connection.user_low == u.id, Connection.user_high == u.id))
    devices = await _count(session, Device, Device.user_id == u.id)
    groups = await _count(session, GroupMember, GroupMember.user_id == u.id)
    calls = await _count(session, Call, or_(Call.caller_id == u.id, Call.callee_id == u.id))
    files = await _count(session, Attachment, or_(Attachment.owner_id == u.id, Attachment.recipient_id == u.id))
    verified = await session.get(VerifyState, u.id)
    return [
        f"  {messages} messages (sent or received)",
        f"  {conns} connections",
        f"  {groups} group or community memberships",
        f"  {calls} calls in the call log",
        f"  {files} files",
        f"  {devices} devices, with their push tokens",
        f"  verification data: {'yes' if verified else 'none'}",
    ]


def _describe(u: User) -> list[str]:
    tag = f"@{u.username}" if u.username else "(no username)"
    return [
        f"  id        {u.id}",
        f"  name      {u.name or '(no name)'}",
        f"  username  {tag}",
        f"  phone     {u.phone}",
        f"  created   {_when(u.created_at)}",
        f"  last seen {_when(u.last_seen)}",
        f"  verified  {'yes' if u.verified else 'no'}",
        f"  suspended {'yes — ' + (u.ban_reason or '') if u.banned_at else 'no'}",
    ]


async def cmd_find(session, out: TextIO, phone_in: str) -> int:
    phone = normalise_phone(phone_in)
    u = await _user_for(session, phone)
    if u is None:
        out.write(f"No Hey account on {phone}.\n")
        return 1
    out.write("\n".join(_describe(u)) + "\n\nDeleting it would remove:\n")
    out.write("\n".join(await _summary(session, u)) + "\n")
    out.write("\nGroups they are in carry on without them. Reports about them are kept; reports they filed are kept\n"
              "without their identity. Check the number with them before deleting: this cannot be undone.\n")
    return 0


async def cmd_delete(session, out: TextIO, phone_in: str, yes: bool, reason: str) -> int:
    phone = normalise_phone(phone_in)
    u = await _user_for(session, phone)
    if u is None:
        out.write(f"No Hey account on {phone}. Nothing deleted.\n")
        return 1
    if not yes:
        out.write("\n".join(_describe(u)) + "\n\nThis would be deleted for good:\n")
        out.write("\n".join(await _summary(session, u)) + "\n")
        out.write("\nNothing was deleted. Add --yes to go ahead.\n")
        return 2
    from ..account import delete_account  # noqa: PLC0415

    user_id = u.id
    # The audit row joins the same transaction as the deletion, so there can be no deletion without a record of it
    # and no record of a deletion that did not happen (delete_account commits once, at the end).
    session.add(AdminAudit(actor=_actor(), action="delete", user_id=user_id, reason=reason.strip()[:REASON_MAX]))
    counts = await delete_account(session, u)
    out.write(f"Deleted {user_id} ({phone}).\n")
    out.write(f"  {counts['direct']} messages, {counts['group']} group messages, "
              f"{counts['groups_deleted']} empty groups removed, {counts['calls']} calls.\n")
    out.write("  Written to the audit trail. Signing up again on this number creates a new, empty account.\n")
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m app.tools.account",
        description="Look up and delete a Hey account on its owner's request (see /legal/delete-account).",
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find", help="show the account on a phone number and what deleting it would remove")
    f.add_argument("phone", help="the phone number, with its country code")
    d = sub.add_parser("delete", help="delete the account and everything about it (no undo)")
    d.add_argument("phone", help="the phone number, with its country code")
    d.add_argument("--yes", action="store_true", help="really do it (without this, nothing is deleted)")
    d.add_argument("--reason", required=True, help="why, for the audit trail, e.g. \"deletion request by email\"")
    return p


async def run(argv: list[str], out: TextIO = sys.stdout, init: bool = True) -> int:
    args = parser().parse_args(argv)
    if init:
        await init_db()  # same additive upgrade as the server
    async with SessionLocal() as session:
        if args.cmd == "find":
            return await cmd_find(session, out, args.phone)
        return await cmd_delete(session, out, args.phone, args.yes, args.reason)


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
