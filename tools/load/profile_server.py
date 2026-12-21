#!/usr/bin/env python3
"""Run the Hey server under a tiny sampling profiler (standard library only) and say where its CPU goes.

A background thread looks at the event-loop thread's stack every --interval ms (sys._current_frames) and counts:
  * idle samples (the loop waiting in selectors/epoll: nothing to do),
  * busy samples by LAYER — the innermost frame that belongs to a known package: sqlalchemy, asyncpg, pydantic,
    fastapi/starlette, uvicorn/h11 (HTTP parsing), websockets, json, nacl, the app itself, asyncio's own loop…,
  * busy samples by the innermost frame inside server/app/ (which endpoint/helper the work was for),
  * inclusive counts per function (anywhere on the stack).
On exit (SIGTERM/SIGINT — tools/load/serve.sh stop) it writes the table to --out.

Used by `LOAD_PROFILE=1 tools/load/serve.sh start`. Overhead is a few per cent at a 5 ms interval. TEST TOOL.
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from collections import Counter
from pathlib import Path

SERVER = Path(__file__).resolve().parents[2] / "server"

LAYERS = [  # (substring of the file path, layer) — first match from the innermost frame outwards wins
    ("/sqlalchemy/", "sqlalchemy (ORM/core, Python side)"),
    ("/asyncpg/", "asyncpg (driver)"),
    ("/pydantic", "pydantic (validation/serialisation)"),
    ("/fastapi/", "fastapi (routing, dependencies, encoders)"),
    ("/starlette/", "starlette (requests, responses, multipart)"),
    ("/multipart/", "python-multipart (uploads)"),
    ("/h11/", "h11 (HTTP parsing)"),
    ("/uvicorn/", "uvicorn"),
    ("/websockets/", "websockets (frames)"),
    ("/json/", "json (stdlib)"),
    ("/nacl/", "nacl (Ed25519 checks)"),
    ("/jwt/", "PyJWT (token decode)"),
    ("/anyio/", "anyio"),
    (str(SERVER / "app"), "app code (Hey itself)"),
    ("/asyncio/", "asyncio event loop"),
    ("/logging/", "logging"),
]


def layer_of(stack: list[tuple[str, str, int]]) -> str:
    for filename, _func, _line in stack:  # innermost first
        for sub, name in LAYERS:
            if sub in filename:
                return name
    return f"other ({Path(stack[0][0]).name})" if stack else "other"


class Sampler(threading.Thread):
    def __init__(self, target_ident: int, interval: float) -> None:
        super().__init__(daemon=True, name="hey-profiler")
        self.target, self.interval = target_ident, interval
        self.running = True
        self.total = self.idle = 0
        self.layers: Counter = Counter()
        self.app_frames: Counter = Counter()
        self.inclusive: Counter = Counter()
        self.endpoints: Counter = Counter()
        self.out: str | None = None

    def run(self) -> None:
        app_dir = str(SERVER / "app")
        last_dump = time.monotonic()
        while self.running:
            time.sleep(self.interval)
            if self.out and time.monotonic() - last_dump > 10:  # also every 10 s: a kill -9 loses nothing
                last_dump = time.monotonic()
                try:
                    Path(self.out).write_text(self.report(), encoding="utf-8")
                except OSError:
                    pass
            frame = sys._current_frames().get(self.target)
            if frame is None:
                continue
            stack = []
            f = frame
            while f is not None:
                stack.append((f.f_code.co_filename, f.f_code.co_name, f.f_lineno))
                f = f.f_back
            self.total += 1
            leaf_file, leaf_func, _ = stack[0]
            if leaf_func in ("select", "poll", "_run_once") and "selectors" in leaf_file:
                self.idle += 1
                continue
            if leaf_func == "select" and leaf_file.endswith("selectors.py"):
                self.idle += 1
                continue
            self.layers[layer_of(stack)] += 1
            app = next(((fn, fu, ln) for fn, fu, ln in stack if fn.startswith(app_dir)), None)
            if app:
                self.app_frames[f"{Path(app[0]).relative_to(SERVER)}:{app[1]}"] += 1
            outer_app = next(((fn, fu) for fn, fu, _ in reversed(stack) if fn.startswith(app_dir)), None)
            self.endpoints[f"{Path(outer_app[0]).relative_to(SERVER)}:{outer_app[1]}" if outer_app else "(no app frame: framework/HTTP/loop)"] += 1
            for key in {f"{Path(fn).name}:{fu}" for fn, fu, _ in stack}:
                self.inclusive[key] += 1

    def report(self) -> str:
        busy = max(1, self.total - self.idle)
        out = [f"samples {self.total}, idle {self.idle} ({100 * self.idle / max(1, self.total):.0f}%), busy {busy}",
               "", "BUSY time by layer (innermost known frame):"]
        out += [f"  {100 * n / busy:5.1f}%  {k}" for k, n in self.layers.most_common()]
        out += ["", "BUSY time by outermost app frame (≈ which endpoint / task):"]
        out += [f"  {100 * n / busy:5.1f}%  {k}" for k, n in self.endpoints.most_common(30)]
        out += ["", "BUSY time by innermost app frame:"]
        out += [f"  {100 * n / busy:5.1f}%  {k}" for k, n in self.app_frames.most_common(30)]
        out += ["", "Inclusive (function anywhere on the stack), top 60:"]
        out += [f"  {100 * n / busy:5.1f}%  {k}" for k, n in self.inclusive.most_common(60)]
        return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8205)
    ap.add_argument("--interval", type=float, default=5.0, help="ms between samples")
    ap.add_argument("--out", required=True)
    ap.add_argument("--mode", choices=("cprofile", "sample", "memory"), default="cprofile",
                    help="cprofile (default): deterministic, CPU time per function, unbiased by the GIL but inflates "
                         "call-heavy code by its overhead. sample: the stack sampler above — cheap, but a sampling "
                         "thread only sees the loop thread where it releases the GIL (I/O syscalls), so it over-counts "
                         "socket writes and epoll; use it for 'which endpoint', not 'which layer'.")
    args = ap.parse_args()
    os.chdir(SERVER)
    sys.path.insert(0, str(SERVER))
    import uvicorn  # noqa: PLC0415

    # uvicorn re-raises SIGTERM after its graceful shutdown, with the handler that was there before it started; make
    # that handler ours, so the re-raise becomes a SystemExit and the `finally` below still writes the report.
    import signal  # noqa: PLC0415

    def _exit(*_a):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, _exit)
    run = lambda: uvicorn.run("app.main:app", host=args.host, port=args.port, log_level="warning",  # noqa: E731
                              ws_max_size=1048576, timeout_graceful_shutdown=3)
    if args.mode == "memory":
        # tracemalloc: every 10 s, the top allocation sites (grouped by file:line, 3 frames) to --out
        import tracemalloc  # noqa: PLC0415

        tracemalloc.start(3)

        def dump_loop():
            while True:
                time.sleep(10)
                snap = tracemalloc.take_snapshot()
                stats = snap.statistics("traceback")
                total = sum(st.size for st in stats)
                lines = [f"traced {total / 1e6:.1f} MB in {len(stats)} sites"]
                for st in stats[:25]:
                    lines.append(f"{st.size / 1e6:8.2f} MB {st.count:8d} blocks")
                    lines += [f"      {fr.filename.split('site-packages/')[-1]}:{fr.lineno}" for fr in st.traceback]
                by_file = Counter()
                for st in snap.statistics("filename"):
                    by_file[st.traceback[0].filename.split("site-packages/")[-1]] += st.size
                lines.append("by file:")
                lines += [f"{v / 1e6:8.2f} MB  {k}" for k, v in by_file.most_common(20)]
                Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")

        threading.Thread(target=dump_loop, daemon=True).start()
        run()
        return 0
    if args.mode == "cprofile":
        import cProfile  # noqa: PLC0415

        # CPU time, not wall time: on a loaded machine a wall-clock profile charges every preemption to whatever C
        # call was running (socket send() looked like 40 % of the server — it was the scheduler, not the server).
        prof = cProfile.Profile(time.process_time)
        prof.enable()
        try:
            run()
        finally:
            prof.disable()
            prof.dump_stats(args.out + ".pstats")
            Path(args.out).write_text(cprofile_report(args.out + ".pstats"), encoding="utf-8")
        return 0
    sampler = Sampler(threading.get_ident(), args.interval / 1000)
    sampler.out = args.out
    sampler.start()
    try:
        run()
    finally:
        sampler.running = False
        Path(args.out).write_text(sampler.report(), encoding="utf-8")
    return 0


def cprofile_report(path: str) -> str:
    """Own CPU time (tottime) by layer — each function's file mapped through LAYERS — then the top functions."""
    import io  # noqa: PLC0415
    import pstats  # noqa: PLC0415

    st = pstats.Stats(path)
    by_layer: Counter = Counter()
    total = 0.0
    idle = 0.0
    for (filename, _line, func), (_cc, _nc, tt, _ct, _callers) in st.stats.items():
        total += tt
        if func in ("<method 'poll' of 'select.epoll' objects>", "<method 'select' of 'select.epoll' objects>") or \
                (filename == "~" and "epoll" in func):
            idle += tt
            continue
        layer = next((name for sub, name in LAYERS if sub in filename), None)
        if layer is None:
            if filename == "~":
                layer = "C builtins: " + func.split(" of ")[0].strip("<>")[:60]
            else:
                layer = f"other ({Path(filename).name})"
        by_layer[layer] += tt
    busy = max(1e-9, total - idle)
    out = [f"profiled CPU {total:.1f} s, of which waiting in epoll {idle:.1f} s; busy {busy:.1f} s", "",
           "BUSY own time by layer (cProfile tottime, grouped by file):"]
    out += [f"  {100 * v / busy:5.1f}%  {k}" for k, v in by_layer.most_common(40)]
    buf = io.StringIO()
    s2 = pstats.Stats(path, stream=buf)
    s2.sort_stats("tottime").print_stats(45)
    s2.sort_stats("cumulative").print_stats(70)
    return "\n".join(out) + "\n\n" + buf.getvalue()


if __name__ == "__main__":
    sys.exit(main())
