"""v7.2 the operator review site: /admin (VERIFY-CONTRACT.md §7.2 B).

The same five things as `python -m app.tools.verify` (list / show / approve / reject / forget), in a browser the owner
can use from a phone, because almost every real ID still ends up in front of a person for a second opinion and a
terminal is a bad place to look at a photograph.

How it is built, and why:

  - **Off by default.** No ADMIN_PASSWORD in .env and every /admin address answers 404 — the site answers that itself,
    because the web app's catch-all in app/main.py would otherwise serve the single-page app here.
  - **One password, no username.** ADMIN_PASSWORD is hashed at start-up (app/config.py, PBKDF2 with SECRET_KEY as the
    salt); the login hashes what was typed and compares the two digests in constant time. The password itself is not
    held in memory, is never stored in the database, and never travels in a cookie.
  - **Session cookie**, HttpOnly + SameSite=Lax, path /admin, 8 hours, signed (JWT) with SECRET_KEY *and* the password
    hash — so changing ADMIN_PASSWORD signs every open session out. `Secure` is added when HEY_ENV=production.
  - **CSRF on every form**: a token tied to the session cookie (HMAC of it), and on the sign-in form a token tied to a
    short pre-session cookie, so even the login cannot be posted from another site.
  - **No JavaScript, no external assets.** Plain form POSTs, one inline stylesheet, Hey's fonts from /fonts/. The
    Content-Security-Policy header (`default-src 'none'`) enforces both: nothing can be loaded from anywhere else and
    no script can run, even if a future edit pastes one in.
  - **The ID photos** are only served through a short-lived signed URL (5 minutes), unsealed per request into memory,
    never written to disk, and sent with `Cache-Control: no-store`. A signed URL on its own opens nothing: the session
    cookie is checked as well.
  - **Every decision is written to `admin_audit`** (who, when, what, why) — including sign-ins and failed sign-ins, so
    a password-guessing run is visible afterwards. Those rows outlive the verification data they are about.

What is deliberately NOT shown: the date of birth (the one read off the ID is never stored, and the profile's is
private — the page shows only whether they agreed), the document number (only the mask the check kept) and the keyed
fingerprint of it. Nothing on these pages can be used to re-identify a document.
"""

from __future__ import annotations

import hmac
import json
import logging
import secrets
from datetime import datetime, timedelta
from hashlib import sha256
from html import escape

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from ..config import hash_admin_password, settings
from ..db import as_utc, get_session, utcnow
from ..models import AdminAudit, Attachment, Meta, User, VerifyState
from ..readiness import admin_warning
from ..realtime import hub
from ..security import RateLimiter
from ..services import contact_ids
from ..verify import store
from .attachments import blob_path

log = logging.getLogger("hey.admin")
router = APIRouter(prefix="/admin", include_in_schema=False)

COOKIE = "hey_admin"  # the session
PRE_COOKIE = "hey_admin_pre"  # only exists to give the sign-in form a CSRF token
SESSION_SECONDS = 8 * 3600  # the contract: 8 hours
PRE_SECONDS = 3600
IMAGE_SECONDS = 300  # how long a signed image URL lives
LOGIN_TRIES = 8  # attempts per 5 minutes, per address
ROWS = 500

login_limit = RateLimiter(limit=LOGIN_TRIES, window_seconds=300, name="admin_login")

PRESETS = ("Photo too blurry", "Card partly cut off", "Name does not match", "Not a valid ID")
DEFAULT_REJECT = "Your ID could not be verified"  # the words the command-line tool uses
NO_FACE = "Not approved: this person hasn't passed the face check, so there is no face to tie the ID to."
# 7.3 D: a check waiting for the person to confirm an identity recovery is not the operator's to approve —
# approving it would verify this account while the OLD one still holds the document (two accounts, one ID).
RECOVER_PENDING = ("Not approved: this person is being asked to confirm moving their account from another "
                   "number (identity recovery). Nothing to decide here until they answer.")

_CSP = ("default-src 'none'; img-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; "
        "form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": _CSP,
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "X-Robots-Tag": "noindex, nofollow",
    # Night 5 (A6): a site that opens /admin in a new window keeps no handle on it, and nothing on another origin may
    # load an /admin answer (an ID photograph) as its own image or script.
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


# ---- the feature switch, sessions, CSRF, signed image URLs ---------------------------------------------------------

def _on() -> None:
    """No ADMIN_PASSWORD: the review site does not exist. 404, not 403 — nothing to find, nothing to guess at."""
    if not settings.admin_password_hash:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")


LOOPBACK = {"localhost", "127.0.0.1", "::1", "[::1]"}
EPOCH_KEY = "admin_session_epoch"  # v8.0 M2: sessions signed before this moment are revoked


def _secure(request: Request | None = None) -> bool:
    """Should the operator's session cookie carry `Secure`?

    v8.0 (SECURITY-AUDIT.md M2): yes, unless this is plainly a local HTTP server. It used to be
    `hey_env == "production"`, and HEY_ENV defaults to "development" when unset — so the one configuration most
    likely to be wrong, a server put online without its environment set, sent the cookie that opens /admin in
    clear. Secure is now the default and has to be given up on purpose.

    A request that arrived over loopback HTTP is exempt, so the owner's own `http://localhost` review site keeps
    working with no configuration: that cookie never crosses a network. Anything else on plain HTTP needs
    ADMIN_INSECURE_COOKIE. Behind a TLS-terminating proxy the host is the public one, so this answers Secure."""
    if settings.admin_insecure_cookie:
        return False
    if request is not None and request.url.scheme != "https" and (request.url.hostname or "").lower() in LOOPBACK:
        return False
    return True


async def _session_epoch(session: AsyncSession) -> float | None:
    """The moment every session issued before it stopped being valid — written by signing out.

    Kept in the `meta` table rather than in memory: the cookie is a signed JWT good for 8 hours, so an in-process
    set would forget on restart and bring a signed-out session back to life. One primary-key lookup per /admin page
    view, on a site with a single operator."""
    row = (await session.execute(select(Meta).where(Meta.key == EPOCH_KEY))).scalar_one_or_none()
    if row is None or not row.value:
        return None
    try:
        return float(row.value)
    except ValueError:
        return None


async def _revoke_sessions(session: AsyncSession, now: datetime) -> None:
    """Sign out: every session token issued up to `now` stops working.

    One value instead of a list of spent nonces, because /admin has exactly one operator — "sign me out" meaning
    "sign out every session of mine" is both what they want and the safer reading. Signing in afterwards works
    normally: that token is issued after this moment."""
    stamp = str(now.timestamp())
    row = (await session.execute(select(Meta).where(Meta.key == EPOCH_KEY))).scalar_one_or_none()
    if row is None:
        session.add(Meta(key=EPOCH_KEY, value=stamp))
    else:
        row.value = stamp
    await session.commit()


def _secret() -> str:
    """Everything this site signs is signed with SECRET_KEY *and* the password hash: change ADMIN_PASSWORD and every
    session and every image link that is still out there stops working."""
    return f"{settings.secret_key}|{settings.admin_password_hash}"


def _sign(kind: str, seconds: int, **claims) -> str:
    # `ts` is when this was signed, to full precision, and _signed_in compares it with the sign-out moment
    # (SECURITY-AUDIT.md M2). It is a float of its own rather than the standard `iat` because PyJWT truncates a
    # datetime claim to whole seconds — which would make signing in during the same second as signing out look
    # revoked, locking the operator out of their own site for the rest of that second.
    now = utcnow()
    return jwt.encode({"k": kind, "ts": now.timestamp(), "exp": now + timedelta(seconds=seconds), **claims},
                      _secret(), algorithm="HS256")


def _open(token: str | None, kind: str) -> dict | None:
    if not token:
        return None
    try:
        payload = jwt.decode(token, _secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    return payload if payload.get("k") == kind else None


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def _csrf_for(token: str) -> str:
    """The CSRF token of a session: an HMAC of the session cookie, so it is valid in that one session only and nothing
    has to be stored for it."""
    return hmac.new(_secret().encode("utf-8"), b"hey-admin-csrf-v1:" + token.encode("utf-8"), sha256).hexdigest()


async def _signed_in(request: Request, session: AsyncSession) -> str | None:
    """The session cookie if it is still valid — the value itself, because the CSRF token is tied to it.

    v8.0 (SECURITY-AUDIT.md M2): a valid signature is no longer enough. Signing out records the moment it happened
    and any session signed at or before it is refused, so a cookie the operator has signed out of stops opening the
    site even in someone else's hands. `_sign` stamps `ts` for exactly this comparison."""
    token = request.cookies.get(COOKIE)
    payload = _open(token, "session")
    if not payload:
        return None
    epoch = await _session_epoch(session)
    if epoch is not None and float(payload.get("ts") or 0) <= epoch:
        return None
    return token


def _to_login() -> RedirectResponse:
    return RedirectResponse("/admin/login", status_code=status.HTTP_303_SEE_OTHER, headers=_HEADERS)


def _to_queue() -> RedirectResponse:
    return RedirectResponse("/admin", status_code=status.HTTP_303_SEE_OTHER, headers=_HEADERS)


def _image_token(user_id: str, which: str, seconds: int = IMAGE_SECONDS) -> str:
    return _sign("image", seconds, u=user_id, w=which)


def _img_url(user_id: str, which: str) -> str:
    return f"/admin/img/{user_id}/{which}?t={_image_token(user_id, which)}"


def _text(value: str) -> str:
    """Night 5 (N5-A6-2): a form may name its own charset, and `charset=unicode_escape` (or utf-7) makes the parser
    hand over a lone surrogate: a str that cannot be encoded as UTF-8. Hashing it as a password, comparing it as a
    CSRF token or storing it as a reason each raised UnicodeEncodeError (a 500 and a traceback, before the login
    limiter counted anything). What is not text becomes "?", so it is simply a wrong value."""
    return value.encode("utf-8", "replace").decode("utf-8")


async def _form(request: Request) -> dict[str, str]:
    form = await request.form(max_files=0, max_fields=12)
    return {_text(k): _text(v) for k, v in form.items() if isinstance(v, str)}


def _check_csrf(given: str, token: str) -> None:
    if not _same(given, _csrf_for(token)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "That page had gone stale. Open the case again and try once more.")


async def _record(session: AsyncSession, request: Request, action: str, user_id: str | None = None,
                  reason: str | None = None) -> None:
    """One row per thing the operator did. Committed on its own, so a decision is never recorded without having
    happened, and never happens without being recorded."""
    session.add(AdminAudit(actor="operator", actor_ip=(request.client.host if request.client else None),
                           action=action, user_id=user_id, reason=(reason[:200] if reason else None)))
    await session.commit()


async def _badge_changed(session: AsyncSession, user: User) -> None:
    await hub.send_many([user.id, *await contact_ids(session, user.id)], {"type": "contacts_changed"})


# ---- the page shell ------------------------------------------------------------------------------------------------

_CSS = """
@font-face{font-family:Bricolage;src:url(/fonts/bricolage_bold.ttf) format("truetype");font-weight:700;font-display:swap}
@font-face{font-family:Figtree;src:url(/fonts/figtree_regular.ttf) format("truetype");font-weight:400;font-display:swap}
@font-face{font-family:Figtree;src:url(/fonts/figtree_semibold.ttf) format("truetype");font-weight:600 700;font-display:swap}
:root{--ink:#111A2E;--slate:#5A6478;--line:#E6E8EE;--cobalt:#2350D8;--brass-soft:#F7EFDD;--brass:#A47A2A;
--on-dark-muted:#B7C0D4;--good:#1C7C54;--bad:#B3261E;--wash:#F7F8FB}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:#fff;color:var(--ink);font:16px/1.55 Figtree,system-ui,-apple-system,"Segoe UI",sans-serif}
header{background:var(--ink);color:#fff}
.bar{max-width:1000px;margin:0 auto;padding:14px 20px;display:flex;align-items:center;gap:16px;flex-wrap:wrap}
.mark{font:700 24px/1 Bricolage,Figtree,system-ui,sans-serif;letter-spacing:-.5px;color:#fff;text-decoration:none}
.bar nav{display:flex;gap:16px;font-weight:600;font-size:15px;flex:1;flex-wrap:wrap}
.bar nav a{color:var(--on-dark-muted);text-decoration:none}
.bar nav a[aria-current]{color:#fff}
.bar form{margin:0}
.bar button{background:none;border:1px solid #3B4663;color:var(--on-dark-muted);border-radius:10px;padding:9px 13px;
font:inherit;font-weight:600;cursor:pointer}
main{max-width:1000px;margin:0 auto;padding:22px 20px 72px}
h1{font:700 26px/1.2 Bricolage,Figtree,system-ui,sans-serif;letter-spacing:-.4px;margin:0 0 4px}
h2{font:700 18px/1.3 Bricolage,Figtree,system-ui,sans-serif;margin:24px 0 8px}
p{margin:6px 0}
a{color:var(--cobalt)}
.meta{color:var(--slate);font-size:14px}
.card{border:1px solid var(--line);border-radius:14px;padding:14px;margin:12px 0;display:flex;flex-wrap:wrap;
gap:16px;align-items:flex-start}
.card .thumb{order:-1;width:116px;height:116px;object-fit:cover;border-radius:12px;background:var(--wash);
border:1px solid var(--line)}
.card .noshot{order:-1;width:116px;height:116px;border-radius:12px;background:var(--wash);border:1px dashed var(--line);
color:var(--slate);font-size:13px;display:flex;align-items:center;text-align:center;padding:8px}
.card .who{flex:1 1 260px;min-width:0}
.card .who strong{font-size:19px}
ul.cards{list-style:none;padding:0;margin:0}
figure.shot{margin:0}
.box h2:first-child,form h2:first-child{margin-top:0}
.open{display:inline-block;margin-top:8px;font-weight:700}
dl.fields{display:grid;grid-template-columns:auto 1fr;gap:2px 14px;margin:8px 0 0;font-size:15px}
dl.fields dt{color:var(--slate)}
dl.fields dd{margin:0;overflow-wrap:anywhere}
table{border-collapse:collapse;width:100%;font-size:15px}
th,td{text-align:left;padding:9px 10px;border-bottom:1px solid var(--line);vertical-align:top}
thead th{color:var(--slate);font-size:13px;text-transform:uppercase;letter-spacing:.04em}
tbody th{color:var(--slate);font-weight:600;white-space:nowrap}
.ok{color:var(--good);font-weight:600}
.no{color:var(--bad);font-weight:600}
.warn{color:var(--brass);font-weight:600}
.shots{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:14px;margin-top:10px}
.shot{border:1px solid var(--line);border-radius:14px;padding:10px;background:var(--wash)}
.shot img{width:100%;height:auto;border-radius:10px;display:block;background:#fff}
.shot span{display:block;color:var(--slate);font-size:14px;padding:8px 2px 0}
.box{border:1px solid var(--line);border-radius:14px;padding:16px;margin:12px 0}
.rule{background:var(--wash);border-left:4px solid var(--cobalt);border-radius:8px;padding:10px 12px;
font-weight:600;overflow-wrap:anywhere}
.actions{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:16px;margin-top:12px}
.big{display:block;width:100%;min-height:58px;border:0;border-radius:14px;font:inherit;font-weight:700;font-size:17px;
color:#fff;background:var(--ink);cursor:pointer}
.big.yes{background:var(--good)}
.big.no{background:var(--bad)}
.quiet{display:block;width:100%;min-height:50px;border:1px solid var(--bad);border-radius:14px;background:#fff;
color:var(--bad);font:inherit;font-weight:600;cursor:pointer}
label.lead{display:block;font-weight:600;margin:10px 0 6px}
input[type=text],input[type=password]{width:100%;min-height:50px;padding:11px 13px;border:1px solid var(--line);
border-radius:12px;font:inherit;background:#fff;color:var(--ink)}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 12px}
.chips label{border:1px solid var(--line);border-radius:999px;padding:10px 14px;cursor:pointer;background:var(--wash);
font-size:15px}
.banner{border-radius:12px;padding:12px 14px;margin:0 0 16px;font-weight:600}
.banner.bad{background:#FDECEA;color:var(--bad)}
.banner.info{background:var(--brass-soft);color:var(--brass)}
:focus-visible{outline:3px solid var(--cobalt);outline-offset:2px}
footer{color:var(--slate);font-size:13px;border-top:1px solid var(--line);margin-top:34px}
footer div{max-width:1000px;margin:0 auto;padding:16px 20px}
@media (max-width:540px){.card .thumb,.card .noshot{width:88px;height:88px}h1{font-size:22px}}
"""

_NAV = (("/admin", "Waiting"), ("/admin/queue?all=1", "Everyone"), ("/admin/audit", "What I did"))


def _page(title: str, body: str, *, csrf: str | None = None, current: str = "", status_code: int = 200,
          banner: str = "", banner_kind: str = "bad") -> HTMLResponse:
    """One shell for every page: Ink header, white body, Hey's fonts, nothing from anywhere else."""
    top = '<a class="mark" href="/admin">Hey</a>'
    if csrf is not None:
        links = "".join(f'<a href="{href}"{" aria-current=page" if href == current else ""}>{label}</a>'
                        for href, label in _NAV)
        top += (f'<nav>{links}</nav><form method="post" action="/admin/logout">'
                f'<input type="hidden" name="csrf" value="{csrf}"><button>Sign out</button></form>')
    else:
        top += '<nav><span class="meta">Operator review</span></nav>'
    note = f'<p class="banner {banner_kind}">{banner}</p>' if banner else ""
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} · Hey review</title><meta name="robots" content="noindex,nofollow"><style>{_CSS}</style></head>
<body><header><div class="bar">{top}</div></header>
<main>{note}{body}</main>
<footer><div>Hey operator review. ID photos of a check waiting here are kept encrypted for 7 days and then deleted
automatically, decided or not.</div></footer>
</body></html>"""
    return HTMLResponse(html, status_code=status_code, headers=_HEADERS)


# ---- little helpers for the pages ----------------------------------------------------------------------------------

# Shown in an empty field. Day 4: the owner wants no em dash anywhere, so not "—".
_EMPTY = "n/a"


def _t(value) -> str:
    """Escaped text for a field; "n/a" when there is nothing, yes/no for a flag."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if value is None:
        return _EMPTY
    text = str(value)
    return escape(text) if text else _EMPTY


_MARK_CLASS = {"match": "ok", "valid": "ok", "present": "ok", "passed": "ok", "verified": "ok", "yes": "ok",
               "partial": "warn", "unknown": "warn", "no_face": "warn", "review": "warn", "weak": "warn", "none": "warn",
               "recover": "warn",
               "mismatch": "no", "expired": "no", "failed": "no", "tampered": "no", "below_review": "no", "no": "no"}


def _mark(value) -> str:
    """A field's verdict, coloured: match / partial / mismatch, valid / expired, present / none …"""
    if value is None or value == "":
        return _EMPTY
    text = _t(value)
    css = _MARK_CLASS.get(str(value).lower(), "")
    return f'<span class="{css}">{text}</span>' if css else text


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _left(until, now: datetime) -> str:
    """How long before the 7-day automatic deletion takes this case out of the operator's hands."""
    if until is None:
        return "no photos stored"
    seconds = int((as_utc(until) - now).total_seconds())
    if seconds <= 0:
        return "due for deletion"
    days, rest = divmod(seconds, 86400)
    hours, minutes = divmod(rest, 3600)[0], max(1, (rest % 3600) // 60)
    if days:
        return f"{_plural(days, 'day')} {_plural(hours, 'hour')} left"
    if hours:
        return f"{_plural(hours, 'hour')} left"
    return f"{_plural(minutes, 'minute')} left"


def _when(dt) -> str:
    return as_utc(dt).strftime("%Y-%m-%d %H:%M UTC") if dt else _EMPTY


def _who(u: User) -> str:
    tag = f" @{escape(u.username)}" if u.username else ""
    return f"<strong>{_t(u.name) if u.name else '(no name)'}</strong>{tag}"


def _why_of(st: VerifyState) -> dict | None:
    """The decision breakdown the engine recorded (app/verify/decide.py), if this row has one. Anything unexpected in
    the column is treated as "nothing recorded": the operator still has to be able to open the case."""
    if not st.id_why:
        return None
    try:
        parsed = json.loads(st.id_why)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _num(value) -> str | None:
    return f"{float(value):.2f}" if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _why_line(st: VerifyState) -> str:
    """One line for the queue: why a person is in it."""
    why = _why_of(st)
    rule = (why or {}).get("rule")
    if rule:
        return _t(rule)
    if st.id_reason:
        return _t(st.id_reason)
    bits = []
    if st.name_result and st.name_result != "match":
        bits.append(f"name {st.name_result}")
    if st.face_result and st.face_result != "match":
        bits.append(f"face {st.face_result}")
    if st.dup_face_of:
        bits.append("the same face is on another account")
    return _t(", ".join(bits)) if bits else "no reason was recorded"


_POINT_ORDER = ("name", "face", "integrity", "dates", "dob", "number", "sharpness", "contradiction")
_POINT_STATE = {"name": "name", "face": "face_band", "integrity": "integrity", "dates": "expiry", "dob": "dob",
                "number": "number", "sharpness": "sharpness", "contradiction": "contradiction"}
_POINT_HINT = {"name": "the name on the ID against the profile name", "face": "the portrait against the enrolled face",
               "integrity": "what checks the document itself (MRZ digits, signed QR, labelled fields)",
               "dates": "expiry", "dob": "the birth date on the ID against the profile's",
               "number": "a document number could be read", "sharpness": "how sharp the photo is",
               "contradiction": "dates on the card that break a sanity rule"}


def _why_box(st: VerifyState) -> str:
    """"Why this is in review", from res.detail["why"] as the decision engine recorded it — and a page that still
    works when there is nothing there (another engineer owns that part in this release)."""
    why = _why_of(st)
    head = "<h2>Why this is in review</h2>"
    if not why:
        return (f'<section class="box">{head}'
                "<p>No breakdown was recorded for this check. It was decided by a server version that did not keep "
                "one, or by a path that records none (a name change, for instance). Judge it from the fields and the "
                "photos below.</p>"
                f'<p class="meta">What the app was told: {_t(st.id_reason) if st.id_reason else "nothing in particular"}.</p>'
                "</section>")
    bits = []
    total, verify_at, floor = _num(why.get("total")), _num(why.get("verify_at")), _num(why.get("review_floor"))
    if total is not None:
        line = f"Score <strong>{total}</strong>"
        if verify_at and floor:
            line += f" (verified from {verify_at}, a person looks from {floor}, failed below that)"
        bits.append(f"<p>{line}</p>")
    if why.get("rule"):
        bits.append(f'<p class="rule">{_t(why["rule"])}</p>')
    if why.get("hard_fail"):
        bits.append(f'<p class="no">Hard fail: {_t(str(why["hard_fail"]).replace("_", " "))}</p>')
    if why.get("scored") is False:
        bits.append('<p class="meta">The document check settled this before the score was reached.</p>')
    points, signals = why.get("points"), why.get("signals")
    if isinstance(points, dict) and points:
        keys = [k for k in _POINT_ORDER if k in points] + [k for k in points if k not in _POINT_ORDER]
        rows = []
        for key in keys:
            state = signals.get(_POINT_STATE.get(key, key)) if isinstance(signals, dict) else None
            if key == "face" and isinstance(signals, dict) and _num(signals.get("face")) is not None:
                state = f"{state} ({_num(signals.get('face'))})"
            value = _num(points.get(key))
            shown = f"{float(points[key]):+.2f}" if value is not None else _t(points.get(key))
            rows.append(f"<tr><th>{escape(str(key))}</th><td>{_mark(state) if state is not None else _EMPTY}</td>"
                        f"<td>{shown}</td><td class=\"meta\">{escape(_POINT_HINT.get(key, ''))}</td></tr>")
        bits.append('<table><thead><tr><th>signal</th><th>what was seen</th><th>points</th><th>what it means</th>'
                    f'</tr></thead><tbody>{"".join(rows)}</tbody></table>')
    return f'<section class="box">{head}{"".join(bits)}</section>'


# ---- sign in / out -------------------------------------------------------------------------------------------------

def _login_page(csrf: str, *, banner: str = "", status_code: int = 200) -> HTMLResponse:
    body = f"""
<h1>Operator review</h1>
<p class="meta">ID checks the server could not decide on its own. Type the review password to continue.</p>
<form method="post" action="/admin/login" class="box">
<input type="hidden" name="csrf" value="{csrf}">
<label class="lead" for="p">Review password</label>
<input id="p" name="password" type="password" autocomplete="current-password" autofocus required>
<p class="meta">Eight hours per sign-in.</p>
<button class="big" type="submit">Sign in</button>
</form>
<p class="meta">One password, no account name. It is set as ADMIN_PASSWORD in the server's .env file; leaving that
out switches this site off completely.</p>
"""
    return _page("Sign in", body, banner=banner, status_code=status_code)


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, session: AsyncSession = Depends(get_session)):
    _on()
    if await _signed_in(request, session):
        return _to_queue()
    pre = request.cookies.get(PRE_COOKIE)
    if not _open(pre, "pre"):
        pre = _sign("pre", PRE_SECONDS, n=secrets.token_hex(8))
    page = _login_page(_csrf_for(pre))
    # Not marked Secure on purpose: it carries no credential, only the nonce the sign-in form's CSRF token is made
    # from, and a server that is reached over plain HTTP must still be able to sign in (DEPLOY.md says: don't).
    page.set_cookie(PRE_COOKIE, pre, max_age=PRE_SECONDS, httponly=True, samesite="Lax", path="/admin")
    return page


@router.post("/login")
async def login(request: Request, session: AsyncSession = Depends(get_session)):
    """Password only. Wrong: 401 and the attempt is counted and recorded. Too many: 429 until the window passes."""
    _on()
    form = await _form(request)
    pre = request.cookies.get(PRE_COOKIE)
    if not _open(pre, "pre") or not _same(form.get("csrf", ""), _csrf_for(pre or "")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "That sign-in form had gone stale. Open the page again.")
    try:
        await login_limit(request)
    except HTTPException:
        return _login_page(_csrf_for(pre), banner="Too many attempts. Wait a few minutes and try again.",
                           status_code=status.HTTP_429_TOO_MANY_REQUESTS)
    # Night 3 (N3-9): PBKDF2 (120,000 rounds, ~0.1 s of CPU) off the event loop — inline, every attempt froze every
    # socket and request on the server for that long.
    typed = await run_in_threadpool(hash_admin_password, form.get("password", ""))
    if not _same(typed, settings.admin_password_hash):
        await _record(session, request, "login_failed")
        log.warning("admin sign-in refused from %s", request.client.host if request.client else "?")
        return _login_page(_csrf_for(pre), banner="That password is wrong.", status_code=status.HTTP_401_UNAUTHORIZED)
    token = _sign("session", SESSION_SECONDS, n=secrets.token_hex(8))
    await _record(session, request, "login")
    out = _to_queue()
    out.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="Lax", path="/admin",
                   secure=_secure(request))
    out.delete_cookie(PRE_COOKIE, path="/admin")
    return out


@router.post("/logout")
async def logout(request: Request, session: AsyncSession = Depends(get_session)):
    _on()
    token = await _signed_in(request, session)
    if not token:
        return _to_login()
    _check_csrf((await _form(request)).get("csrf", ""), token)
    await _record(session, request, "logout")
    # v8.0 (SECURITY-AUDIT.md M2): deleting the cookie only asks the browser to forget it. The token stays signed
    # and valid for the rest of its 8 hours, so an operator signing out of a borrowed machine had ended nothing.
    await _revoke_sessions(session, utcnow())
    out = _to_login()
    out.delete_cookie(COOKIE, path="/admin")
    return out


# ---- the queue -----------------------------------------------------------------------------------------------------

def _card(st: VerifyState, u: User, now: datetime) -> str:
    shot = (f'<img class="thumb" src="{_img_url(u.id, "front")}" alt="the front of the ID">'
            if st.review_blob else '<div class="noshot">no photos stored</div>')
    fields = (f"<dt>Name on the ID</dt><dd>{_t(st.name_on_id)} {_mark(st.name_result)}</dd>"
              f"<dt>Face match</dt><dd>{_t(_num(st.face_score))} {_mark(st.face_result)}</dd>"
              f"<dt>Birth date</dt><dd>{_mark(st.dob_result)}</dd>"
              f"<dt>Document</dt><dd>{_t(st.doc_type)} · {_t(st.country)}</dd>"
              f"<dt>Why</dt><dd>{_why_line(st)}</dd>"
              f"<dt>Deletion</dt><dd>{_t(_left(st.review_until, now))}</dd>")
    status_bit = "" if st.id_status == "review" else f" {_mark(st.id_status)}"
    return (f'<li class="card"><div class="who">{_who(u)}{status_bit}'
            f'<div class="meta">{escape(u.id[:8])} · last change {_when(st.updated_at)}</div>'
            f'<dl class="fields">{fields}</dl>'
            f'<a class="open" href="/admin/case/{escape(u.id)}">Open this case →</a></div>{shot}</li>')


@router.get("", response_class=HTMLResponse)
@router.get("/queue", response_class=HTMLResponse)
async def queue(request: Request, everyone: str = Query("", alias="all"), session: AsyncSession = Depends(get_session)):
    """What is waiting for a person, newest first — or everyone who ever started verification (`?all=1`)."""
    _on()
    token = await _signed_in(request, session)
    if not token:
        return _to_login()
    show_all = everyone not in ("", "0", "false", "no")
    q = select(VerifyState, User).join(User, User.id == VerifyState.user_id)
    if not show_all:
        q = q.where(VerifyState.id_status == "review")
    rows = (await session.execute(q.order_by(VerifyState.updated_at.desc(), VerifyState.user_id).limit(ROWS))).all()
    now = utcnow()
    waiting = sum(1 for st, _ in rows if st.id_status == "review")
    if rows:
        title = "Everyone who started verification" if show_all else "Waiting for you"
        count = f"{waiting} waiting"
        if show_all:
            count += f" · {len(rows)} {'person' if len(rows) == 1 else 'people'} shown"
        cards = "".join(_card(st, u, now) for st, u in rows)
        body = (f"<h1>{title}</h1><p class=\"meta\">{count}. Newest first.</p>"
                f'<ul class="cards">{cards}</ul>')
    elif show_all:
        body = "<h1>Everyone who started verification</h1><p>Nobody has started verification yet.</p>"
    else:
        body = ("<h1>Waiting for you</h1><p>Nothing is waiting for you. Every check the server has seen was decided "
                "automatically.</p><p class=\"meta\">A check lands here when the evidence is genuinely borderline: the "
                "name agrees only in part, the portrait is in the grey zone, the card carries nothing that can be "
                "checked, or the same face is enrolled on another account.</p>")
    done = list((await session.execute(
        select(AdminAudit).where(AdminAudit.action.in_(("approve", "reject", "forget")))
        .order_by(AdminAudit.id.desc()).limit(5))).scalars())
    if done:
        items = "".join(f"<tr><th>{escape(a.action)}</th><td>{escape((a.user_id or '')[:8]) or _EMPTY}</td>"
                        f"<td>{_t(a.reason)}</td><td class=\"meta\">{_when(a.at)}</td></tr>" for a in done)
        body += ('<h2>What you decided last</h2><table><tbody>' + items + "</tbody></table>"
                 '<p class="meta"><a href="/admin/audit">The whole record →</a></p>')
    # v8.0: /api/health stays silent about demo codes (SEC-001, it is public) — but the operator has to be told,
    # and this is the page they actually open. Red, at the top, on every visit until DEMO_OTP is off.
    return _page("Waiting" if not show_all else "Everyone", body, csrf=_csrf_for(token),
                 current="/admin/queue?all=1" if show_all else "/admin",
                 banner=escape(admin_warning()), banner_kind="bad")


# ---- one case ------------------------------------------------------------------------------------------------------

async def _load(session: AsyncSession, user_id: str) -> tuple[User, VerifyState]:
    u = await session.get(User, user_id)
    st = await session.get(VerifyState, user_id) if u else None
    if not u or not st:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    return u, st


async def _twins(session: AsyncSession, user_id: str, st: VerifyState) -> list[str]:
    """Accounts enrolled with the same face — noted on either row (app/routers/verify.py)."""
    out = [t for t in (st.dup_face_of or "").split(",") if t]
    rows = (await session.execute(select(VerifyState.user_id).where(VerifyState.dup_face_of.like(f"%{user_id}%")))).scalars()
    return out + [r for r in rows if r not in out and r != user_id]


async def _shots(user_id: str, st: VerifyState) -> tuple[list[str], str]:
    """Which stored photos this case has. The blob is unsealed here only to see what is in it; the bytes are dropped
    again at once and the pictures themselves are fetched one by one through signed URLs."""
    if not st.review_blob:
        return [], ""
    try:
        images = await run_in_threadpool(store.load_review, user_id, st.review_blob)
    except Exception as e:  # noqa: BLE001
        log.warning("review images could not be opened: %s", type(e).__name__)
        return [], ("The stored photos could not be opened (is VERIFY_KEY still the one they were sealed with?). "
                    "Everything else on this page is readable.")
    names = [n for n in ("front", "back") if images.get(n)]
    images.clear()
    return names, ""


async def _case_page(session: AsyncSession, u: User, st: VerifyState, token: str, *, banner: str = "",
                     banner_kind: str = "bad", status_code: int = 200) -> HTMLResponse:
    now = utcnow()
    csrf = _csrf_for(token)
    names, trouble = await _shots(u.id, st)
    twins = await _twins(session, u.id, st)

    shots = []
    for name in names:
        label = "The front of the ID" if name == "front" else "The back of the ID"
        shots.append(f'<figure class="shot"><img src="{_img_url(u.id, name)}" alt="{label}">'
                     f"<span>{label} · opened from the sealed copy for this page only</span></figure>")
    if u.avatar_id:
        shots.append(f'<figure class="shot"><img src="{_img_url(u.id, "avatar")}" '
                     f'alt="their profile photo"><span>Their profile photo: the nearest thing to a face to compare '
                     f"the portrait with: the face check keeps a sealed template of numbers, never a picture.</span></figure>")
    if not names:
        shots.append('<div class="shot"><span>No ID photos are stored for this check. That is normal when a verified '
                     "person changed their name or when the 7 days ran out.</span></div>")
    face_line = (f"The face check scored this card's portrait at <strong>{_t(_num(st.face_score))}</strong> "
                 f"({_mark(st.face_result)}) against the sealed template taken when they passed the live face check "
                 f"on {_when(st.face_at)}.")

    rows = [
        ("Name", _t(st.name_on_id), _t(u.name) if u.name else _EMPTY, _mark(st.name_result)),
        ("Date of birth", "<span class=\"meta\">never stored, only compared</span>",
         "on file" if u.dob else "not set", _mark(st.dob_result)),
        ("Document", f"{_t(st.doc_type)} · {_t(st.country)}", _EMPTY, ""),
        ("Number", _t(st.id_number_masked), _EMPTY, _mark("present" if st.doc_fingerprint else "none")),
        ("Expiry", _t(st.id_expiry), _EMPTY, _mark(st.id_expiry_state)),
        ("Portrait", _t(_num(st.face_score)), "sealed face template", _mark(st.face_result)),
        ("MRZ check digits", _t(st.mrz_checksums), _EMPTY, ""),
        ("Aadhaar QR signature", _t(st.aadhaar_signature), _EMPTY, ""),
    ]
    table = "".join(f"<tr><th>{escape(label)}</th><td>{on_id}</td><td>{on_profile}</td><td>{verdict}</td></tr>"
                    for label, on_id, on_profile, verdict in rows)

    twin_box = ""
    if twins:
        links = ", ".join(f'<a href="/admin/case/{escape(t)}">{escape(t[:8])}</a>' for t in twins)
        twin_box = ('<p class="banner info">The same face is enrolled on another account: ' + links +
                    ". Look at both before you approve this one. Nobody is ever blocked for this automatically.</p>")

    chips = "".join(f'<label><input type="radio" name="preset" value="{escape(p)}"> {escape(p)}</label>' for p in PRESETS)
    actions = f"""
<div class="actions">
<form method="post" action="/admin/case/{escape(u.id)}/approve" class="box">
<input type="hidden" name="csrf" value="{csrf}">
<h2>Looks right</h2>
<p class="meta">Gives them the verified badge, deletes the stored photos at once and records who decided it.</p>
<button class="big yes" type="submit">Approve</button>
</form>
<form method="post" action="/admin/case/{escape(u.id)}/reject" class="box">
<input type="hidden" name="csrf" value="{csrf}">
<h2>Doesn't check out</h2>
<label class="lead" for="r">Reason (the person is shown this)</label>
<input id="r" name="reason" type="text" maxlength="80" placeholder="Type a reason, or pick one below">
<div class="chips">{chips}</div>
<button class="big no" type="submit">Reject</button>
</form>
</div>
<form method="post" action="/admin/case/{escape(u.id)}/forget" class="box">
<input type="hidden" name="csrf" value="{csrf}">
<h2>Consent withdrawn</h2>
<p class="meta">Deletes the face template, the ID result, the consent record and any stored photos. The account stays,
without badges, and they can verify again. The record that you did it is kept.</p>
<button class="quiet" type="submit">Delete this person's verification data</button>
</form>
"""
    face_badge, id_badge = _mark("yes" if u.face_verified else "no"), _mark("yes" if u.id_verified else "no")
    said = f": {_t(st.id_reason)}" if st.id_reason else ""
    clock = _t(_left(st.review_until, now)) + (" of the 7 days" if st.review_until else "")
    not_waiting = ""
    if st.id_status != "review":
        not_waiting = ('<p class="banner info">This check isn\'t waiting for you: it reads ' + _mark(st.id_status)
                       + " already. You can still decide it again.</p>")
    trouble_note = f'<p class="banner bad">{trouble}</p>' if trouble else ""
    body = f"""
<h1>{_who(u)}</h1>
<p class="meta">{escape(u.id[:8])} · joined {_when(u.created_at)} · badges: face {face_badge},
ID {id_badge} · consent {_t(st.consent_version)} at {_when(st.consented_at)}</p>
<p>ID check: {_mark(st.id_status)}{said} (decided by
{_t(st.decided_by)}, {_when(st.id_at)}). Photos: <strong>{clock}</strong>.</p>
{not_waiting}
{twin_box}
{trouble_note}
{_why_box(st)}
<h2>The photos</h2>
<div class="shots">{"".join(shots)}</div>
<h2>Field by field</h2>
<p class="meta">{face_line}</p>
<table><thead><tr><th>field</th><th>on the ID</th><th>on the profile</th><th>verdict</th></tr></thead>
<tbody>{table}</tbody></table>
<h2>Your decision</h2>
{actions}
<p class="meta"><a href="/admin">← back to what is waiting</a></p>
"""
    return _page(u.name or "Case", body, csrf=csrf, status_code=status_code, banner=banner, banner_kind=banner_kind)


@router.get("/case/{user_id}", response_class=HTMLResponse)
async def case(user_id: str, request: Request, session: AsyncSession = Depends(get_session)):
    _on()
    token = await _signed_in(request, session)
    if not token:
        return _to_login()
    u, st = await _load(session, user_id)
    return await _case_page(session, u, st, token)


async def _decided(session: AsyncSession, request: Request, user_id: str, token: str, approve: bool,
                   reason: str | None = None) -> Response:
    """approve / reject, the same way the command-line tool does it (app/tools/verify.py): the stored photos go at
    once, the badge follows the decision, and "operator" is written on the row."""
    u, st = await _load(session, user_id)
    if approve and (st.face_status != "passed" or not st.face_template):
        return await _case_page(session, u, st, token, banner=NO_FACE, status_code=status.HTTP_409_CONFLICT)
    if approve and st.id_status == "recover":
        return await _case_page(session, u, st, token, banner=RECOVER_PENDING, status_code=status.HTTP_409_CONFLICT)
    store.delete_review(st.review_blob)
    st.review_blob = st.review_until = None
    now = utcnow()
    st.id_status, st.id_reason = ("verified", None) if approve else ("failed", (reason or DEFAULT_REJECT)[:80])
    st.id_at, st.updated_at, st.decided_by = now, now, "operator"
    u.id_verified = approve
    if approve:
        u.face_verified = True
    await session.commit()
    await _record(session, request, "approve" if approve else "reject", u.id, None if approve else reason)
    await _badge_changed(session, u)
    log.info("operator %s %s", "approved" if approve else "rejected", u.id[:8])
    return _to_queue()


@router.post("/case/{user_id}/approve")
async def approve(user_id: str, request: Request, session: AsyncSession = Depends(get_session)):
    _on()
    token = await _signed_in(request, session)
    if not token:
        return _to_login()
    _check_csrf((await _form(request)).get("csrf", ""), token)
    return await _decided(session, request, user_id, token, approve=True)


@router.post("/case/{user_id}/reject")
async def reject(user_id: str, request: Request, session: AsyncSession = Depends(get_session)):
    """The reason is what the person is shown, so it is free text first and a preset chip second (both work without
    JavaScript; the free text wins when both are filled in)."""
    _on()
    token = await _signed_in(request, session)
    if not token:
        return _to_login()
    form = await _form(request)
    _check_csrf(form.get("csrf", ""), token)
    reason = form.get("reason", "").strip() or form.get("preset", "").strip() or DEFAULT_REJECT
    return await _decided(session, request, user_id, token, approve=False, reason=reason)


@router.post("/case/{user_id}/forget")
async def forget(user_id: str, request: Request, session: AsyncSession = Depends(get_session)):
    """"Delete this person's verification data" — the website's `forget`: template, result, consent, photos. The
    account stays, unverified, and may verify again."""
    from .verify import forget_user  # noqa: PLC0415

    _on()
    token = await _signed_in(request, session)
    if not token:
        return _to_login()
    _check_csrf((await _form(request)).get("csrf", ""), token)
    u, _st = await _load(session, user_id)
    await forget_user(session, u.id, u)
    await session.commit()
    await _record(session, request, "forget", u.id)
    await _badge_changed(session, u)
    log.info("operator deleted the verification data of %s", u.id[:8])
    return _to_queue()


# ---- the images ----------------------------------------------------------------------------------------------------

_AVATAR_TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif")


@router.get("/img/{user_id}/{which}")
async def image(user_id: str, which: str, request: Request, t: str = "", session: AsyncSession = Depends(get_session)):
    """One picture, for one case, for a few minutes: the signed token says which, the session cookie says who, and the
    bytes are unsealed into memory for this response only — nothing is ever written to disk, nothing is cached."""
    _on()
    if not await _signed_in(request, session):
        return _to_login()
    claims = _open(t, "image")
    if not claims or claims.get("u") != user_id or claims.get("w") != which:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This picture link has expired. Open the case again.")
    if which == "avatar":
        u = await session.get(User, user_id)
        att = await session.get(Attachment, u.avatar_id) if u and u.avatar_id else None
        path = blob_path(att.id) if att else None
        if path is None or not path.exists():
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No photo.")
        kind = (att.content_type or "").lower()
        return Response(path.read_bytes(), media_type=kind if kind in _AVATAR_TYPES else "application/octet-stream",
                        headers=_HEADERS)
    if which not in ("front", "back"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such picture.")
    st = await session.get(VerifyState, user_id)
    if not st or not st.review_blob:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No photos are stored for this check.")
    try:
        images = await run_in_threadpool(store.load_review, user_id, st.review_blob)
    except Exception as e:  # noqa: BLE001
        log.warning("review image could not be opened: %s", type(e).__name__)
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The stored photos could not be opened.") from None
    data = images.get(which)
    images.clear()
    if not data:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such picture.")
    return Response(data, media_type="image/jpeg", headers=_HEADERS)


# ---- what the operator did -----------------------------------------------------------------------------------------

_ACTION_WORDS = {"login": "signed in", "login_failed": "a wrong password was typed", "logout": "signed out",
                 "approve": "approved", "reject": "rejected", "forget": "deleted their verification data"}


@router.get("/audit", response_class=HTMLResponse)
async def audit(request: Request, session: AsyncSession = Depends(get_session)):
    _on()
    token = await _signed_in(request, session)
    if not token:
        return _to_login()
    rows = list((await session.execute(select(AdminAudit).order_by(AdminAudit.id.desc()).limit(ROWS))).scalars())
    items = "".join(
        f"<tr><td>{_when(a.at)}</td><th>{escape(a.action)}</th>"
        f"<td>{escape((a.user_id or '')[:8]) or _EMPTY}</td><td>{_t(a.reason)}</td>"
        f"<td class=\"meta\">{escape(_ACTION_WORDS.get(a.action, a.action))} · {_t(a.actor)} · {_t(a.actor_ip)}</td></tr>"
        for a in rows)
    if not rows:
        body = "<h1>What I did</h1><p>Nothing has been decided on this site yet.</p>"
    else:
        how_many = _plural(len(rows), "row")
        if len(rows) >= ROWS:
            how_many = f"the latest {ROWS} rows"
        body = (f"<h1>What I did</h1><p class=\"meta\">Every sign-in and every decision, newest first ({how_many})."
                " These rows are kept when the verification data itself is deleted: they are the record that a"
                " person decided.</p>"
                "<table><thead><tr><th>when</th><th>what</th><th>who it was about</th><th>reason</th><th>by</th></tr>"
                f"</thead><tbody>{items}</tbody></table>")
    return _page("What I did", body, csrf=_csrf_for(token), current="/admin/audit")


# ---- anything else under /admin ------------------------------------------------------------------------------------

@router.get("/{rest:path}")
async def unknown(rest: str):
    """Declared last, so /admin/… never falls through to the web app's catch-all in app/main.py."""
    _on()
    if rest in ("", "/"):
        return RedirectResponse("/admin", status_code=status.HTTP_307_TEMPORARY_REDIRECT, headers=_HEADERS)
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
