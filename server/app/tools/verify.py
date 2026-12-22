"""The operator's side of ID verification (v6.0). Run from the server folder, with the same .env:

    python -m app.tools.verify list [--all]                  checks waiting for you (--all: everyone who started)
    python -m app.tools.verify show <user> [--images DIR]    one person's check; --images decrypts the ID photos
                                                             of a waiting check into DIR so you can look at them
    python -m app.tools.verify approve <user>                ID verified  -> badge (needs a passed face check)
    python -m app.tools.verify reject <user> [--reason "…"]  ID not verified
    python -m app.tools.verify forget <user>                 delete ALL their verification data (consent withdrawn):
                                                             face template, ID result, consent record, stored photos;
                                                             the account stays, without badges

`show` also prints (7.1): "DOB match" — did the birth date on the ID agree with the profile's (the dates themselves
are not printed); "Fingerprint" — present / none: whether a keyed fingerprint of the document number is held (one ID =
one account; the value is never printed and the number is never stored); "Duplicate face" — the ids of other accounts
enrolled with the same face. Such a check waits in "review": look at both accounts before you approve.

<user> = user id (or its first 8 characters), @username or phone number.
A check lands here ("review") when the automatic result was borderline: the name agrees only partly, the face score
is in the grey zone, no portrait was found on the card, an Aadhaar without a verifiable signature, a verified
person changed their name, and since 7.1: no birth date could be read from the ID, the dates on the ID contradict
each other, or the same face is enrolled on another account. approve / reject delete the stored ID photos at once; unreviewed ones are deleted after
7 days and the check then reads "failed". Delete the DIR you decrypted into when you are done: those files are
somebody's ID. This tool and the two check endpoints are the only things that can set the verified badges."""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import TextIO

from sqlalchemy import select

from ..db import SessionLocal, as_utc, init_db, utcnow
from ..models import User, VerifyState
from ..verify import store


def _when(dt) -> str:
    return as_utc(dt).strftime("%Y-%m-%d %H:%M UTC") if dt else "-"


async def _find(session, ref: str) -> User | None:
    ref = ref.strip()
    if ref.startswith("@"):
        return (await session.execute(select(User).where(User.username == ref[1:].lower()))).scalar_one_or_none()
    if ref.startswith("+"):
        return (await session.execute(select(User).where(User.phone == ref))).scalar_one_or_none()
    u = await session.get(User, ref)
    if u:
        return u
    rows = list((await session.execute(select(User).where(User.id.like(f"{ref}%")).limit(2))).scalars())
    return rows[0] if len(rows) == 1 else None


def _line(u: User, st: VerifyState) -> str:
    tag = f" @{u.username}" if u.username else ""
    return (f"{u.id[:8]}  {st.id_status:<8}  face={st.face_status:<6}  {st.doc_type or '-':<15}  "
            f"profile: {u.name or '(no name)'}{tag}  |  ID: {st.name_on_id or '-'}  ({_when(st.updated_at)})")


async def cmd_list(session, out: TextIO, show_all: bool) -> int:
    q = select(VerifyState, User).join(User, User.id == VerifyState.user_id).order_by(VerifyState.updated_at)
    if not show_all:
        q = q.where(VerifyState.id_status == "review")
    rows = (await session.execute(q.limit(1000))).all()
    if not rows:
        out.write("Nothing is waiting for review.\n" if not show_all else "Nobody has started verification.\n")
        return 0
    for st, u in rows:
        out.write(_line(u, st) + "\n")
    out.write(f"\n{len(rows)} shown. Details: python -m app.tools.verify show <user>\n")
    return 0


async def cmd_show(session, out: TextIO, ref: str, images: str | None) -> int:
    u = await _find(session, ref)
    st = await session.get(VerifyState, u.id) if u else None
    if not u or not st:
        out.write("No such person, or they haven't started verification.\n")
        return 1
    out.write(f"Person        {u.name or '(no name)'}{' @' + u.username if u.username else ''}   id={u.id}\n")
    out.write(f"Badges        face_verified={u.face_verified}  id_verified={u.id_verified}\n")
    out.write(f"Consent       {st.consent_version or '-'} at {_when(st.consented_at)}\n")
    out.write(f"Face          {st.face_status}  liveness={st.face_liveness}  quality={st.face_quality}  at {_when(st.face_at)}\n")
    out.write(f"ID            {st.id_status}{' (' + st.id_reason + ')' if st.id_reason else ''}  (decided by: {st.decided_by or '-'}, {_when(st.id_at)})\n")
    out.write(f"Document      {st.doc_type or '-'}  country={st.country or '-'}  number={st.id_number_masked or '-'}  expiry={st.id_expiry or '-'} ({st.id_expiry_state or '-'})\n")
    out.write(f"Name on ID    {st.name_on_id or '-'}\n")
    out.write(f"Name match    {st.name_result or '-'}  score={st.name_score}\n")
    out.write(f"Face match    {st.face_result or '-'}  score={st.face_score}   (auto-match from 0.40, review from 0.30)\n")
    out.write(f"Checks        mrz_checksums={st.mrz_checksums}  aadhaar_signature={st.aadhaar_signature}\n")
    # 7.1 identity rules. The birth date and the document number are never printed: one is private, the other isn't kept.
    out.write(f"DOB match     {st.dob_result or '-'}   (ID birth date against the profile's; profile date set: {'yes' if u.dob else 'no'})\n")
    out.write(f"Fingerprint   {'present' if st.doc_fingerprint else 'none'}   (keyed hash of the document number: one ID = one account)\n")
    twins = [t for t in (st.dup_face_of or "").split(",") if t]
    twins += [r for r in (await session.execute(select(VerifyState.user_id).where(VerifyState.dup_face_of.like(f"%{u.id}%")))).scalars() if r not in twins]
    if twins:
        out.write(f"Duplicate face SAME FACE as account(s) {', '.join(twins)}. This one is {u.id}. Look at both before approving.\n")
    else:
        out.write("Duplicate face none\n")
    # 7.2: why the server decided what it did — the deciding rule and the points each signal contributed
    # (app/verify/decide.py). States, scores and thresholds only: nothing personal is in here.
    if st.id_why:
        try:
            why = json.loads(st.id_why)
            out.write(f"Why           {why.get('rule', '-')}\n")
            out.write("              " + "  ".join(f"{k} {v}" for k, v in (why.get("points") or {}).items())
                      + f"  ->  total {why.get('total')} (verify at {why.get('verify_at')}, review from {why.get('review_floor')})\n")
            out.write("              signals " + "  ".join(f"{k}={v}" for k, v in (why.get("signals") or {}).items() if v not in (False, None)) + "\n")
        except ValueError:
            out.write(f"Why           (unreadable: {st.id_why[:40]!r})\n")
    if st.review_blob:
        out.write(f"ID photos     stored encrypted until {_when(st.review_until)}\n")
        if images:
            try:
                files = store.load_review(u.id, st.review_blob)
            except Exception as e:  # noqa: BLE001
                out.write(f"              could not be opened ({type(e).__name__}): is VERIFY_KEY the one they were stored with?\n")
                return 1
            target = Path(images)
            target.mkdir(parents=True, exist_ok=True)
            for name, data in files.items():
                (target / f"{u.id[:8]}-{name}.jpg").write_bytes(data)
                out.write(f"              wrote {target / (u.id[:8] + '-' + name + '.jpg')}\n")
            out.write("              DELETE these files when you are done.\n")
        else:
            out.write("              add --images <folder> to decrypt them for viewing\n")
    else:
        out.write("ID photos     none stored\n")
    return 0


async def _decide(session, out: TextIO, ref: str, approve: bool, reason: str | None) -> int:
    u = await _find(session, ref)
    st = await session.get(VerifyState, u.id) if u else None
    if not u or not st:
        out.write("No such person, or they haven't started verification.\n")
        return 1
    if approve and (st.face_status != "passed" or not st.face_template):
        out.write("Not approved: this person hasn't passed the face check, so there is no face to tie the ID to.\n")
        return 1
    if approve and st.id_status == "recover":
        # 7.3 D: approving it would verify this account while the OLD one still holds the document
        out.write("Not approved: this person is being asked to confirm moving their account from another number "
                  "(identity recovery). Nothing to decide here until they answer.\n")
        return 1
    store.delete_review(st.review_blob)
    st.review_blob = st.review_until = None
    now = utcnow()
    st.id_status, st.id_reason = ("verified", None) if approve else ("failed", (reason or "Your ID could not be verified")[:80])
    st.id_at, st.updated_at, st.decided_by = now, now, "operator"
    u.id_verified = approve
    if approve:
        u.face_verified = True
    await session.commit()
    out.write(f"{'Approved' if approve else 'Rejected'}: {u.name or u.id}. Stored ID photos deleted. The app shows it the next time it asks for the status.\n")
    return 0


async def cmd_forget(session, out: TextIO, ref: str) -> int:
    from ..routers.verify import forget_user  # noqa: PLC0415

    u = await _find(session, ref)
    if not u:
        out.write("No such person.\n")
        return 1
    await forget_user(session, u.id, u)
    await session.commit()
    out.write(f"Deleted all verification data of {u.name or u.id}. The account stays, unverified; they can verify again.\n")
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m app.tools.verify", description="Review ID verifications.")
    sub = p.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list")
    ls.add_argument("--all", action="store_true")
    sh = sub.add_parser("show")
    sh.add_argument("user")
    sh.add_argument("--images", metavar="DIR")
    sub.add_parser("approve").add_argument("user")
    rj = sub.add_parser("reject")
    rj.add_argument("user")
    rj.add_argument("--reason")
    sub.add_parser("forget").add_argument("user")
    return p


async def run(argv: list[str], out: TextIO = sys.stdout, init: bool = True) -> int:
    args = parser().parse_args(argv)
    if init:
        await init_db()
    async with SessionLocal() as session:
        if args.cmd == "list":
            return await cmd_list(session, out, args.all)
        if args.cmd == "show":
            return await cmd_show(session, out, args.user, args.images)
        if args.cmd == "forget":
            return await cmd_forget(session, out, args.user)
        return await _decide(session, out, args.user, args.cmd == "approve", getattr(args, "reason", None))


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
