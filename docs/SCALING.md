# Running Hey as several workers (night 3)

**Short version.** Without `REDIS_URL` the server is one process, exactly as before: nothing new runs and nothing new
is imported. Set `REDIS_URL` and every worker process, on one machine or several, joins the others through Redis.
A message sent through worker A then reaches a socket held by worker B. Presence is the same on every worker. A revoked
token's sockets close on every worker. The load balancer needs **no sticky sessions**.

Three things are not shared until other owners add small hooks (§7): the HTTP rate limits, the sweeper's lease and the
Fun Room. Until then, run **one replica, or several with the caveats in §7**.

Code: `server/app/scale/` (the bus), `server/app/realtime.py` (the hub), `server/app/routers/ws.py` (sockets).
Tests: `server/tests/test_scale_n3_*.py`. Smoke test against running workers: `python -m app.scale.smoke` (§6).

---

## 1. Every piece of in-process state, and what happens to it

Found by searching `server/app` for module-level dicts/sets/deques, `lru_cache`, `global`, class-level state and
background tasks (night 3 tree).

| State | Where | Class | With several workers |
|---|---|---|---|
| Open sockets `user → {socket: device}`, phone token versions | `realtime.Hub.sockets`, `.phone_versions` | **must be shared** | Each worker keeps its own sockets and a **replica** of where everyone else's are (§2). **Done.** |
| Who is online (`is_online`, `connected_devices`: presence, push skipping, "isn't online" on calls, abandoned-call check) | `Hub` | **must be shared** | Answered from local sockets plus the replica, still synchronous. **Done.** |
| Live events to a user (messages, receipts, typing, call events, WebRTC `signal`, contacts/groups changed…) | every `hub.send*` caller | **must be shared** | Sent locally, plus one bus message per worker that holds the user. **Done.** |
| Closing sockets (sign out everywhere, device removed, re-registered identity, suspension, wipe, account deleted) | `Hub.close_*` | **security: must reach every worker** | Broadcast to every worker. The replica is not trusted for this. **Done.** |
| Sockets waiting for their auth frame, per address (cap 20) and in total (cap 500) | `ws._pending` | per-address cap **should be shared**; the total protects *this process's* memory and file descriptors | Per address: counted in Redis across workers (stale slots free themselves after 60 s). Total: stays per process, on purpose. **Done.** The address is now the IPv6 /64 (`security.client_key`), see §8. |
| Typing / Fun Room budgets per socket | `ws._Budget` | per connection | Lives and dies with the socket, so nothing to share. |
| HTTP rate limits: sign-in per address, codes and guesses per phone number, reports, recovery, uploads, link checks, admin login | `security._Window.hits` and its instances in `security.py`, `attachments.py`, `links.py`, `admin.py` | **must be shared** (otherwise N workers allow N× the attempts) | The shared counter exists (`scale.shared_hit`, tested). The limiter must call it: **request to SEC1** (§7.1). |
| Sweeper (scheduled delivery, disappearing messages, SOS warn/wipe, suspended sockets, stale/abandoned calls, blob purge, verify purge) | `lifecycle.run_sweeper`, started in `main.lifespan` | **one worker at a time** | Every worker runs it today. Scheduled delivery is claimed with a conditional UPDATE, so it is safe. The other jobs can repeat work or send a notification twice. A lease exists (`scale.lead`, tested). The sweeper must use it: **request to DO1** (§7.2). |
| Abandoned-call clock `call → first sweep nobody was online` | `lifecycle._nobody_since` | per sweeper | Correct once only the lease holder sweeps. The lease moves at most every 90 s, and then the 180 s clock starts again: a call is ended up to one interval later, never early. |
| Orphan-blob pass time | `lifecycle._last_orphan_pass` | per sweeper | Same as above. |
| Ring timeout task (45 s) | `routers/calls._ring_timeout` | per worker that took the call | If that worker dies, `end_stale_calls` ends the call on a later sweep. Fine. |
| Fun Room positions `group → user → (x, y, emote)` | `world.World.rooms` | **per worker** | Each worker sees only the room members whose socket it holds. Two people on different workers don't see each other in the room. See §7.3. |
| APNs JWT, FCM access token, HTTP/2 clients, push tasks | `push.APNs`, `fcm.FCM` | per-process caches | Fine. Each worker signs and keeps its own (APNs allows a new JWT at most every 20 min per key, and each worker reuses its own for 50 min). |
| Twilio client, last SMS failure (`/api/health`) | `sms._client`, `_last_failure` | per process | Health shows the worker that answered. Fine. |
| Last good sweep (`/api/health` "sweeper") | `lifecycle.last_sweep_ok` | per process | With the lease, a worker that is not the leader must not report "stalled". Covered in request §7.2. |
| Face/ID models (ONNX, ~40 MB on disk, ~1 GB when loaded) | `verify/face.py`, `ocr.py` `lru_cache` | per process | **Memory × workers.** Size the machines for it (§5). |
| Verification CPU semaphore (2 at a time) | `routers/verify._cpu` | per process | 2 × workers checks at a time. Fine: one worker per container, CPU per container. |
| Name-matching memo caches | `verify/names.py` `lru_cache` | pure caches | Fine. |
| Admin sessions | DB (`Meta` epoch) | already shared | Fine. Signing out revokes on every worker. |
| Face guidance (pose) state | DB (`VerifySession.state`) | already shared | Fine. Any worker can take the next frame. |
| Constant tables (countries, legal texts, regexes, score weights) | many | read-only | Fine. |

## 2. How the hub works across workers

- **Worker id.** Each process gets `host-pid-random` at start. A restarted worker is a new worker.
- **Channels.** `{prefix}:bus:all` is for every worker. `{prefix}:bus:w:<id>` is one worker's inbox. The prefix is
  `REDIS_PREFIX`, default `hey`.
- **Replica.** When the set of devices a user has open *on a worker* changes, that worker broadcasts the full set
  (`p`). Every other worker keeps `worker → user → devices`. `is_online` / `connected_devices` read local sockets plus
  this replica: no network round trip, still synchronous for every caller.
- **Sending.** `send(user)` delivers to local sockets, then queues one inbox message for each worker the replica says
  holds the user. `send_many(users)` sends **one bus message per worker**, not per user, so a 200-member group on 4
  workers costs ≤ 3 publishes. `send_envelopes` builds each remote device's own copy here (a function can't cross
  processes) and sends them together.
- **Closing** (`close_user`, `close_device`, `close_stale_phone`) is broadcast to every worker, so a replica that is
  a few ms behind can never leave a dead token's socket open.
- **Order.** Every outgoing bus message goes through one FIFO queue and one publisher task per worker, sent as a
  pipeline on one connection. Every other worker sees a worker's messages in the order they were made, so presence
  updates can't overtake each other.
- **Repair.** Every 5 s each worker broadcasts a digest (XOR of a hash per user entry, kept incrementally, O(1)). A
  worker whose replica differs asks for a snapshot (at most once per heartbeat). A lost or dropped message is
  repaired within ~5 s. A newcomer says `hello` and everyone sends it a snapshot. After a Redis reconnect a worker
  says `hello` again.
- **Death.** A worker not heard from for 15 s (3 heartbeats) is dropped. Users left with no socket anywhere get the
  normal offline handling: `last_seen`, then "offline" to contacts. This runs **once**, on the surviving worker with
  the smallest id. A clean shutdown sends `bye`, so the others forget it at once.
- **Redis down.** Local delivery goes on. Bus messages are dropped with one warning per outage, not a failed HTTP
  request (tested). Clients catch up when they reconnect and refresh, as they already do after any disconnect. The
  subscriber reconnects with back-off (0.5 → 5 s) and resyncs. Shared counters fall back to per-process counting,
  with one warning a minute. The lease returns False, so no periodic job runs on several workers at once.
- **Known races (milliseconds wide).** An event made in the instant between a user connecting on worker B and A's
  replica hearing of it misses that socket. That is the same as connecting just after the event in one process;
  apps fetch on (re)connect. "Online" and "offline" for one user reconnecting at the same instant on two workers can
  arrive in either order at a contact. The next presence change or refresh fixes it.

## 3. Running N workers

Requirements: Redis ≥ 6 (or any Redis-compatible server; **no Lua needed**) and the `redis` Python package ≥ 5.
That package is **only** needed with `REDIS_URL`. Without it and with `REDIS_URL` set, the server refuses to start,
with the `pip install` line to run.

```bash
# every worker gets the same .env plus:
REDIS_URL=redis://:<password>@redis-host:6379/0     # rediss:// for TLS
REDIS_PREFIX=hey                                     # optional; lets several deployments share one Redis
```

- **Docker (deploy/):** `COMPOSE_PROFILES=…,scale`, `REDIS_URL=redis://:<REDIS_PASSWORD>@redis:6379/0`,
  `HEY_REPLICAS=3`, then `docker compose up -d redis && sudo ./upgrade.sh` (docs/RUNBOOK.md "Scaling"). One uvicorn
  process per container. Caddy's `dynamic a hey 8000` + `least_conn` spreads requests and sockets.
- **One machine, no Docker:** run N uvicorn processes on N ports behind any proxy, or
  `uvicorn app.main:app --workers N` (each forked worker runs the app's lifespan and joins the bus).
- **Several machines:** the same, all pointing at one PostgreSQL and one Redis. Keep the clocks on NTP. Shared
  counters use wall-clock time, and every window except the 60 s pending-socket staleness is ≥ 1 minute.
- **Sticky sessions: not required.** HTTP is stateless (JWT + database). A socket can land on any worker, because
  events find it over the bus. Any worker can serve the next face-guidance frame, because its state is in the
  database. Least-connections balancing is a good default (sockets are long-lived).
- **Redis settings that matter:** `maxmemory-policy noeviction` is fine. Every key Hey writes has a TTL, and pub/sub
  holds no keys. Leave `client-output-buffer-limit pubsub` at its default (32mb/8mb/60s): a worker that falls that
  far behind is disconnected, reconnects and resyncs. No persistence is needed: nothing in Redis must survive a
  restart.
- **Upgrades:** a rolling upgrade (old and new replicas overlap) is exactly the multi-worker case. With `REDIS_URL`
  the overlap no longer splits live events between the old and new process.

## 4. What travels over Redis (per event)

| Action | Redis operations |
|---|---|
| A socket opens/closes (device set changes) | 1 PUBLISH to `all` |
| 1:1 message to someone on another worker | 1 PUBLISH per remote worker holding them (usually 1), plus the same for the sender's other devices |
| Group event to M members spread over W workers | ≤ W−1 PUBLISH (users batched per worker) |
| Heartbeat | 1 PUBLISH per worker per 5 s, plus a snapshot only on mismatch |
| Rate-limited request (after §7.1) | 1 MULTI (ZREMRANGEBYSCORE, ZADD, ZCARD, PEXPIRE), plus 1 ZREM if refused |
| Token-less socket handshake | 1 MULTI to take a slot, plus 1 ZREM when it authenticates or gives up |

## 5. Capacity math

Measured tonight on the shared 2-vCPU box, already at load average ~5 from 20 agents, so treat these as floors:

- **Hub over a real Redis 7, two hubs in ONE Python process** (so one core does both publishing and receiving):
  5 000 users' presence replicated in 0.76 s. **12 000 cross-worker 1:1 events/s** (400-byte payloads).
  **144 000 group socket deliveries/s** (200-member groups, batched). A heartbeat tick takes 0.1 ms. The Redis used
  < 1 MB.
- **Two real uvicorn workers + Redis + PostgreSQL 16** (`app.scale.smoke`): 12/12 cross-worker events delivered.
  Median 51–62 ms from the HTTP request to the event on the other worker's socket, **including** the request's own
  database work on the loaded box.
- Load profiles and per-worker request capacity are DO5's: see `docs/CAPACITY.md`.

Sizing rule of thumb (per worker = one process = one core):

- **Sockets.** Each worker holds its own sockets and one file descriptor per socket. **Measured: ~217 KB of RSS per
  open, authenticated, idle socket** (uvicorn 0.54 + websockets 15; 1 000 extra sockets took a worker from 105 MB to
  317 MB). So 10 000 sockets ≈ 2.1 GB on top of the baseline. With the face models loaded (~1 GB) in a 1.5 GB
  container (`HEY_MEM_LIMIT`), a worker has room for only **~2 000 sockets**. Size `HEY_MEM_LIMIT` as
  `1.2 GB + 0.22 MB × sockets per worker`, or add replicas. Docker's default `ulimit -n` (1 048 576) is plenty.
- **Replica memory.** ≈ 200 bytes per online user per worker. 100 000 online users ≈ 20 MB in every worker.
- **Bus traffic.** Messages/s × (1 + remote devices). At 1 000 messages/s with a sender and a recipient on other
  workers, that is ~2 000 publishes/s. One Redis does well over 100 000 small publishes/s, so Redis is not the limit
  for a long way. CPU per worker is: JSON encode and decode of each remote event costs about the same as sending it to
  a socket.
- **Heartbeats.** W workers × 1 publish / 5 s: negligible for any W you will run.
- **PostgreSQL connections.** Each worker's pool takes up to 15 (5 + 10 overflow). Keep `max_connections` >
  `15 × workers + 10`, or use PgBouncer (RUNBOOK "Scaling").
- **Face/ID checks.** Each worker loads the models (~1 GB the first time a check runs) and runs at most 2 at a time.
  Memory per worker is driven by this, not by sockets. Give each container ≥ 1.5 GB (`HEY_MEM_LIMIT`).
- **Where it stops scaling:** one Redis (all workers see all broadcasts, about one presence change per socket open or
  close) is fine to ~10⁵ socket changes/s. Beyond that, shard channels by user. That is far past any realistic Hey
  launch. The database stops scaling long before that.

## 6. Checking a deployment

```bash
# two DIFFERENT workers (ports or hosts, not the load balancer), started with DEMO_OTP=true — staging only:
python -m app.scale.smoke --a http://10.0.0.11:8000 --b http://10.0.0.12:8000 --pairs 6
#   A -> socket on B: 6/6 delivered; ms p50 50.7  max 69.0
#   B -> socket on A: 6/6 delivered; ms p50 61.5  max 88.1
redis-cli -a … pubsub channels 'hey:bus:*'     # one inbox per running worker, plus hey:bus:all
```

Each worker logs `realtime: worker <id> joined the bus (RedisBus)` at start. A dead worker is logged as
`worker <id> went silent; dropping its N users`.

Tests (`server/tests/`):

- `test_scale_n3_bus.py`: 17 cross-worker behaviours, run against the in-memory bus always, fakeredis if installed,
  and a real Redis if `REDIS_TEST_URL` is set. That covers delivery, presence, per-worker batching, per-device
  envelopes, closes, repair after loss, dead worker, clean shutdown, late joiner, Redis down, shared windows, slots
  and leases.
- `test_scale_n3_app.py`: the real app as worker A. An E2EE message sent over HTTP reaches the recipient's socket on
  worker B with that device's envelope. A connection request reaches B. An event from B reaches a real WebSocket on
  A. The pending-socket cap counts B's slots.
- The default mode is checked too: no bus, no tasks, and `redis` not imported at all.

## 7. What still needs one process (until these land)

1. **HTTP rate limits are per worker.** With N workers, sign-in attempts per address, SMS codes and guesses per phone
   number, reports, recovery, uploads, link checks and admin login are each N× the intended limit. Fix (requested from
   SEC1): `_Window` asks `scale.shared_hit` first and counts locally only when that returns None. **Until it lands,
   more than one replica weakens the SMS-cost and code-guessing limits by a factor of N. Treat that as a blocker for
   HEY_REPLICAS > 1 in production.**
2. **The sweeper runs on every worker.** Scheduled delivery is safe (claimed). SOS warnings, the suspended-socket
   close, stale and abandoned calls, and the blob purges can run twice at once, so "call ended" is sent twice and
   deletions race harmlessly. Fix (requested from DO1): run the pass only while `await scale.lead("sweeper", 90)` is
   true, use `hub.online_user_ids()` in `close_suspended`, and don't call a non-leader's health "stalled".
3. **Fun Room** (`world.py`): a room is split by worker. Fine for a launch, since the room is a small extra. To
   share it, move rooms into Redis hashes, or route each room's events through the bus as `send_many` already does.
   Owner: DO1 (world.py).
4. The `redis` package must be in the server image: `server/requirements-scale.txt` (requested; the Dockerfile
   already installs it when present). If `requirements.lock` is used instead, the lock must include `redis`.

## 8. Security notes

- Bus messages carry the same events the sockets carry (envelopes are ciphertext; metadata such as who messaged whom
  is visible to anyone who can read Redis). Treat Redis like the database: private network, `requirepass`,
  `rediss://` across machines. `deploy/` already sets a password and keeps Redis off the internet.
- Anyone who can PUBLISH to Redis can inject events into users' sockets and close them. That is the same trust as
  database write access. Don't share the Redis with untrusted tenants (`REDIS_PREFIX` separates deployments; it is
  not a security boundary).
- The pending-socket cap now counts an IPv6 client by its /64 (`security.client_key`, as the HTTP limits do since
  night 3). Counting single addresses let one /64 hold all 500 process-wide pending slots, which shut out everyone
  else's token-less handshake. There is a test for it.
