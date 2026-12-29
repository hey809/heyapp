import asyncio
import contextlib
import logging
import mimetypes
import time
from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from . import errors
from .bodyguard import BodyGuard
from .config import settings
from .db import SessionLocal, init_db
from .lifecycle import SWEEP_SECONDS, run_sweeper
from .fcm import fcm
from .push import any_configured as push_configured, apns
from .readiness import enforce_startup_safety, print_startup_banner
from .verify import store as verify_store
from .webheaders import WebHeaders
from .routers import admin, attachments, auth, calls, devices, geo, groups, keys, legal, links, messages, notifications, people, reports, sos, verify, ws

# Windows sometimes maps .js to text/plain in the registry, which stops browsers from running the web app.
mimetypes.init()
for _ext, _type in ((".js", "text/javascript"), (".mjs", "text/javascript"), (".css", "text/css"), (".wasm", "application/wasm"),
                    (".svg", "image/svg+xml"), (".onnx", "application/octet-stream"), (".ttf", "font/ttf"),
                    (".webmanifest", "application/manifest+json"), (".png", "image/png")):
    mimetypes.add_type(_type, _ext)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


# v8.0: the server will not serve a configuration that gives accounts away (DEMO_OTP=true outside development).
# At import, not in the lifespan: `uvicorn app.main:app` then prints one clear line and exits, instead of burying
# the reason in an asyncio task-group traceback. `python -m app.tools.ready` (READY-CHECK.bat) is the full check.
enforce_startup_safety()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Demo codes are allowed on a developer's machine — but never quietly. Every start, on stderr.
    print_startup_banner()
    errors.install_log_redaction()  # N2-W4: again, for log handlers set up after import
    await init_db()
    # v5.1: one background sweeper (scheduled delivery, disappearing messages, emergency wipe) every 30 s
    sweeper = asyncio.create_task(run_sweeper(SWEEP_SECONDS), name="hey-sweeper")
    try:
        yield
    finally:
        sweeper.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await sweeper
        await apns.drain()
        await apns.close()
        await fcm.close()  # v8.0: the Android (FCM) client


# v5: end-to-end encrypted (PROTOCOL.md). The server stores envelopes it cannot open.
# v5.1: disappearing messages, pins, scheduled messages, emergency wipe, link resolver (FEATURES-5.1.md).
# v5.2: App Store launch — APNs push, account deletion, reports + suspension, review accounts, /legal pages.
# v6.0.2: ID text read against the profile name line by line; relatives' lines excluded; expiry only from labelled dates.
# v6.1: privacy visibility settings (profile photo, last seen, about), avatar cache-busting.
# v6.0.1: server-led face guidance (POST /api/verify/face/pose), comfortable pose thresholds.
# v6.0: real face + ID verification on this server (VERIFICATION.md); client-set badges are gone.
# v7.0: Twilio Verify (replaces MSG91), phone validation, country detection, ID expiry fixes.
# v7.1: date of birth on the profile, one ID = one account, the same face on two accounts goes to the operator.
# v7.2: the ID decision is one score over independent signals (app/verify/decide.py) and the operator reviews what is
# left over on a website instead of a command line (/admin, app/routers/admin.py).
# v7.3: only IDs that carry a date of birth (an unreadable one is a retry, PAN is gone), the date of birth is part of
# a complete profile, identity recovery for the same person on a new number (POST /api/verify/recover), a view-once
# photo closed by a camera or a screenshot tells the sender, and /auth/start takes a login / signup intent.
# v8.0: store readiness (VERIFY-CONTRACT.md §8.0) — the Terms/Privacy checkbox is recorded (`terms_version` on
# /auth/verify, `terms_current` in /api/me, GET /api/legal/version), /legal/delete-account is the web page Google
# Play requires, and /legal/privacy + /legal/terms describe the product as actually built.
app = FastAPI(title="Hey API", version="8.0.0", lifespan=lifespan)
# Night 3 (N3-I1, app/bodyguard.py): refuse an unauthenticated or oversized body from its headers, before any of it is
# read. Starlette runs the middleware added LAST first, so the order a request meets is: RejectNul (added by
# errors.install, from the path alone) -> CORS -> BodyGuard -> the routes. Neither of the two outside it reads the
# body, so nothing is buffered before BodyGuard decides; CORS stays outside it so a browser can read its 401 / 413.
app.add_middleware(BodyGuard)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False, allow_methods=["*"], allow_headers=["*"])
errors.install(app)  # v8.0: every error a client can provoke answers with one sentence (app/errors.py)
# Night 5 (N5-B8-1, app/webheaders.py): the browser security headers, from the server itself and not only from the
# proxy. Added last, so it is outermost and also covers what the layers above answer on their own.
app.add_middleware(WebHeaders)

app.include_router(auth.router)
app.include_router(geo.router)
app.include_router(people.router)
app.include_router(calls.router)
app.include_router(devices.router)
app.include_router(keys.router)
app.include_router(groups.router)
app.include_router(messages.router)
app.include_router(attachments.router)
app.include_router(sos.router)
app.include_router(links.router)
app.include_router(ws.router)
app.include_router(notifications.router)
app.include_router(reports.router)
app.include_router(verify.router)
app.include_router(legal.router)  # before the web app's catch-all below
app.include_router(legal.api_router)  # 8.0 A: GET /api/legal/version (public)
app.include_router(admin.router)  # v7.2 operator review site; 404 unless ADMIN_PASSWORD is set
from . import metrics  # noqa: E402  night 3 (DO4): /metrics (token), /api/live, /api/ready, LOG_FORMAT=json — docs/RUNBOOK.md

metrics.install(app)


HEALTH_DB_TIMEOUT = 3.0  # seconds; a database slower than this is reported as down
HealthSession = SessionLocal  # the health check's own handle on the database (tests point it at a dead one)
_STARTED = time.monotonic()


async def _db_ping() -> None:
    async with HealthSession() as s:
        await s.execute(text("SELECT 1"))


def _sweeper_state() -> str:
    """ok | starting | stalled — from the last pass that finished cleanly (app/lifecycle.py)."""
    from . import lifecycle  # noqa: PLC0415

    late = 3 * SWEEP_SECONDS + 10
    if lifecycle.last_sweep_ok is None:
        return "stalled" if time.monotonic() - _STARTED > late else "starting"
    return "ok" if time.monotonic() - lifecycle.last_sweep_ok <= late else "stalled"


@app.get("/api/health")
async def health():
    """Is it working? v8.0: the database is actually asked, with a time limit, and the background sweeper's last
    clean pass is reported.

    Healthy: 200 and the fields the apps read (`ok` = "this is a Hey server") plus `status`, `db`, `sweeper`. Database down or hung: 503 with a `detail` sentence. Deliberately NOT 200 with `ok: false` — both apps
    read that as "this address isn't a Hey server" and would send the person to retype a correct address; on any
    non-2xx answer they show `detail`. Public, so nothing about configuration or the connection is included (SEC-001)."""
    from .sms import last_failure, sms_provider  # noqa: PLC0415

    out = {"ok": True, "app": "hey", "version": app.version, "e2ee": True, "sms": sms_provider(),
           "push": push_configured(), "verify": verify_store.configured()}
    # A failed SMS used to fall back to demo codes silently. Show the reason, without the raw Twilio text.
    failed = last_failure()
    if failed:
        out["sms_error"] = {k: failed[k] for k in ("cause", "what", "fix")}
    out["sweeper"] = _sweeper_state()
    try:
        await asyncio.wait_for(_db_ping(), timeout=HEALTH_DB_TIMEOUT)
    except Exception as exc:  # noqa: BLE001  (any failure to answer is "down"; the reason goes to the log only)
        logging.getLogger("hey.health").warning("health check: database not answering (%s)", exc.__class__.__name__)
        out.update(status="degraded", db="down",
                   detail="The Hey server is running, but its database isn't answering. Try again in a few minutes.")
        return JSONResponse(out, status_code=503)
    # No latency figure: the body must not change from one call to the next for nothing (tests/
    # test_production_safety_80.py compares two answers whole), and the time limit above already covers "slow".
    out.update(status="ok", db="ok")
    return out


# ---- the web app (Hey for web) -------------------------------------------------------------
# Built files live in <server>/web. Everything that isn't /api, /docs or /openapi.json gets the
# single-page app, so refreshing any web route works.
WEB_DIR = Path(__file__).resolve().parents[1] / "web"

if (WEB_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="web-assets")


# Installable app (PWA): the service worker and the manifest must never be served stale, or a phone keeps an old
# build forever. The worker controls the whole site ("/"); it caches only the public app shell, never /api.
_PWA_HEADERS = {
    "sw.js": {"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    "manifest.webmanifest": {"Cache-Control": "no-cache"},
}


@app.get("/{path:path}", include_in_schema=False)
async def web_app(path: str):
    if path.startswith(("api/", "docs", "openapi.json", "redoc", "legal/")):
        raise HTTPException(404, "Not found.")
    # N2-M4 (docs/SECURITY-AUDIT.md, Night 2): decide from the text alone before touching the filesystem. `%2F` and
    # `%5C` decode into the path, so `WEB_DIR / path` could be an absolute path ("/etc/x") or, on Windows, a UNC path
    # ("\\host\share") that resolve()/is_file() would open over SMB. Anything that isn't a plain relative path of
    # ordinary segments gets the app shell, like any other client-side route.
    plain = bool(path) and not (path.startswith("/") or "\\" in path or ":" in path or "\x00" in path
                                or any(seg in ("", ".", "..") for seg in path.split("/")))
    candidate = (WEB_DIR / path).resolve() if plain else None
    if candidate is not None and candidate.is_file() and WEB_DIR.resolve() in candidate.parents:
        return FileResponse(candidate, headers=_PWA_HEADERS.get(path, {}))
    index = WEB_DIR / "index.html"
    if index.is_file():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    raise HTTPException(404, "The web app isn't installed on this server.")
