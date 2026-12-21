# tools/load — Hey load and capacity harness (TEST ONLY)

Method, results, bottlenecks and the sizing guide: **docs/CAPACITY.md**. Never point any of this at a server with
real people on it.

```
tools/load/serve.sh reset-db && tools/load/serve.sh start          # local server, PostgreSQL hey_do5, port 8205
eval "$(tools/load/serve.sh env)"                                   # DATABASE_URL / SECRET_KEY for --mode db
python tools/load/seed.py --mode db  --users 1200 --out /tmp/do5/seed.json     # fast, test databases only
python tools/load/seed.py --mode api --users 100  --out /tmp/do5/seed.json     # the real sign-up path (DEMO_OTP)
python tools/load/run.py --seed /tmp/do5/seed.json --active 100 --idle 200 --idle-no-burst --think 5 \
    --duration 80 --pid $(cat /tmp/do5/server.pid) --pg-db hey_do5 --out /tmp/do5/run.json
tools/load/serve.sh stop
```

| file | purpose |
|---|---|
| `heyload.py` | shared code: graph, seed file, metrics, /proc + pg_stat_activity samplers; protocol from `server/tools/e2e_peer.py` |
| `seed.py` | users with real keys, connections, groups (`--mode api` / test-only `--mode db`, `--big-groups`) |
| `run.py` | simulated people; `--only`, `--mix`, `--group-pick largest`, `--ws-compression none`, `--server A,B` |
| `serve.sh` | throwaway server like the Dockerfile's; `LOAD_PROFILE=1` (+ `LOAD_PROFILE_MODE=cprofile|memory|sample`) |
| `profile_server.py` | stdlib profilers for the server |
| `querycount.py` | SQL statements / checkouts / CPU per endpoint, in-process |
| `sweeper_bench.py` | one sweeper pass on a big synthetic database |
| `repro_ws_db_down.py` | reproduction: a pool timeout during a WebSocket handshake crashes the error handler |

On the shared team machine: `flock -o /tmp/load.lock …` around every session, runs ≤ 2 min (run.py enforces 120 s),
none between 07:00 and 08:00 IST (run.py refuses), stop the server when done.
