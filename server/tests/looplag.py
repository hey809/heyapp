"""Night 5 (C7): is something holding the event loop?  Two helpers, used by tests/test_perf_n5_c7_*.py. This file is
their ONE home: tools/load/loopscan.py (the same probe inside a real server) imports them from here and has no copy.

One event loop serves every request and every socket of a Hey server process. A handler that does file work, hashing,
image work or a synchronous network call directly in `async def` code stops ALL of them for as long as it runs: a
60 MB upload written with `write_bytes` freezes every other person's chat for the length of the write.

1. `LoopLag`: the probe. A task on the loop under test sleeps `interval` over and over and measures how LATE each
   wake-up is. On a free loop it wakes on time; while something blocks the loop it cannot run at all, so the lateness
   of the next tick is the length of the block. Use it to FIND blockers and to put a number on them:

       async with LoopLag() as lag:
           await operation()
       print(lag.max_ms, lag.late(10))          # worst hold of the loop, ticks more than 10 ms late

   It measures wall-clock time, so a regression test must only ever assert its "blocked" side (a block of N ms shows
   as at least about N ms of lag, however busy the machine); never assert "lag was small" in a test.

2. `LoopThreadSpy`: the regression guard, with no clock in it. It wraps a blocking function (Path.write_bytes, a
   fake Twilio client, os.scandir ...) and records, per call, whether the calling thread was running an event loop.
   Work handed to a worker thread (`asyncio.to_thread`, `run_in_threadpool`) runs where there is NO running loop, so
   "this was never called on a loop thread" is exact and cannot flake:

       spy = LoopThreadSpy(monkeypatch)
       spy.watch(pathlib.Path, "write_bytes")
       client.post("/api/attachments", ...)
       assert spy.off_loop("write_bytes") and not spy.on_loop("write_bytes")
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

APP_DIR = str(Path(__file__).resolve().parents[1] / "app")


def on_loop_thread() -> bool:
    """True when the calling thread is running an asyncio event loop right now (so blocking here blocks the loop)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def app_caller(skip: int = 2) -> str:
    """'routers/attachments.py:133 upload': the innermost frame of server/app on the stack ('' if there is none)."""
    frame = sys._getframe(skip)  # noqa: SLF001
    while frame is not None:
        name = frame.f_code.co_filename
        if name.startswith(APP_DIR):
            return f"{name[len(APP_DIR) + 1:]}:{frame.f_lineno} {frame.f_code.co_name}"
        frame = frame.f_back
    return ""


class LoopLag:
    """How late a periodic task fires on the running loop: the probe. See the module docstring."""

    def __init__(self, interval: float = 0.002, clock=time.perf_counter) -> None:
        self.interval, self.clock = interval, clock
        self.lags: list[float] = []  # seconds late, one per tick
        self._task: asyncio.Task | None = None

    async def _run(self) -> None:
        clock, interval = self.clock, self.interval
        due = clock() + interval
        while True:
            await asyncio.sleep(interval)
            now = clock()
            self.lags.append(max(0.0, now - due))
            due = now + interval

    def start(self) -> "LoopLag":
        self._task = asyncio.get_running_loop().create_task(self._run(), name="loop-lag-probe")
        return self

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def __aenter__(self) -> "LoopLag":
        return self.start()

    async def __aexit__(self, *exc) -> None:
        # one more tick, so a block that ended exactly when the operation returned is still counted
        await asyncio.sleep(self.interval)
        await asyncio.sleep(0)
        await self.stop()

    def reset(self) -> None:
        self.lags.clear()

    @property
    def max_ms(self) -> float:
        return 1000 * max(self.lags, default=0.0)

    @property
    def total_ms(self) -> float:
        """All lateness added up: roughly how long the loop was held in total."""
        return 1000 * sum(self.lags)

    def late(self, ms: float) -> int:
        """Ticks that fired more than `ms` late."""
        return sum(1 for lag in self.lags if lag * 1000 > ms)

    def summary(self) -> dict:
        return {"ticks": len(self.lags), "max_ms": round(self.max_ms, 2), "total_ms": round(self.total_ms, 2),
                "late_5ms": self.late(5), "late_50ms": self.late(50)}


class LoopThreadSpy:
    """Records, for every call of a watched blocking function, whether it ran on an event-loop thread.

    `calls` is the clock-free record tests assert on. `held` adds up, per (function, app line), the calls made ON a
    loop thread and how long they took: tools/load/loopscan.py prints it to say what blocked the loop and from where
    (`keep_calls=False` there, so a long-running server does not grow a list)."""

    def __init__(self, monkeypatch=None, keep_calls: bool = True) -> None:
        self.monkeypatch = monkeypatch
        self.keep_calls = keep_calls
        self.calls: list[tuple[str, bool, str]] = []  # (label, on a loop thread?, app caller)
        self.held: dict[tuple[str, str], list[float]] = {}  # (label, app caller) -> [calls, total s, longest s]
        self._undo: list[tuple[object, str, object]] = []

    def wrap(self, fn, label: str | None = None):
        """`fn`, recording each call. For fakes handed to the code under test (a fake SMS client, say)."""
        label = label or getattr(fn, "__name__", "call")

        def spy(*args, **kwargs):
            loop = on_loop_thread()
            who = app_caller()
            if self.keep_calls:
                self.calls.append((label, loop, who))
            if not (loop and who):
                return fn(*args, **kwargs)
            t0 = time.perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                took = time.perf_counter() - t0
                row = self.held.setdefault((label, who), [0, 0.0, 0.0])
                row[0] += 1
                row[1] += took
                row[2] = max(row[2], took)

        spy.__name__ = getattr(fn, "__name__", "spy")
        return spy

    def watch(self, owner, name: str, label: str | None = None) -> None:
        """Replace `owner.name` with a recording wrapper (undone by monkeypatch, or by `close()` without one)."""
        real = getattr(owner, name)
        wrapped = self.wrap(real, label or name)
        if self.monkeypatch is not None:
            self.monkeypatch.setattr(owner, name, wrapped)
        else:
            self._undo.append((owner, name, real))
            setattr(owner, name, wrapped)

    def close(self) -> None:
        while self._undo:
            owner, name, real = self._undo.pop()
            setattr(owner, name, real)

    def on_loop(self, label: str | None = None, app_only: bool = True) -> list[str]:
        """Callers (inside server/app unless app_only=False) that ran the function ON an event-loop thread."""
        return [who or "(outside app)" for lab, loop, who in self.calls
                if loop and (label is None or lab == label) and (who or not app_only)]

    def off_loop(self, label: str | None = None) -> int:
        """How many calls ran on a worker thread (no running loop)."""
        return sum(1 for lab, loop, _ in self.calls if not loop and (label is None or lab == label))

    def held_rows(self) -> list[dict]:
        """`held` as rows, the longest total first."""
        rows = [{"call": k[0], "at": k[1], "n": int(v[0]), "total_ms": round(1000 * v[1], 3), "max_ms": round(1000 * v[2], 3)}
                for k, v in self.held.items()]
        return sorted(rows, key=lambda r: -r["total_ms"])

    def clear(self) -> None:
        self.calls.clear()
        self.held.clear()
