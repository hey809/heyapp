#!/usr/bin/env python3
"""Seed N load-test users with real device keys, connections and groups, and write a seed file for run.py.

Two ways in:

  --mode api   Through the public API, exactly as the apps (and server/tools/e2e_peer.py) do it: /auth/start → the
               DEMO_OTP code → /auth/verify → PATCH /api/me → POST /api/keys/device; connections by two crossing
               POST /api/requests ("asking back means yes"); groups by POST /api/groups. Needs a server started with
               DEMO_OTP=true and HEY_ENV=development.
               The server allows 20 sign-in calls per 5 minutes per client ADDRESS (security.auth_limit), so on a
               local server every seeded user speaks from its own loopback address (127.10.x.y — all of 127/8 is
               the local machine on Linux). Against a remote staging server that trick is impossible: use small N,
               or --mode db on the server's own host (docs/CAPACITY.md §5).

  --mode db    TEST-ONLY. Writes the rows straight into the server's database with the server's own models and
               code (app.models, app.services.connect, app.security.create_token), so it needs the SAME
               DATABASE_URL and SECRET_KEY as the server. The keys are still real: certs and prekey signatures are
               made by the device keys and verify like the apps' do. It refuses to run unless HEY_ENV is not
               "production", the database host is local, and the database name looks like a test database
               (contains load / test / do5 / bench / staging) — or --i-know-this-is-a-test-database.

Examples:
    python tools/load/seed.py --mode api --server http://127.0.0.1:8205 --users 200 --out /tmp/do5/seed-200.json
    DATABASE_URL=postgresql+asyncpg://postgres:devpassword@localhost:5432/hey_do5 SECRET_KEY=... \\
        python tools/load/seed.py --mode db --users 2000 --out /tmp/do5/seed-2000.json --server http://127.0.0.1:8205
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time

import httpx

import heyload as hl
from heyload import proto


def phone_for(base: int, i: int) -> str:
    # +91 9xxxxxxxxx: a valid Indian mobile shape. `base` keeps different seed runs apart.
    return f"+919{(base * 1_000_000 + i) % 1_000_000_000:09d}"


def make_users(n: int, base: int, tag: str) -> list[hl.SeedUser]:
    out = []
    for i in range(n):
        s1, s2 = hl.new_seeds()
        out.append(hl.SeedUser(idx=i, id="", token="", phone=phone_for(base, i), username=f"ld{tag}_{i}",
                               name=f"Load User {i}", sign_seed=s1, spk_seed=s2))
    return out


# ---- through the API -----------------------------------------------------------------------------------------------

def loopback_for(i: int) -> str:
    return f"127.10.{(i // 250) % 250}.{i % 250 + 1}"


async def api_signup(server: str, u: hl.SeedUser, terms: str | None, local: bool, stats: hl.Stats) -> httpx.AsyncClient:
    transport = httpx.AsyncHTTPTransport(local_address=loopback_for(u.idx)) if local else None
    c = httpx.AsyncClient(base_url=server, transport=transport, timeout=60)
    start = await hl.api(c, "POST", "/api/auth/start", json_body={"phone": u.phone}, stats=stats)
    code = start.get("demo_code")
    if not code:
        raise RuntimeError("no demo code: start the server with DEMO_OTP=true HEY_ENV=development")
    body = {"phone": u.phone, "code": code}
    if terms:
        body["terms_version"] = terms
    out = await hl.api(c, "POST", "/api/auth/verify", json_body=body, stats=stats)
    token, u.id = out["token"], out["user"]["id"]
    await hl.api(c, "PATCH", "/api/me", token, json_body={"name": u.name, "username": u.username, "dob": "1990-01-15"}, stats=stats)
    reg = await hl.api(c, "POST", "/api/keys/device", token, json_body=hl.device_registration(u.id, u.keys()), stats=stats)
    u.token = reg["token"]
    return c


async def seed_api(args, users: list[hl.SeedUser], edges, groups_idx) -> dict[str, list[str]]:
    stats = hl.Stats()
    probe = httpx.AsyncClient(base_url=args.server, timeout=30)
    terms = None
    try:
        terms = (await hl.api(probe, "GET", "/api/legal/version"))["terms"]
    except Exception:  # noqa: BLE001
        pass
    await probe.aclose()
    local = args.server.startswith(("http://127.", "http://localhost"))
    sem = asyncio.Semaphore(args.concurrency)
    clients: dict[int, httpx.AsyncClient] = {}

    async def one(u):
        async with sem:
            for attempt in range(3):
                try:
                    clients[u.idx] = await api_signup(args.server, u, terms, local, stats)
                    return
                except hl.HttpError as e:
                    if attempt == 2:
                        raise
                    print(f"  sign-up {u.username}: {e}; retrying", flush=True)
                    await asyncio.sleep(2)

    t = time.perf_counter()
    await asyncio.gather(*(one(u) for u in users))
    t_sign = time.perf_counter() - t
    print(f"signed up {len(users)} users in {t_sign:.1f}s ({len(users) / t_sign:.1f}/s)", flush=True)

    # Connections: each edge is two crossing requests. Edges touching the same user may run at once (different rows).
    async def edge(i, j):
        async with sem:
            await hl.api(clients[i], "POST", "/api/requests", users[i].token, json_body={"to": users[j].id}, stats=stats)
            await hl.api(clients[j], "POST", "/api/requests", users[j].token, json_body={"to": users[i].id}, stats=stats)

    t = time.perf_counter()
    await asyncio.gather(*(edge(i, j) for i, j in edges))
    t_conn = time.perf_counter() - t
    print(f"connected {len(edges)} pairs in {t_conn:.1f}s ({len(edges) / t_conn:.1f}/s)", flush=True)

    groups: dict[str, list[str]] = {}

    async def group(gi, members):
        async with sem:
            creator = users[members[0]]
            g = await hl.api(clients[creator.idx], "POST", "/api/groups", creator.token,
                             json_body={"name": f"Load group {gi}", "members": [users[m].id for m in members[1:]]}, stats=stats)
            groups[g["id"]] = [users[m].id for m in members]
            if g["member_count"] != len(members):
                print(f"  group {gi}: {g['member_count']} members, wanted {len(members)}", flush=True)

    t = time.perf_counter()
    await asyncio.gather(*(group(gi, m) for gi, m in enumerate(groups_idx)))
    t_grp = time.perf_counter() - t
    if groups_idx:
        print(f"created {len(groups_idx)} groups in {t_grp:.1f}s", flush=True)
    for c in clients.values():
        await c.aclose()
    s = stats.summary()
    for op, v in s.items():
        print(f"  {op:32s} n={v['n']:5d} p50={v['p50']:7.1f} p95={v['p95']:7.1f} p99={v['p99']:7.1f} ms  errors={v['errors']}")
    return groups, {"signup_s": round(t_sign, 1), "connect_s": round(t_conn, 1), "groups_s": round(t_grp, 1), "ops": s}


# ---- straight into the database (TEST-ONLY) -----------------------------------------------------------------------

def refuse_unless_test_db(force: bool) -> None:
    from sqlalchemy.engine import make_url  # noqa: PLC0415

    url = os.environ.get("DATABASE_URL", "")
    if not url:
        sys.exit("--mode db needs DATABASE_URL (the server's) and SECRET_KEY (the server's) in the environment")
    if not os.environ.get("SECRET_KEY"):
        sys.exit("--mode db needs the server's SECRET_KEY, or the tokens it writes will not be accepted")
    if os.environ.get("HEY_ENV", "development").strip().lower() == "production":
        sys.exit("refusing: HEY_ENV=production. The database seeder is for test databases only.")
    u = make_url(url)
    name = (u.database or "").lower()
    looks_test = any(w in name for w in ("load", "test", "do5", "bench", "staging"))
    local = (u.host or "localhost") in ("localhost", "127.0.0.1", "::1", "db") or url.startswith("sqlite")
    if not force and not (looks_test and local):
        sys.exit(f"refusing: database {name!r} on {u.host!r} does not look like a local test database "
                 "(add --i-know-this-is-a-test-database if it really is one)")


async def seed_db(args, users: list[hl.SeedUser], edges, groups_idx) -> dict[str, list[str]]:
    refuse_unless_test_db(args.i_know_this_is_a_test_database)
    sys.path.insert(0, str(hl.REPO / "server"))
    from datetime import date  # noqa: PLC0415

    from app.db import SessionLocal, init_db, utcnow  # noqa: PLC0415
    from app.models import Device, Group, GroupMember, GroupMessage, User  # noqa: PLC0415
    from app.routers.legal import LEGAL_VERSIONS  # noqa: PLC0415
    from app.security import create_token  # noqa: PLC0415
    from app.services import connect  # noqa: PLC0415

    await init_db()
    terms = LEGAL_VERSIONS.get("terms") if isinstance(LEGAL_VERSIONS, dict) else None
    t = time.perf_counter()
    now = utcnow()
    async with SessionLocal() as s:
        rows = []
        for u in users:
            k = u.keys()
            user = User(phone=u.phone, name=u.name, username=u.username, dob=date(1990, 1, 15),
                        identity_pk=proto.b64u(k.sign_pk), terms_accepted_version=terms, terms_accepted_at=now if terms else None)
            s.add(user)
            rows.append((u, k, user))
        await s.flush()
        for u, k, user in rows:
            u.id = user.id
            reg = hl.device_registration(user.id, k)
            dev = Device(id=user.id, user_id=user.id, name=reg["name"], kind="phone", token_version=0, active=True,
                         sign_pk=reg["sign_pk"], cert=reg["cert"], spk_id=reg["spk_id"], spk_pk=reg["spk_pk"], spk_sig=reg["spk_sig"])
            s.add(dev)
            u.token = create_token(user, dev)
        await s.commit()
    t_sign = time.perf_counter() - t
    print(f"wrote {len(users)} users + devices in {t_sign:.1f}s", flush=True)
    t = time.perf_counter()
    async with SessionLocal() as s:
        for n, (i, j) in enumerate(edges):
            await connect(s, users[i].id, users[j].id, via="search")
            if n % 500 == 499:
                await s.commit()
        await s.commit()
    t_conn = time.perf_counter() - t
    print(f"connected {len(edges)} pairs in {t_conn:.1f}s", flush=True)
    groups: dict[str, list[str]] = {}
    async with SessionLocal() as s:
        for gi, members in enumerate(groups_idx):
            creator = users[members[0]]
            g = Group(name=f"Load group {gi}", description="", kind="group", created_by=creator.id)
            s.add(g)
            await s.flush()
            for n, m in enumerate(members):
                s.add(GroupMember(group_id=g.id, user_id=users[m].id, role="admin" if n == 0 else "member"))
            s.add(GroupMessage(group_id=g.id, sender_id=None, kind="system", text=f"{creator.name} created the group “{g.name}”"))
            groups[g.id] = [users[m].id for m in members]
        await s.commit()
    from app.db import engine  # noqa: PLC0415

    await engine.dispose()
    return groups, {"signup_s": round(t_sign, 1), "connect_s": round(t_conn, 1)}


# ---- main ----------------------------------------------------------------------------------------------------------

async def amain(args) -> int:
    users = make_users(args.users, args.phone_base, args.tag)
    edges = hl.ring_graph(args.users, args.contacts)
    groups_idx = hl.ring_groups(args.users, args.contacts, args.group_every)
    if args.big_groups:
        if args.mode != "db":
            raise SystemExit("--big-groups is for --mode db (the API only lets a creator add their own contacts)")
        size = args.big_group_size
        groups_idx += [list(range(k * size, (k + 1) * size)) for k in range(args.big_groups) if (k + 1) * size <= args.users]
    print(f"seeding {args.users} users ({args.mode}), {len(edges)} connections ({args.contacts} each), "
          f"{len(groups_idx)} groups ({args.contacts + 1} members; {args.big_groups} of {args.big_group_size})", flush=True)
    t = time.perf_counter()
    groups, timing = await (seed_api if args.mode == "api" else seed_db)(args, users, edges, groups_idx)
    by_id = {u.id: u for u in users}
    for i, j in edges:
        users[i].contacts.append(users[j].id)
        users[j].contacts.append(users[i].id)
    for gid, members in groups.items():
        for m in members:
            by_id[m].groups.append(gid)
    meta = {"server": args.server, "mode": args.mode, "users": args.users, "contacts": args.contacts,
            "group_every": args.group_every, "tag": args.tag, "seconds": round(time.perf_counter() - t, 1), "timing": timing,
            "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    hl.save_seed(args.out, meta, users, groups)
    print(f"seed file: {args.out} ({meta['seconds']}s)", flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=("api", "db"), default="api")
    ap.add_argument("--server", default="http://127.0.0.1:8205")
    ap.add_argument("--users", type=int, default=100)
    ap.add_argument("--contacts", type=int, default=8, help="connections per user (even; ring lattice)")
    ap.add_argument("--group-every", type=int, default=3, help="one group (creator + its contacts) per this many users; 0 = none")
    ap.add_argument("--big-groups", type=int, default=0,
                    help="(db mode) also K groups of --big-group-size consecutive users (fan-out tests)")
    ap.add_argument("--big-group-size", type=int, default=50, help="the server allows up to 50 members (GROUP_MAX_MEMBERS)")
    ap.add_argument("--concurrency", type=int, default=8, help="API calls in flight while seeding")
    ap.add_argument("--phone-base", type=int, default=int(time.time()) % 900, help="keeps phone numbers of separate seeds apart")
    ap.add_argument("--tag", default=None, help="username prefix part (default: from --phone-base)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--i-know-this-is-a-test-database", action="store_true")
    args = ap.parse_args()
    args.tag = args.tag or str(args.phone_base)
    if args.contacts % 2 or args.contacts < 2 or args.contacts >= args.users:
        ap.error("--contacts must be even, ≥ 2 and < --users")
    return asyncio.run(amain(args))


if __name__ == "__main__":
    sys.exit(main())
