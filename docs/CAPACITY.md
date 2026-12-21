# Hey — capacity: how many people one server carries, and where it breaks (night 3)

**Short version.** One Hey server process is limited by **its own CPU** — one core, because it is one Python
process — long before PostgreSQL, the signature checks or JSON matter. In our measurements each HTTP request cost
about **8–11 ms of server CPU**, with the WebSocket fan-out it triggers included. That puts one process at roughly
**60–75 requests/s** before latency climbs. That is about **5 000–8 000 daily active people per process** at a
chatty peak hour (§4). Memory is the second limit, set by open sockets: **~240 KB per connected phone** with
WebSocket compression on (the current default) and **~60 KB** with it off.

Four things move these numbers most, in this order:
1. Do fewer queries per request: `GET /api/groups` costs 4 queries per group.
2. Fan out group messages outside the sender's POST: about 0.55 ms of CPU per recipient socket, all of it inside
   the POST and holding a DB connection.
3. Give each process a DB pool of 20–30. The default 5 + 10 stalls the process at about half its CPU.
4. Switch off permessage-deflate.

All four are listed in §3 with the owner of each.

> **TLS to the database.** After the machine restarted at 02:30, the team's PostgreSQL runs with `ssl=on`, and
> asyncpg then uses TLS even on localhost. Runs from §2.1 onwards include ~2–3 % of CPU for that (`sslproto` in the
> profile). The PostgreSQL in `deploy/` does not use TLS on its private network.
>
> **How to read the numbers.** They were measured on the team's shared machine: 2 cores, 7 GB of RAM, and 19 other
> agents giving a load average of 2–9. The server process was usually *given* only 25–65 % of a core. Latencies are
> therefore inflated, and they only mean something relative to each other. The figure that survives a noisy machine
> is **server CPU time per request**, read from `/proc`. It measures what a request *costs*, not how much CPU the
> server happened to *get*. Repeat the runs on staging (§5) before buying hardware.

---

## 1. Method

**Harness:** `tools/load/` (Python asyncio + httpx + websockets). The protocol code is imported from
`server/tools/e2e_peer.py`, not copied, so the harness seals and opens exactly the bytes the apps do (checked against
`PROTOCOL-vectors.json`).

| file | what it does |
|---|---|
| `seed.py` | Creates N users with **real device keys** (Ed25519 identity, signed X25519 prekey, cert), connections on a ring (each user has 8 contacts) and groups (creator plus their 8 contacts; `--big-groups` adds 50-member groups). It has two modes. `--mode api` is the real path: `/auth/start` with the DEMO_OTP code, `/auth/verify`, `PATCH /api/me`, `POST /api/keys/device`, two crossing `POST /api/requests`, `POST /api/groups`. Each user speaks from its own `127.10.x.y` address, so the per-address sign-in limit isn't hit. `--mode db` is **TEST-ONLY**: it writes rows with the server's own models and `services.connect`, and mints tokens with `security.create_token`, so it needs the server's `DATABASE_URL` and `SECRET_KEY`. It refuses production, non-local hosts and database names that don't look like test databases. |
| `run.py` | The simulated people (behaviour in §1.1). Reports p50/p95/p99/max per operation, throughput, errors by status, delivery latency, and once a second: server CPU %, RSS and fds, the CPU of the PostgreSQL backends serving this database, pg_stat_activity by state, the harness's own CPU, and the load average. Writes everything to JSON, including which server code was measured (HEAD plus a hash of the uncommitted `server/app` diff). Runs are capped at 120 s, and it refuses to start between 07:00 and 08:00 IST. |
| `serve.sh` | Starts a throwaway local server the way `server/Dockerfile` runs it: one uvicorn process, asyncio + h11, `--ws-max-size 1 MiB`. Uses database `hey_do5` on port 8205. `LOAD_UVICORN_ARGS`, `DB_POOL_SIZE` etc. pass through. `LOAD_PROFILE=1` runs it under `profile_server.py`. |
| `profile_server.py` | Profiles the server with the standard library only. `cprofile` mode uses a CPU-time clock. `memory` mode runs tracemalloc. `sample` mode is a stack sampler, but it is biased toward I/O syscalls; see the note in the file. |
| `querycount.py` | Runs the app in-process, one request at a time. Per endpoint it reports SQL statements, pool checkouts (= pre-ping round trips), transactions and CPU ms. |
| `sweeper_bench.py` | Builds a big synthetic database (users, calls, attachments, messages, verify rows), times `sweep_once()` and EXPLAINs its slowest statements. |

### 1.1 What a simulated person does
- **Active user.**
  - Opens the WebSocket the way the apps do since night 2: the token as a subprotocol, offering permessage-deflate
    like OkHttp.
  - Runs the app's start-up burst: the eight GETs of `HeyViewModel.refreshAll()` (me, conversations, requests,
    calls, groups, sos, active call, people).
  - Then loops: think for an exponentially distributed time (mean `--think`, 5 s in the runs below), then do one
    action from the mix in the table.
- **Idle user** (`--idle`). Online with a socket and nothing else. Most connected phones look like this most of
  the time.

| action | weight | requests |
|---|---|---|
| sealed 1:1 text | 30 | POST /api/messages (+ GET /api/keys/{user} the first time per contact) |
| sealed group text | 12 | POST /api/groups/{g}/messages (+ GET …/keys first time) |
| typing, 0.5–2 s, then 1:1 text | 6 | WS `typing` + POST |
| open a 1:1 chat + read receipt | 20 | GET /api/messages/{user}?limit=50, POST /api/messages/read |
| open a group + mark read | 8 | GET …/messages?limit=50, POST …/read |
| refresh chat list | 6 | GET /api/conversations |
| refresh group list | 3 | GET /api/groups |
| photo | 4 | POST /api/attachments (random bytes, lognormal size, median ~55 KB, max 400 KB) + sealed `image` message; recipients download half of them |
| people search | 3 | GET /api/people?q= |
| background / foreground | 2 | socket closed, 1–5 s pause, reconnect + start-up burst (presence churn: every reconnect tells all contacts) |

- **Delivery latency** runs from the moment the sender starts its POST to the moment the recipient's socket gets
  the event. Events are matched by envelope nonce.
- 10 % of received envelopes are opened with the real protocol, and their sealed chat context (`to` / `g`) is
  checked. There were no failures in any run.
- Key bundles are cached per contact or group and refreshed on 400 "missing a device", as the apps do.

---

## 2. Numbers

### 2.1 Mixed workload, one process
The server had PostgreSQL 16 on the same box and 300 sockets online. Run at 03:00 IST, load 2–4, 80 s per row.

| active users | HTTP req/s | deliveries/s | server CPU | CPU / request | POST /api/messages p50 / p95 | delivery 1:1 p50 / p95 | start-up burst p50 / p95 | PG CPU |
|---|---|---|---|---|---|---|---|---|
| 25 | 8.2 | 12.5 | 10 % | 12.5 ms | 39 / 66 ms | 38 / 59 ms | 206 / 299 ms | 2 % |
| 50 | 16.9 | 24 | 17 % | 10.2 ms | 27 / 55 ms | 25 / 52 ms | 190 / 247 ms | 4 % |
| 100 | 34.0 | 43 | 38 % | 11.2 ms | 29 / 443 ms | 27 / 396 ms | 207 / 416 ms | 7 % |
| 150 | 50.4 | 72 | 48 % | 9.4 ms | 37 / 275 ms | 35 / 273 ms | 235 / 540 ms | 8 % |
| 200, pool 5 + 10 (default) | **51.9 (saturated)** | 77 | 50 % | 9.7 ms | **488 / 2 231 ms** | 506 / 2 253 ms | 1.8 / 3.9 s | 13 % |
| 200, pool 30 + 10 | **63.7** | 93 | 62 % | 9.7 ms | 120 / 657 ms | 119 / 652 ms | 320 / 557 ms | 17 % |
| 220, pool 30 + 10 (later run) | 75.7 | 104 | 63 % | 8.3 ms | 46 / 501 ms | 44 / 501 ms | 153 / 1 169 ms | 15 % |

- There were no HTTP errors in any of these rows, and 99.9 % of the expected deliveries arrived.
- **Run-to-run variance.** Repeats at 100 and 150 users (pool 30 + 10) gave 34–36 and 48–53 req/s, CPU per
  request 9.4–12.7 ms, and p95 of POST /api/messages 0.33–1.1 s. Treat single p95 figures as ±2×.
- **Pool timeouts even with 40 connections.** One repeat at 150 users had 4 pool-timeout 503s with 40
  connections. Sampling pg_stat_activity showed no connection held "idle in transaction" longer than 0.2 s. The
  pool empties in **concurrency spikes**: start-up bursts are 8 parallel GETs, and the event loop briefly loses the
  CPU to other tenants. It does not empty because one slow code path holds connections.
- PostgreSQL CPU stays at about ¼ of the server's.
- The harness itself used 3–28 % of a core.

### 2.1b A "real-looking" online population
- **Setup.** 1 150 sockets online, of which 300 people act about once a minute (think 60 s) and 850 are idle.
  Pool 30 + 10, `--ws-per-message-deflate false`, load average 1.0 (quiet).
- **Result.** **9.8 HTTP req/s + 10 deliveries/s at 11.8 % of a core**, RSS 206 MB.
  - POST /api/messages: p50 18 ms, p95 33 ms.
  - Delivery: p50 16–20 ms, p95 30–33 ms.
  - Zero errors; 919 of 919 deliveries arrived.
- **Extrapolation.** Linear, to 60 % of a core: **~5 000–6 000 people online per process** with this activity
  level, or ~1 500 sending/reading per minute. That fits the sizing estimate in §4.

### 2.2 Cost per request (in-process, no contention from queueing) — `querycount.py`

| endpoint | SQL statements | CPU ms (relative) |
|---|---|---|
| GET /api/health | 1 | 1.4–1.9 |
| GET /api/me | 2 | 2.2–2.8 |
| GET /api/conversations (8 contacts) | 10 | 7.7–9.3 |
| GET /api/groups (3–4 groups) | 15–19 | 7.6–17.8 |
| GET /api/groups (20 groups) | 85–87 | 35–52 |
| GET /api/groups (50 groups) | 205–207 | 88–101 |
| POST /api/messages (text) | 12 | 7–13 |
| GET /api/messages/{user} | 7 | 4.5–9 |
| POST /api/messages/read | 3 | 2.5–5.5 |
| GET /api/keys/{user} | 5 | 3–6 |
| POST /api/groups/{g}/messages (9 / 50 envelopes, nobody online) | 13, 2 checkouts | 8–14 / 18 |
| POST /api/attachments (60 KB) | 7 | 5–6 |

Every request checks out one pool connection, and with `pool_pre_ping` each checkout is one extra round trip. The
group send checks out two.

### 2.3 Where the CPU goes — cProfile with a CPU clock, 50 active users

| layer | share of server CPU |
|---|---|
| SQLAlchemy ORM/core (Python side) | 33 % |
| FastAPI routing + dependency solving | 13 % |
| asyncio loop | 6 % |
| asyncpg | 5 % |
| Starlette | 4 % |
| Hey's own code | 3 % |
| h11 | 2 % |
| pydantic | 2 % |
| PyJWT | 1 % |
| json | < 1 % |
| websockets frames | < 0.5 % |
| **nacl ≈ 0 %** | |

**The server does no crypto per message.** It checks signatures only when a device registers. The cost is
"framework + ORM per query × queries per request".

### 2.4 Open sockets (idle)
- **Memory with compression on.** 1 000 idle sockets add **+238 MB** RSS with permessage-deflate negotiated, i.e.
  ~240 KB per socket.
- **Memory with compression off.** They add **+60 MB** (~60 KB per socket), whether the client doesn't offer
  compression or the server runs with `--ws-per-message-deflate false`.
- **The cause is per-connection zlib state.** tracemalloc pointed at `websockets/extensions/permessage_deflate.py`.
  The `websockets-sansio` implementation made no difference.
- **CPU at idle.** 1 100 idle sockets kept the server at **~2 % of a core** (60-second app pings and timers).
- **Cost to connect.** Each socket connect, with authentication and the presence fan-out to contacts, costs about
  **7–8 ms of CPU**.

### 2.5 Group fan-out
- **Quiet, one sender at a time.** 50 users posted only to their 50-member group, 1.5–1.7 messages/s.
  - CPU per message: **~27–30 ms of server CPU per 50-member message**, i.e. ~0.55–0.6 ms per recipient socket.
  - Latency: POST p50 32–38 ms and p95 77–100 ms. Delivery p50 29–32 ms.
  - Deflate: switching it off saved ~10 % (29.8 → 26.6 ms per message).
  - Same POST with nobody online: ~18 ms.
- **Where the per-recipient cost is.** A microbenchmark puts building and serialising one event (`_msg_out` →
  `model_dump` → `json.dumps`) at only **18 µs**, or 5 µs if built once and the envelope spliced in. The rest, about
  0.5 ms, is the socket send path: Starlette `send_json` → uvicorn → websockets frame (→ deflate) → transport write.
- **Under saturation.** 200 users posting only to their 50-member groups:
  - The server topped out at 1.1–1.8 messages/s with **~150–200 ms of CPU per message**. Queueing, pool waits,
    error paths and contention multiply the quiet cost.
  - POST p50 was 0.15–2.2 s and p95 3–15 s, because the fan-out is awaited inside the POST, and the POST holds a
    pool connection while it runs (its second checkout, `_member_ids`).
  - 503s appeared from pool timeouts, and WebSocket handshakes failed with HTTP 500 (R7).

### 2.6 Reconnect storm (server restart or deploy)
- **Setup.** 600 phones reconnect within 5 s, each socket followed by the 8-GET start-up burst: 4 800 requests at
  ~14 ms each.
- **Result.** After 70 s, 245 of the 600 bursts had finished, with burst p50 at 72 s. There were no errors, just a
  long queue.
- **Scaled up.** 10 000 phones would mean ~10–20 minutes of degraded service on one core.
- **Why it is worse than it needs to be.** Both apps reconnect on a fixed 1, 2, 4, 8, 15 s back-off **without
  jitter**, so phones come back in synchronised waves. See R5.

A wider storm compounded this:
- **Setup.** 1 100 sockets in 30 s, including 600 start-up bursts, i.e. ~160 req/s offered.
- **What went wrong.** The pool emptied, and **671 WebSocket handshakes then crashed in the error handler** (R7).
- **The cost of each crash.** Each crash logs a chained traceback of ~40 frames. Python 3.13's caret rendering
  re-parses source lines with `ast.parse`, so each costs ~7 ms of CPU: 4.7 s of the profiled run went to
  formatting tracebacks.
- **The result.** An error path that should be cheap made the overload worse: throughput fell to 22 req/s at
  29 ms of CPU per request. R7 is a capacity fix, not only a tidy-up.

### 2.7 Sign-up and seeding through the API
- **Sign-ups.** **29.5 complete sign-ups/s**, each being start, verify, profile and device keys (4 calls), with
  16 in flight. p95 was ≤ 260 ms per call.
- **Connection requests.** 62 requests/s.
- **The per-address limit.** The sign-in limit is 20 per 5 min per client address (per IPv6 /64). It decides what
  a carrier-grade-NAT address can do (§4.3), not what the server can do.

### 2.8 Sweeper (every 30 s) on a big database — `sweeper_bench.py`
- **Size.** 300 000 users, 1 000 000 messages, 333 000 group messages, 300 000 calls, 300 000 attachments,
  30 000 verify rows.
- **Time.** `sweep_once` took a **median of 62 ms per pass**. Every scheduled-delivery and expiry query uses its
  index.
- **The one full scan.** The verification retention purge (`routers/verify.py` `purge`) joins users to
  verify_state on `coalesce(last_seen, created_at)`. It is a parallel seq scan of `users`, 53 ms at 300 k users,
  every 30 s, and it grows linearly. It is harmless now. Run it hourly or daily rather than every pass.

### 2.9 Two workers + Redis on the same 2-core box (DO2's bus)
- **Setup.** 220 active users, split across workers on ports 8205 and 8206, one Redis.
- **Result.** **67 req/s with two workers vs 75.7 with one.** Combined server CPU was the same (~65 %), because the
  harness, PostgreSQL and other tenants already used the second core.
- **Cost of the bus.** Server CPU per request rose by ~18 % (8.3 → 9.7 ms: bus publishing, plus two sweepers),
  plus ~135 MB for the second process.
- **Correctness.** Cross-worker delivery worked: typing 140 sent / 140 received, 99.8 % of messages delivered.
- **Conclusion.** Workers only help when there are free cores. Measure scaling on a ≥ 4 vCPU staging machine, with
  the harness on another machine.

---

## 3. Bottlenecks, in the order you hit them

**B1 — CPU of the single process.** It is reached at ~60–75 req/s per process, or less with large groups or many
groups per person.

**B2 — The DB connection pool, before the CPU limit.**
- With the default pool of 5 + 10, the process stalled at ~50 % CPU.
- Most of its connections sat **"idle in transaction"**: held by requests that were waiting for the event loop,
  while PostgreSQL itself was nearly idle.
- 30 + 10 gave +23 % throughput and a 4× lower p50 at the same load.
- When the loop really is saturated, requests time out after `DB_POOL_TIMEOUT` with 503 "trouble reaching its
  database". That is misleading: the database is fine.

**B3 — Queries per request**, worst of all `GET /api/groups`. It runs on every app start and reconnect, at 4 queries
per group: a person in 50 groups costs ~205 queries and ~0.1 s of the only core.

**B4 — Group fan-out.**
- About 0.55 ms of CPU per recipient socket, mostly the socket send path. A 50-member message costs ~30 ms of CPU,
  which is 3–4 ordinary requests.
- The fan-out runs sequentially, inside the sender's POST, holding a DB connection. Under saturation that turns
  into seconds.

**B5 — Memory per socket** (permessage-deflate).

**B6 — Reconnect storms.** The start-up burst plus synchronised back-off.

**Not bottlenecks** at these sizes:
- PostgreSQL CPU: ≤ 30 % of one core at peak.
- Crypto checks: only at device registration.
- JSON: < 1 %.
- The websockets library itself: < 0.5 %.
- The sweeper: 62 ms per 30 s at 300 k users.

### Recommendations

| # | change | owner | expected effect |
|---|---|---|---|
| R1 | `GET /api/groups`: get member counts, last ids and unread counts with one GROUP BY query each, as `/api/conversations` already does. Also trim `POST /api/messages` (12 statements). | DO1 / server | Start-up burst roughly −30–50 % CPU for people in many groups. |
| R2 | `DB_POOL_SIZE` 20–30 per process, keeping replicas × (size + overflow) + 10 ≤ PG `max_connections`. Release the session before fanning out. | DO1 / DO2 | +20 % throughput, far lower p50. |
| R3 | Group fan-out: release the DB session before fanning out, and fan out after the commit in a task, so the POST returns at once. Serialising once and splicing envelopes saves only ~13 µs per recipient. The real per-recipient cost is the ASGI → websockets send path (~0.5 ms), so batch sends, or later move fan-out to a dedicated socket service. | DO1 / DO2 | POST latency independent of group size; no pool connection held during fan-out. |
| R4 | Add `--ws-per-message-deflate false` to the uvicorn CMD in `server/Dockerfile`. The payload is base64 ciphertext, so compression buys almost nothing. | DO1 / Dockerfile owner | Memory per socket 240 KB → 60 KB. |
| R5 | Add ±50 % random jitter to the WebSocket reconnect back-off: Android `HeyViewModel.kt` ≈ line 2874, iOS `Core/Net/Live.swift` ≈ line 341. Consider one `/api/sync` call instead of the eight-GET burst. | Android core / iOS core / server | Restart recovery spread out instead of in waves. |
| R6 | Shed load early. When the loop is saturated, answer 503 + `Retry-After` at admission (a cap on concurrent requests per process) instead of letting requests queue for `DB_POOL_TIMEOUT`. | DO1 | Predictable failure instead of 10 s waits. |
| R7 | `errors.py` `_db_down` crashes on WebSocket scopes (`'WebSocket' object has no attribute 'method'`), so handshakes answer 500. Use `getattr(request, "method", "WS")`. | DO1 / errors.py owner | Clean close instead of a 500. |
| R8 | Optional: uvloop + httptools (`uvicorn[standard]`). Not measured here: the venv is shared and both are absent in production too. | DO1 | Typically −10–20 % CPU per request in FastAPI apps. Measure on staging. |

---

## 4. Sizing guide

### 4.1 What one person costs
Assume a chatty peak hour carrying 10 % of a day's traffic. One daily active person then makes:

| activity per day | requests |
|---|---|
| 60 messages sent, with key fetches amortised | ~80 |
| 30 chat opens with read receipts | ~60 |
| 20 app opens or reconnects × 8-GET burst | ~160 |
| refreshes | ~20 |
| **Total** | **≈ 320 requests/day** |

That is ≈ **32 requests in the peak hour**, or about 0.009 req/s.

With the costs measured above (~10 ms of server CPU per request with the current code, and a 60 % CPU target):

| resource | rule of thumb (current code) | after R1–R4 (estimate) |
|---|---|---|
| **1 vCPU = 1 server process** | ~60 req/s → **~5 000–8 000 daily active people**, ~2 000–3 000 of them online at peak | roughly 1.5–2× |
| **RAM per process** | ~110 MB base (+ ~1 GB once face/ID verification has loaded its models) + **240 KB per open socket** (60 KB with deflate off) | 1 GB ≈ 4 000 sockets now, ≈ 15 000 with deflate off |
| **PostgreSQL** | ~1 PG vCPU per 4 app processes (PG CPU ≈ ¼ of app CPU throughout). 2 GB RAM is plenty up to ~1 M users (sweeper 62 ms at 300 k users). | same |
| **Connections** | replicas × (DB_POOL_SIZE + DB_MAX_OVERFLOW) + 10 ≤ `max_connections` (100 by default) | same |

People in big or many groups cost more: each 50-member group message costs ~30 ms of CPU when the server is quiet,
and much more near saturation. For a community-heavy user base, count each group message as ~4 requests.

### 4.2 When to add what
- **Add a worker or replica** (with `REDIS_URL`, docs/SCALING.md) when **any** of these hold:
  - a process sits above **60 % CPU** for 10 minutes at peak;
  - **p95 of POST /api/messages > 300 ms**;
  - you see 503s from the pool.
- **Give each worker its own vCPU.** On a 2-core box the second worker gained nothing (§2.9).
- **Add PostgreSQL CPU or RAM** when PG CPU is consistently above 50 % of its cores, or when the 30 s sweeper pass
  exceeds 1 s. Neither happened in any test here.
- **Raise DB_POOL_SIZE before adding workers** when pg_stat_activity shows the pool full of "idle in transaction"
  while CPU is below 60 %. That is B2.
- **Add memory** when RSS per process approaches the container limit. Count 240 KB per connected phone, or 60 KB
  after R4.

### 4.3 Carrier-grade NAT
- **The limit.** Sign-in is limited to 20 per 5 minutes per address (per IPv6 /64), and `POST /api/requests`
  shares that limit.
- **Who hits it.** On mobile networks that put thousands of phones behind one IPv4 address (common in India),
  that is a ceiling on a launch-day sign-up wave from one carrier, not a server limit.
- **What to do.** Watch the 429s on `/api/auth/*` at launch.

---

## 5. Running the harness against a staging server

**Never against production or real people.** It creates fake accounts and floods the server.

1. **Server.** On staging, run with `HEY_ENV=development` and `DEMO_OTP=true`. Give it its own PostgreSQL
   database whose name contains `staging`, `load` or `test`.
2. **Machines.** Put the harness on **another machine** with at least 2 vCPUs. The harness costs 25–50 % of a core
   at 200 users, and it should not compete with the server.
3. **Seed.** Choose one:
   - **Through the API.** Small N only. The per-address sign-in limit allows about 20 sign-ups per 5 minutes from
     one harness address, because the loopback trick works only on the server's own machine:
     `python tools/load/seed.py --mode api --server https://staging.example --users 15 --out seed.json`.
   - **On the staging host itself, test database only.** Use the server's env:
     `DATABASE_URL=… SECRET_KEY=… python tools/load/seed.py --mode db --users 5000 --big-groups 20 --out seed.json --server https://staging.example`.
     Then copy `seed.json` to the harness machine. It holds tokens for the fake accounts only, so delete it
     afterwards.
4. **Run.** Pass the server's pid (and `--pg-db`) only when the harness runs on the server's machine; otherwise
   read CPU from your monitoring (`/metrics`):

   ```
   python tools/load/run.py --seed seed.json --server https://staging.example --active 200 --idle 2000 \
       --idle-no-burst --think 5 --duration 300 --allow-long --no-time-guard --out run.json
   ```

   - Step `--active` up: 50, 100, 200, 400…
   - The knee is where p95 of `POST /api/messages` passes 300 ms or errors appear.
   - Other scenarios use the same command with different flags:
     - one action only: `--only group_text --group-pick largest`
     - a reconnect storm: `--idle 2000 --ramp 5`
     - no compression: `--ws-compression none`
     - several workers without a load balancer: `--server URL1,URL2 --pid PID1,PID2`
5. **Profile.** Run on the server host. `LOAD_PROFILE=1 tools/load/serve.sh start` writes the profile of a local
   copy to `/tmp/do5/profile.txt`. For memory, use `LOAD_PROFILE_MODE=memory`.
6. **Cost tables.** `querycount.py` and `sweeper_bench.py` need only a PostgreSQL they may create and drop a test
   database in.

On the team machine, wrap every session in `flock -o /tmp/load.lock …` (`-o`: the server must not inherit the
lock), keep each run ≤ 2 min, and stop the server afterwards (`tools/load/serve.sh stop`).

---

*Measured 22 Dec 2026, night 3, by DO5, against the live working tree. Each JSON report records HEAD and a hash of
the uncommitted server diff. The runs above were on HEAD f2b3b7c → 6db4f9b, plus the night-3 edits by DO1, DO2 and
DO4 in progress.*
