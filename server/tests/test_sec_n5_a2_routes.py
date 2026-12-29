"""Night 5, A2: access control on every REST route (docs/SECURITY-AUDIT.md, "Night 5"; the table is docs/ROUTES.md).

Three things live here, and the first keeps the other two honest:

1. THE TABLE (`RULES`): every route the server answers, who may call it, and on whose data. The routes themselves are
   read from the running app (`served_routes()`), never typed twice, so a route that is added, renamed, or loses its
   sign-in dependency fails `test_the_table_is_the_app` until the table says in words who may call it.
   `python tests/test_sec_n5_a2_routes.py` prints the table as Markdown (the team's ROUTES.md is that output).
2. NOBODY: every route that needs a session is tried with no token and with thirteen kinds of dead token (made up,
   signed with another key, unsigned, expired, from before "sign out everywhere", of a deleted account, of a removed
   browser ...), then with the token of a suspended account.
3. THE WRONG PERSON (`CASES`): every route that takes the id of a person, a chat, a message, a file, a group, a call,
   a request or a device is called by someone that thing does not belong to: a stranger, someone the owner blocked,
   a plain member where only admins may act, the other side of a chat where only one side may act. The answer must
   be a refusal, and (for anything but a GET) the owner's whole view of their account must be unchanged afterwards.
   A route with an id in its path and no case here fails `test_every_route_that_takes_an_id_is_tried_by_the_wrong_person`.

Phone numbers +91 9052 xxxxxx and the "N5a2" names are used only by A2's tests.
"""

import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

if __name__ == "__main__":  # printing the table: set the test environment before the app is imported
    import conftest  # noqa: F401

import jwt
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from starlette.routing import Mount, WebSocketRoute

from app.config import hash_admin_password, settings
from app.main import app
from app.security import SUSPENDED
from e2ee_helpers import DeviceKeys, b64u, envelopes_from_bundles, link_web, my_device_id, register_phone, send, token_of
from test_two_phones import JPG

# ---- 1. the table ---------------------------------------------------------------------------------------------------

PUBLIC = "public"  # no session
USER = "user"  # any signed-in device of an account: the phone, a linked browser, or the 24-hour sign-in token
PHONE = "phone"  # signed in, and not a linked browser
SENDER = "sender"  # signed in from a certified device (the only kind that may send)
OPERATOR = "operator"  # the /admin cookie session (ADMIN_PASSWORD); an app account is never one
METRICS = "metrics"  # the METRICS_TOKEN bearer; an app account never has it
SOCKET = "socket"  # the WebSocket: session token in the handshake (A3's area)

OWN = "Only the caller's own account."

# (method, path, who, whose data and what the rule is)
_RULES = [
    # sign-in and own profile
    ("POST", "/api/auth/start", PUBLIC, "Any phone number: asks for a sign-in code. Says whether the number has an account only for the intent the caller named (login / signup)."),
    ("POST", "/api/auth/verify", PUBLIC, "Whoever holds the code sent to that number: signs in, and creates the account the first time."),
    ("POST", "/api/auth/logout", USER, OWN + " Signs out every device."),
    ("GET", "/api/me", USER, OWN + " The only place a phone number and date of birth are returned."),
    ("DELETE", "/api/me", USER, OWN + " Deletes it (confirm: DELETE)."),
    ("PATCH", "/api/me", USER, OWN + " Profile and privacy settings; badges cannot be set here."),
    ("GET", "/api/username/check", USER, "Any username: taken or free. Nothing else about its holder."),
    ("POST", "/api/me/avatar", USER, OWN),
    ("DELETE", "/api/me/avatar", USER, OWN),
    ("POST", "/api/me/id-photo", USER, "Retired since 6.0: the upload is read and dropped."),
    ("GET", "/api/me/id-photo", USER, OWN + " (Nothing is stored since 6.0.)"),
    ("GET", "/api/users/{user_id}/avatar", USER, "Anyone's photo, as their photo setting allows (everyone / connections / nobody), and never to someone they blocked. Otherwise 404, the same as no photo."),
    ("GET", "/api/alias", USER, OWN),
    ("POST", "/api/alias/rotate", USER, OWN),
    ("PATCH", "/api/alias", USER, OWN),
    ("GET", "/api/geo", PUBLIC, "Nobody's data: the caller's country from a proxy header."),
    ("GET", "/api/countries", PUBLIC, "Nobody's data: the country list."),
    # people, requests, blocks
    ("GET", "/api/people", USER, "The directory: discoverable, complete, not suspended profiles, never either side of a block. About fields, the photo flag and last seen only as each person's settings allow, and a hidden field is not searchable."),
    ("GET", "/api/people/{user_id}", USER, "Anyone's profile by id, each field as their settings allow. 404 if they blocked the caller, are suspended, or have not finished their profile."),
    ("GET", "/api/requests", USER, "The caller's own pending requests, both directions; never from or to someone on either side of a block."),
    ("POST", "/api/requests", USER, "To anyone with a complete profile, by id or invite code. 404 if they blocked the caller."),
    ("POST", "/api/requests/{request_id}/accept", USER, "Only the person the request was sent to."),
    ("POST", "/api/requests/{request_id}/decline", USER, "Only the person the request was sent to."),
    ("POST", "/api/requests/{request_id}/cancel", USER, "Only the person who sent it."),
    ("GET", "/api/blocks", USER, "The caller's own block list."),
    ("POST", "/api/users/{user_id}/block", USER, "Anyone may block anyone. Changes only the caller's own list and their own connection with that person."),
    ("POST", "/api/users/{user_id}/unblock", USER, "Removes only the caller's own block."),
    # calls
    ("GET", "/api/calls/ice", USER, "Nobody's data: the server's STUN/TURN list."),
    ("GET", "/api/calls", USER, "The caller's own call history. The other person is shown as the caller may see them now, not as they were when the call was made."),
    ("GET", "/api/calls/active", USER, "The caller's own call in progress."),
    ("POST", "/api/calls", USER, "Only to a connection who allows that kind of call, with no block either way."),
    ("POST", "/api/calls/{call_id}/answer", USER, "Only the person being called."),
    ("POST", "/api/calls/{call_id}/decline", USER, "Only the person being called."),
    ("POST", "/api/calls/{call_id}/end", USER, "Either party of that call."),
    # devices and keys
    ("POST", "/api/devices/link/start", PUBLIC, "Anyone: starts a link request holding a browser's public keys. Gives no access until a phone approves it."),
    ("POST", "/api/devices/link/status", PUBLIC, "Whoever holds the link id: collects the browser's token, once, after the phone approved."),
    ("GET", "/api/devices/link/{link_id}", PUBLIC, "The same poll with the id in the URL (kept for the current web app; first audit M3)."),
    ("POST", "/api/devices/link/approve", USER, OWN + " Phone only (checked in the handler): a linked browser cannot link another."),
    ("GET", "/api/devices", USER, "The caller's own devices."),
    ("DELETE", "/api/devices/{device_id}", USER, "The caller's own linked devices; never the phone."),
    ("GET", "/api/devices/current", USER, "The device this token belongs to."),
    ("POST", "/api/devices/logout", USER, "This linked device only."),
    ("POST", "/api/keys/device", USER, "The caller's own keys. The account identity only from the phone (checked in the handler); a browser may only refresh its own prekey."),
    ("POST", "/api/keys/certify", USER, "The caller's own linked devices. Phone only (checked in the handler)."),
    ("POST", "/api/keys/prekey", USER, "This device's own prekey."),
    ("GET", "/api/keys/{user_id}", USER, "The caller's own bundle, a connection's, a fellow group member's, or someone with a pending request between them. Anyone else: 403."),
    # groups and communities
    ("GET", "/api/groups", USER, "The caller's own groups and communities."),
    ("POST", "/api/groups", USER, "Creates a group with the caller's own connections (inside a community: its members). People who may not be added are left out silently."),
    ("GET", "/api/groups/{group_id}", USER, "Members, and members of the group's community. Last message and pin only for members."),
    ("PATCH", "/api/groups/{group_id}", USER, "Admins of that group."),
    ("GET", "/api/groups/{group_id}/keys", USER, "Members of that group."),
    ("GET", "/api/groups/{group_id}/members", USER, "Members, and members of the group's community. Each member's about text, photo flag and last seen as their settings allow, and not to someone on the other side of a block."),
    ("POST", "/api/groups/{group_id}/members", USER, "Admins of that group, and only their own connections (or the community's members)."),
    ("POST", "/api/groups/{group_id}/join", USER, "Members of the group's community, unless an admin removed them from it."),
    ("POST", "/api/groups/{group_id}/leave", USER, "Members of that group: takes the caller out."),
    ("POST", "/api/groups/{group_id}/members/{user_id}/remove", USER, "Admins of that group; never the creator."),
    ("POST", "/api/groups/{group_id}/members/{user_id}/admin", USER, "Admins of that group."),
    ("DELETE", "/api/groups/{group_id}/members/{user_id}/admin", USER, "Admins of that group; the creator stays an admin."),
    ("GET", "/api/groups/{group_id}/world", USER, "Members of that group."),
    ("POST", "/api/groups/{group_id}/avatar", USER, "Admins of that group."),
    ("GET", "/api/groups/{group_id}/avatar", USER, "Members, and members of the group's community."),
    ("GET", "/api/groups/{group_id}/messages", USER, "Members of that group. Someone else's scheduled message is not there yet."),
    ("POST", "/api/groups/{group_id}/messages", SENDER, "Members of that group; in a community's own chat only its admins."),
    ("POST", "/api/groups/{group_id}/attachments", USER, "Members of that group."),
    ("GET", "/api/groups/{group_id}/attachments/{att_id}", USER, "Members of that group, and only that group's files."),
    ("POST", "/api/groups/{group_id}/read", USER, "Members of that group: the caller's own read marker."),
    ("DELETE", "/api/groups/{group_id}/messages/{message_id}", USER, "The sender, or an admin of that group. A scheduled message: its sender only."),
    ("POST", "/api/groups/{group_id}/messages/{message_id}/send-now", USER, "The sender of that scheduled message."),
    ("POST", "/api/groups/{group_id}/messages/{message_id}/pin", USER, "Members of that group, on a delivered message of that group."),
    ("DELETE", "/api/groups/{group_id}/messages/{message_id}/pin", USER, "Members of that group."),
    # contacts, chats, messages
    ("GET", "/api/contacts", USER, "The caller's own connections."),
    ("POST", "/api/contacts/{user_id}/remove", USER, "Either side of that connection."),
    ("GET", "/api/contacts/{user_id}/permissions", USER, "Either side of that connection."),
    ("PATCH", "/api/contacts/{user_id}/permissions", USER, "Either side of that connection: only what the CALLER allows the other."),
    ("GET", "/api/conversations", USER, "The caller's own chats."),
    ("PUT", "/api/conversations/{user_id}/disappearing", USER, "Either side of that chat, while connected and not blocked."),
    ("GET", "/api/messages/scheduled", USER, "The caller's own scheduled messages."),
    ("GET", "/api/messages/{user_id}", USER, "Either side of that chat, with no block either way. Someone else's scheduled message is not there yet."),
    ("POST", "/api/messages", SENDER, "Only to a connection who allows that kind of message, with no block either way (or to oneself)."),
    ("POST", "/api/messages/read", USER, "Only messages sent TO the caller."),
    ("POST", "/api/messages/{message_id}/opened", USER, "Only the recipient of that view-once photo."),
    ("POST", "/api/messages/{message_id}/flag", USER, "Only the recipient of that view-once photo."),
    ("DELETE", "/api/messages/{message_id}", USER, "Only the sender."),
    ("POST", "/api/messages/{message_id}/send-now", USER, "Only the sender of that scheduled message."),
    ("POST", "/api/messages/{message_id}/pin", USER, "Either side of that chat, on a delivered message, while connected and not blocked."),
    ("DELETE", "/api/messages/{message_id}/pin", USER, "Either side of that chat, on a message they can see, while connected."),
    ("POST", "/api/attachments", USER, "Only for a connection who allows that kind of file, with no block either way."),
    ("GET", "/api/attachments/{att_id}", USER, "The uploader or the person it was sent to. Not before a scheduled message is delivered; a view-once photo only by its recipient, until opened."),
    # safety, tools, push
    ("GET", "/api/me/sos", USER, OWN),
    ("PUT", "/api/me/sos", USER, OWN),
    ("POST", "/api/me/sos/checkin", USER, OWN),
    ("POST", "/api/me/sos/wipe-now", USER, OWN + " Wipes the caller's chats (confirm: WIPE)."),
    ("POST", "/api/links/resolve", USER, "Nobody's data: follows a public link. Limited per account."),
    ("POST", "/api/push/register", USER, "This device's own push token."),
    ("DELETE", "/api/push/register", USER, "This device's own push token."),
    ("GET", "/api/push/threads", USER, "The caller's own chats."),
    ("POST", "/api/reports", USER, "About anyone, by id; a group only if the reporter is in it. Nothing about the reported person comes back."),
    # verification: the phone only
    ("POST", "/api/verify/consent", PHONE, OWN),
    ("GET", "/api/verify/status", PHONE, OWN),
    ("POST", "/api/verify/face/start", PHONE, OWN),
    ("POST", "/api/verify/face/pose", PHONE, OWN + " The challenge must be the caller's own."),
    ("POST", "/api/verify/face", PHONE, OWN + " The challenge must be the caller's own."),
    ("POST", "/api/verify/face/check", PHONE, OWN + " The challenge must be the caller's own."),
    ("POST", "/api/verify/id", PHONE, OWN),
    ("POST", "/api/verify/recover", PHONE, OWN + " The recovery token must have been made for the caller."),
    # legal
    ("GET", "/legal", PUBLIC, "Nobody's data: redirects to the privacy page."),
    ("GET", "/legal/privacy", PUBLIC, "Nobody's data."),
    ("GET", "/legal/terms", PUBLIC, "Nobody's data."),
    ("GET", "/legal/delete-account", PUBLIC, "Nobody's data."),
    ("GET", "/legal/support", PUBLIC, "Nobody's data."),
    ("GET", "/api/legal/version", PUBLIC, "Nobody's data."),
    ("POST", "/api/legal/accept", USER, OWN),
    # the operator's site (A6)
    ("GET", "/admin/login", OPERATOR, "The sign-in page itself is open (404 when ADMIN_PASSWORD is unset)."),
    ("POST", "/admin/login", OPERATOR, "Whoever has the operator password, with the page's own form token."),
    ("POST", "/admin/logout", OPERATOR, "The operator session."),
    ("GET", "/admin", OPERATOR, "The operator session."),
    ("GET", "/admin/queue", OPERATOR, "The operator session."),
    ("GET", "/admin/case/{user_id}", OPERATOR, "The operator session: any account's verification case."),
    ("POST", "/admin/case/{user_id}/approve", OPERATOR, "The operator session, with the page's form token."),
    ("POST", "/admin/case/{user_id}/reject", OPERATOR, "The operator session, with the page's form token."),
    ("POST", "/admin/case/{user_id}/forget", OPERATOR, "The operator session, with the page's form token."),
    ("GET", "/admin/img/{user_id}/{which}", OPERATOR, "The operator session and a signed, short-lived image token."),
    ("GET", "/admin/audit", OPERATOR, "The operator session."),
    ("GET", "/admin/{rest:path}", OPERATOR, "Nothing: 404."),
    # health, metrics, documentation, the web app
    ("GET", "/metrics", METRICS, "The METRICS_TOKEN bearer; 404 for everyone else."),
    ("GET", "/api/live", PUBLIC, "Nobody's data."),
    ("GET", "/api/ready", PUBLIC, "Nobody's data: ready or not."),
    ("GET", "/api/health", PUBLIC, "Nobody's data: version and which services are set up."),
    ("GET", "/openapi.json", PUBLIC, "Nobody's data: the API description (Caddy answers 404 for it in production; N3-I6)."),
    ("GET", "/docs", PUBLIC, "Nobody's data (as /openapi.json)."),
    ("GET", "/docs/oauth2-redirect", PUBLIC, "Nobody's data (as /openapi.json)."),
    ("GET", "/redoc", PUBLIC, "Nobody's data (as /openapi.json)."),
    ("WS", "/api/ws", SOCKET, "The caller's own event stream; the session token travels in the handshake (A3)."),
    ("MOUNT", "/assets", PUBLIC, "Nobody's data: the web app's static files."),
    ("GET", "/{path:path}", PUBLIC, "Nobody's data: the web app shell."),
]
RULES: dict[tuple[str, str], tuple[str, str]] = {(m, p): (who, rule) for m, p, who, rule in _RULES}


@dataclass(frozen=True)
class Served:
    method: str
    path: str
    handler: str
    deps: frozenset


def _dep_names(dependant, out: set | None = None) -> set:
    out = set() if out is None else out
    for d in getattr(dependant, "dependencies", ()):
        if d.call is not None:
            out.add(getattr(d.call, "__name__", d.call.__class__.__name__))
        _dep_names(d, out)
    return out


def served_routes() -> dict[tuple[str, str], Served]:
    """Every (method, path) the app answers, with its handler and the names of everything it depends on, read from
    the app's own route list. HEAD is left out (it only ever mirrors a GET here)."""
    out: dict[tuple[str, str], Served] = {}

    def add(route, path: str, methods, dependant) -> None:
        endpoint = getattr(route, "endpoint", None)
        handler = f"{endpoint.__module__.rsplit('.', 1)[-1]}.{endpoint.__name__}" if endpoint is not None else "static files"
        if isinstance(route, Mount):
            names = ["MOUNT"]
        elif isinstance(route, WebSocketRoute):
            names = ["WS"]
        else:
            names = sorted(set(methods or ()) - {"HEAD"})
        deps = frozenset(_dep_names(dependant)) if dependant is not None else frozenset()
        for m in names:
            assert (m, path) not in out, f"two routes answer {m} {path}: the second one can never be reached"
            out[(m, path)] = Served(m, path, handler, deps)

    for r in app.routes:
        if hasattr(r, "effective_route_contexts"):  # FastAPI 0.16x keeps an included router as one entry
            for ctx in r.effective_route_contexts():
                o = ctx.original_route
                if isinstance(o, APIRoute):
                    add(o, ctx.path, ctx.methods, ctx.dependant or o.dependant)
                else:
                    s = ctx.starlette_route or o
                    add(s, s.path, getattr(s, "methods", None), getattr(s, "dependant", None))
        else:
            add(r, r.path, getattr(r, "methods", None), getattr(r, "dependant", None))
    return out


def needs_from_code(r: Served) -> str:
    """What the code itself demands of a caller, from the route's dependencies."""
    if r.method == "WS":
        return SOCKET
    if "phone" in r.deps:
        return PHONE
    if "sending_device" in r.deps:
        return SENDER
    if "current_auth" in r.deps:
        return USER
    if r.path.startswith("/admin"):
        return OPERATOR  # checked inside each handler (the session cookie): proved by behaviour below
    if r.path == "/metrics":
        return METRICS  # checked inside the handler: proved by behaviour below
    return PUBLIC


def test_the_table_is_the_app():
    """Every route the app serves is in the table and every row of the table is a route: nothing is reachable that
    nobody wrote a rule for."""
    served = served_routes()
    unlisted = sorted(set(served) - set(RULES))
    gone = sorted(set(RULES) - set(served))
    assert not unlisted, f"routes with no rule in tests/test_sec_n5_a2_routes.py RULES (say who may call them): {unlisted}"
    assert not gone, f"rules for routes the app no longer serves (remove or rename them): {gone}"


def test_what_the_code_demands_is_what_the_table_says():
    """A route that drops its sign-in dependency, or gains one, no longer matches its row."""
    wrong = {f"{m} {p}": (needs_from_code(r), RULES[(m, p)][0]) for (m, p), r in served_routes().items()
             if (m, p) in RULES and needs_from_code(r) != RULES[(m, p)][0]}
    assert not wrong, f"(code, table) disagree for: {wrong}"


def test_nothing_under_api_is_public_by_accident():
    """The complete list of /api routes that answer without a session. Adding to it is a decision, not a side effect."""
    public = sorted(f"{m} {p}" for (m, p), (who, _) in RULES.items() if who == PUBLIC and p.startswith("/api/"))
    assert public == sorted([
        "POST /api/auth/start", "POST /api/auth/verify",
        "POST /api/devices/link/start", "POST /api/devices/link/status", "GET /api/devices/link/{link_id}",
        "GET /api/geo", "GET /api/countries", "GET /api/legal/version",
        "GET /api/health", "GET /api/live", "GET /api/ready",
    ])


# ---- people and helpers ---------------------------------------------------------------------------------------------

_n = iter(range(1, 100000))
FAR = 2**31 - 1
NOBODY = "0" * 32


def _phone() -> str:
    return f"+919052{next(_n):06d}"


def _reset_limits() -> None:
    """A module-scoped fixture runs before the per-test limiter reset, so it clears what it is about to use."""
    from app.routers.attachments import upload_limit
    from app.security import auth_limit, phone_code_limit, phone_verify_limit, report_limit

    for limiter in (auth_limit, phone_code_limit, phone_verify_limit, report_limit, upload_limit):
        limiter.hits.clear()


def _person(client, name: str, profile: bool = True):
    """A signed-in phone with real keys and (by default) a complete profile: (headers, user id, keys)."""
    phone = _phone()
    code = client.post("/api/auth/start", json={"phone": phone}).json()["demo_code"]
    token = client.post("/api/auth/verify", json={"phone": phone, "code": code}).json()["token"]
    h, _, keys = register_phone(client, {"Authorization": f"Bearer {token}"})
    if profile:
        r = client.patch("/api/me", json={"name": f"N5a2 {name}", "username": f"n5a2_{name.lower()}_{next(_n)}", "dob": "1990-05-17"}, headers=h)
        assert r.status_code == 200, r.text
    return h, client.get("/api/me", headers=h).json()["id"], keys


def _connect(client, a, a_id, b, b_id) -> None:
    r = client.post("/api/requests", json={"to": b_id}, headers=a)
    assert r.status_code == 201, r.text
    assert client.post(f"/api/requests/{r.json()['request_id']}/accept", headers=b).status_code == 200


def _db(client, fn):
    from app.db import SessionLocal

    async def run():
        async with SessionLocal() as s:
            out = await fn(s)
            await s.commit()
            return out

    return client.portal.call(run)


def _blob(name: str = "blob.bin") -> dict:
    return {"file": (name, b"sealed-bytes-the-server-cannot-read", "application/octet-stream")}


def _upload(client, h, to: str, kind: str = "file") -> str:
    r = client.post("/api/attachments", data={"to": to, "kind": kind}, files=_blob(), headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _later() -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()


def _group_send(client, h, gid: str, kind: str = "text", attachment_id: str | None = None, deliver_at: str | None = None):
    bundles = client.get(f"/api/groups/{gid}/keys", headers=h).json()
    body = {"kind": kind, "attachment_id": attachment_id, "envelopes": envelopes_from_bundles(bundles, my_device_id(client, h))}
    if deliver_at:
        body["deliver_at"] = deliver_at
    r = client.post(f"/api/groups/{gid}/messages", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


_FILL = {"message_id": "1", "rest": "x", "path": "x", "which": "front"}


def _url(path: str) -> str:
    """A route template with placeholder ids, for the calls that must be refused before any id is looked at."""
    return re.sub(r"\{(\w+)(?::\w+)?\}", lambda m: _FILL.get(m.group(1), NOBODY), path)


def _label(key) -> str:
    return f"{key[0]} {key[1]}"


SESSION_ROUTES = sorted(k for k, (who, _) in RULES.items() if who in (USER, PHONE, SENDER))
PHONE_ROUTES = sorted(k for k, (who, _) in RULES.items() if who == PHONE)
SENDER_ROUTES = sorted(k for k, (who, _) in RULES.items() if who == SENDER)
PUBLIC_ROUTES = sorted(k for k, (who, _) in RULES.items() if who == PUBLIC and k[0] not in ("MOUNT",))
OPERATOR_ROUTES = sorted(k for k, (who, _) in RULES.items() if who == OPERATOR)


# ---- 2. nobody ------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def dead_tokens(client) -> dict[str, dict]:
    """Authorization headers that must never open anything, each named for the failure message."""
    _reset_limits()
    h, uid, _ = _person(client, "Tokens")
    other_h, other_id, _ = _person(client, "TokOther")
    claims = jwt.decode(token_of(h), settings.secret_key, algorithms=["HS256"])
    assert claims["sub"] == uid and claims["dev"] == uid, "a registered phone's token names the account and its device"
    soon = datetime.now(timezone.utc) + timedelta(hours=1)

    def forge(key: str = settings.secret_key, drop: tuple = (), **change) -> dict:
        payload = {k: v for k, v in {**claims, "exp": soon, **change}.items() if k not in drop}
        return {"Authorization": "Bearer " + jwt.encode(payload, key, algorithm="HS256")}

    out = {
        "no Authorization header": {},
        "a scheme that is not Bearer": {"Authorization": "Basic dXNlcjpwYXNzd29yZA=="},
        "an empty bearer": {"Authorization": "Bearer "},
        "a made-up token": {"Authorization": "Bearer not-a-token"},
        "token-shaped nonsense": {"Authorization": "Bearer a.b.c"},
        "signed with another key": forge(key="another-secret-key-for-this-one-test-0123456789"),
        "unsigned (alg none)": {"Authorization": "Bearer " + jwt.encode({**claims, "exp": soon}, None, algorithm="none")},
        "expired": forge(exp=datetime.now(timezone.utc) - timedelta(minutes=1)),
        "no account in it (the shape of a recovery token)": forge(drop=("sub",), typ="recover"),
        "an account that does not exist": forge(sub=NOBODY),
        "an older token version of the account": forge(ver=claims["ver"] - 1),
        "an older version of the device": forge(dver=claims["dver"] - 1),
        "another account's device": forge(dev=other_id),
    }
    assert client.get("/api/me", headers=forge()).status_code == 200, "the forging helper itself makes working tokens"

    gone_h, _, _ = _person(client, "Deleted")
    assert client.request("DELETE", "/api/me", json={"confirm": "DELETE"}, headers=gone_h).status_code == 200
    out["a deleted account"] = gone_h

    out_h, _, _ = _person(client, "SignedOut")
    assert client.post("/api/auth/logout", headers=out_h).status_code == 200
    out["an account that signed out everywhere"] = out_h

    owner_h, _, keys = _person(client, "Unlinker")
    web_h, web_id, _, _ = link_web(client, owner_h, keys)
    assert client.get("/api/me", headers=web_h).status_code == 200
    assert client.delete(f"/api/devices/{web_id}", headers=owner_h).status_code == 200
    out["a linked browser that was removed"] = web_h
    return out


@pytest.mark.parametrize("key", SESSION_ROUTES, ids=_label)
def test_nobody_gets_in_without_a_session(client, dead_tokens, key):
    """401 and one sentence, whatever is (or is not) in the Authorization header. No body is sent, so the answer
    comes from the session check alone, before any id or field is looked at."""
    method, path = key
    wrong = {}
    for name, headers in dead_tokens.items():
        r = client.request(method, _url(path), headers=headers)
        detail = r.json().get("detail") if r.headers.get("content-type", "").startswith("application/json") else None
        if r.status_code != 401 or detail not in ("Sign in to continue.", "Your session has ended. Sign in again."):
            wrong[name] = (r.status_code, r.text[:100])
    assert not wrong, f"{method} {path} answered something other than the 401 sentence to: {wrong}"


@pytest.fixture(scope="module")
def suspended(client) -> dict:
    _reset_limits()
    h, uid, _ = _person(client, "Suspended")

    async def ban(s):
        from app.db import utcnow
        from app.models import User

        (await s.get(User, uid)).banned_at = utcnow()

    _db(client, ban)
    return h


@pytest.mark.parametrize("key", SESSION_ROUTES, ids=_label)
def test_a_suspended_account_is_refused_everywhere(client, suspended, key):
    method, path = key
    r = client.request(method, _url(path), headers=suspended)
    assert r.status_code == 403 and r.json()["detail"] == SUSPENDED, (r.status_code, r.text[:120])


@pytest.mark.parametrize("key", PUBLIC_ROUTES, ids=_label)
def test_public_routes_answer_without_a_session_and_never_with_a_500(client, key):
    """The other half of the table: what is listed as public really is (no 401/403), and an empty call is a clean
    answer, not a crash."""
    method, path = key
    if method == "WS":
        return
    r = client.request(method, _url(path))
    assert r.status_code not in (401, 403) and r.status_code < 500, (r.status_code, r.text[:120])


# ---- a linked browser, a sign-in token, the operator's site, metrics ----------------------------------------------

@pytest.fixture(scope="module")
def owner(client):
    """Someone with a phone, a linked browser (certified), a second browser the phone never certified, and a fresh
    sign-in token with no device."""
    _reset_limits()
    o = SimpleNamespace()
    o.h, o.id, o.keys = _person(client, "Owner")
    o.web_h, o.web_id, o.web_keys, _ = link_web(client, o.h, o.keys)
    o.raw_h, o.raw_id, _, _ = link_web(client, o.h, o.keys, name="N5a2 never certified", certify=False)
    return o


@pytest.mark.parametrize("key", PHONE_ROUTES, ids=_label)
def test_a_linked_browser_is_refused_where_only_the_phone_may_act(client, owner, key):
    method, path = key
    for name, h in (("a certified browser", owner.web_h), ("an uncertified browser", owner.raw_h)):
        r = client.request(method, _url(path), headers=h)
        assert r.status_code == 403 and r.json()["detail"] == "Only your phone can do this.", (name, r.status_code, r.text[:120])


def test_a_linked_browser_cannot_link_certify_or_take_the_identity(client, owner):
    """The three phone-only rules that are checked inside the handler (the table marks them)."""
    start = client.post("/api/devices/link/start", json={"name": "N5a2 second", "kind": "web", **DeviceKeys().public()}).json()
    r = client.post("/api/devices/link/approve", json={"code": start["qr_text"]}, headers=owner.web_h)
    assert r.status_code == 403, (r.status_code, r.text)
    cert = owner.web_keys.cert_for(owner.raw_id, owner.web_keys.sign_pk)  # a browser "certifying" with its own key
    r = client.post("/api/keys/certify", json={"device_id": owner.raw_id, "cert": cert}, headers=owner.web_h)
    assert r.status_code == 403, (r.status_code, r.text)
    mine = DeviceKeys()
    r = client.post("/api/keys/device", json={"kind": "phone", **mine.public(), "cert": mine.self_cert(owner.id)}, headers=owner.web_h)
    assert r.status_code == 403, (r.status_code, r.text)
    devices = {d["id"]: d for d in client.get("/api/devices", headers=owner.h).json()}
    assert devices[owner.id]["sign_pk"] == owner.keys.sign_pk and devices[owner.raw_id]["active"] is False


@pytest.mark.parametrize("key", SENDER_ROUTES, ids=_label)
def test_only_a_certified_device_may_send(client, owner, key):
    """A browser the phone never certified is signed in but may not send (400 before the body is looked at)."""
    method, path = key
    r = client.request(method, _url(path), headers=owner.raw_h)
    assert r.status_code == 400 and "certified" in r.json()["detail"], (r.status_code, r.text[:120])


_ADMIN_HASH: list[str] = []


@pytest.fixture
def admin_site():
    """/admin switched on with a password nobody in this test knows, and a browser with no cookies at all (the shared
    client may carry an operator cookie from another test file)."""
    if not _ADMIN_HASH:
        _ADMIN_HASH.append(hash_admin_password("n5a2-" + b64u(__import__("os").urandom(18)), settings.secret_key))
    old, settings.admin_password_hash = settings.admin_password_hash, _ADMIN_HASH[0]
    try:
        yield TestClient(app, follow_redirects=False)
    finally:
        settings.admin_password_hash = old


@pytest.mark.parametrize("key", OPERATOR_ROUTES, ids=_label)
def test_an_app_account_is_not_an_operator(client, admin_site, owner, key):
    """Signed in as an ordinary account (or as nobody), /admin gives its sign-in page and nothing else: every other
    route sends the browser to the sign-in page, or answers 403 / 404. No operator cookie is ever handed out."""
    method, path = key
    for name, headers in (("nobody", {}), ("an app account", owner.h)):
        r = admin_site.request(method, _url(path), headers=headers)
        if key == ("GET", "/admin/login"):
            assert r.status_code == 200, (name, r.status_code)
        elif r.status_code == 303:
            assert r.headers["location"] == "/admin/login", (name, r.headers["location"])
        else:
            assert r.status_code in (403, 404), (name, r.status_code, r.text[:120])
        assert "hey_admin=" not in r.headers.get("set-cookie", ""), f"{name} was given an operator session by {method} {path}"


@pytest.mark.parametrize("key", OPERATOR_ROUTES, ids=_label)
def test_the_operator_site_does_not_exist_without_a_password(client, owner, key):
    method, path = key
    old, settings.admin_password_hash = settings.admin_password_hash, ""
    try:
        r = TestClient(app, follow_redirects=False).request(method, _url(path), headers=owner.h)
    finally:
        settings.admin_password_hash = old
    assert r.status_code == 404, (r.status_code, r.text[:120])


def test_an_app_account_cannot_read_the_metrics(client, owner):
    for headers in ({}, owner.h, owner.web_h):
        assert client.get("/metrics", headers=headers).status_code == 404


_NEEDS_QUERY = {"/api/username/check": "?u=n5a2_free_name"}  # GET routes that are a 422 without their question


def test_the_right_person_is_let_in(client, owner):
    """The control for everything above: the same calls, with a live session, are not refused. Only GET routes with
    no id (they change nothing)."""
    refused = {}
    for method, path in SESSION_ROUTES:
        if method == "GET" and "{" not in path:
            r = client.get(path + _NEEDS_QUERY.get(path, ""), headers=owner.h)
            if r.status_code not in (200, 404):  # 404: "No ID photo on file."
                refused[path] = (r.status_code, r.text[:80])
    assert not refused, refused


# ---- 3. the wrong person --------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def world(client):
    """Alice and what is hers. bob: her connection, a plain member of her groups. eve: a stranger with a complete
    profile. mallory: was a connection, then Alice blocked her. dave: has a request from Alice waiting. carol: in
    Alice's community, not in its group."""
    _reset_limits()
    w = SimpleNamespace(nobody=NOBODY, far=FAR)
    for name in ("alice", "bob", "eve", "mallory", "dave", "carol"):
        h, uid, keys = _person(client, name.capitalize())
        setattr(w, name, h)
        setattr(w, name + "_id", uid)
        setattr(w, name + "_keys", keys)
    _reset_limits()
    for other in ("bob", "mallory", "carol"):
        _connect(client, w.alice, w.alice_id, getattr(w, other), getattr(w, other + "_id"))

    # Alice's chat with Bob: a text, a file, a view-once photo, two scheduled messages (one with a file), a pin
    w.msg_ab = send(client, w.alice, w.bob_id).json()["id"]
    w.att_ab = _upload(client, w.alice, w.bob_id)
    w.msg_file_ab = send(client, w.alice, w.bob_id, kind="file", attachment_id=w.att_ab).json()["id"]
    w.att_vo = _upload(client, w.alice, w.bob_id, kind="viewonce")
    w.vo_ab = send(client, w.alice, w.bob_id, kind="viewonce", attachment_id=w.att_vo).json()["id"]
    w.sched_ab = send(client, w.alice, w.bob_id, extra={"deliver_at": _later()}).json()["id"]
    w.att_sched = _upload(client, w.alice, w.bob_id)
    w.sched_file_ab = send(client, w.alice, w.bob_id, kind="file", attachment_id=w.att_sched, extra={"deliver_at": _later()}).json()["id"]
    assert client.post(f"/api/messages/{w.msg_ab}/pin", headers=w.alice).status_code == 200
    assert client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=w.alice).status_code == 200

    # Alice's chat with Mallory, from before the block
    w.msg_ax = send(client, w.alice, w.mallory_id).json()["id"]
    w.msg_xa = send(client, w.mallory, w.alice_id).json()["id"]
    assert client.post(f"/api/users/{w.mallory_id}/block", headers=w.alice).status_code == 200

    r = client.post("/api/requests", json={"to": w.dave_id}, headers=w.alice)
    assert r.status_code == 201, r.text
    w.req_ad = r.json()["request_id"]

    # a group (Alice admin, Bob member) with a message, a file, a scheduled message, a pin and a photo
    w.group = client.post("/api/groups", json={"name": "N5a2 Group", "members": [w.bob_id]}, headers=w.alice).json()["id"]
    w.gmsg = _group_send(client, w.alice, w.group)
    r = client.post(f"/api/groups/{w.group}/attachments?kind=file", files=_blob(), headers=w.alice)
    assert r.status_code == 201, r.text
    w.gatt = r.json()["id"]
    w.gmsg_file = _group_send(client, w.alice, w.group, kind="file", attachment_id=w.gatt)
    w.gsched = _group_send(client, w.alice, w.group, deliver_at=_later())
    assert client.post(f"/api/groups/{w.group}/messages/{w.gmsg}/pin", headers=w.alice).status_code == 200
    assert client.post(f"/api/groups/{w.group}/avatar", files={"file": ("g.jpg", JPG, "image/jpeg")}, headers=w.alice).status_code == 200

    # a community (Alice admin; Bob and Carol members) and a group in it (Alice admin, Bob member; not Carol)
    w.com = client.post("/api/groups", json={"name": "N5a2 Community", "kind": "community", "members": [w.bob_id, w.carol_id]}, headers=w.alice).json()["id"]
    w.sub = client.post("/api/groups", json={"name": "N5a2 Sub", "parent_id": w.com, "members": [w.bob_id]}, headers=w.alice).json()["id"]
    w.submsg = _group_send(client, w.alice, w.sub)

    # Alice's linked browser, and a call from Alice ringing on Bob's phone (written straight into the table: a real
    # ring needs Bob's socket and times out after 45 s)
    _, w.web_id, _, _ = link_web(client, w.alice, w.alice_keys)

    async def ring(s):
        from app.models import Call

        c = Call(caller_id=w.alice_id, callee_id=w.bob_id, kind="audio")
        s.add(c)
        await s.flush()
        return c.id

    w.call = _db(client, ring)
    w.cert = b64u(b"\x01" * 64)
    w.before = _snapshot(client, w)
    return w


def _snapshot(client, w) -> dict:
    """Everything of Alice's (and Bob's side of their chat) that a wrong caller could have changed, without the
    fields that move by themselves (online, last seen, timestamps)."""
    a, b = w.alice, w.bob

    def get(path, h=a):
        r = client.get(path, headers=h)
        assert r.status_code == 200, (path, r.status_code, r.text[:120])
        return r.json()

    def msg(m):
        return (m["id"], m["kind"], m["read"], m["opened"], m["deleted"], m["flag"], m["scheduled"], m["attachment_id"])

    me = get("/api/me")
    snap = {
        "me": {k: me[k] for k in ("name", "username", "has_avatar", "alias", "alias_enabled", "discoverable", "read_receipts",
                                  "profile_photo_visibility", "last_seen_visibility", "about_visibility", "sos_wiped_at")},
        "sos": get("/api/me/sos")["after_seconds"],
        "contacts": sorted((c["id"], str(c["mine"]), str(c["theirs"])) for c in get("/api/contacts")),
        "chat as alice": [msg(m) for m in get(f"/api/messages/{w.bob_id}")],
        "chat as bob": [msg(m) for m in get(f"/api/messages/{w.alice_id}", b)],
        "chats": sorted((c["contact"]["id"], c["disappearing_seconds"], c["pinned_message_id"], c["unread"]) for c in get("/api/conversations")),
        "bob's chats": sorted((c["contact"]["id"], c["disappearing_seconds"], c["pinned_message_id"], c["unread"]) for c in get("/api/conversations", b)),
        "scheduled": sorted((s["id"], s["chat"]) for s in get("/api/messages/scheduled")),
        "requests": sorted(r["id"] for kind in ("incoming", "outgoing") for r in get("/api/requests")[kind]),
        "dave's requests": sorted(r["id"] for r in get("/api/requests", w.dave)["incoming"]),
        "blocks": sorted(p["id"] for p in get("/api/blocks")),
        "devices": sorted((d["id"], d["kind"], d["active"]) for d in get("/api/devices")),
        "calls": sorted((c["id"], c["status"]) for c in get("/api/calls")),
        "groups": sorted(g["id"] for g in get("/api/groups")),
        "files": (client.get(f"/api/attachments/{w.att_ab}", headers=a).status_code,
                  client.get(f"/api/groups/{w.group}/attachments/{w.gatt}", headers=a).status_code,
                  client.get(f"/api/groups/{w.group}/avatar", headers=a).status_code),
    }
    for gid in (w.group, w.com, w.sub):
        g = get(f"/api/groups/{gid}")
        snap[gid] = {
            "group": (g["name"], g["description"], g["member_count"], g["disappearing_seconds"], g["pinned_message_id"], g["has_avatar"], g["unread"]),
            "members": sorted((m["id"], m["role"]) for m in get(f"/api/groups/{gid}/members")),
            "messages": [(m["id"], m["kind"], m["deleted"], m["attachment_id"], m["scheduled"]) for m in get(f"/api/groups/{gid}/messages")],
            "bob unread": get(f"/api/groups/{gid}", b)["unread"],
        }
    return snap


@dataclass(frozen=True)
class Case:
    actor: str  # who calls: a name in the world
    method: str
    route: str  # the route template, exactly as served
    expect: tuple  # the status codes that are a correct answer
    ids: tuple = ()  # (path parameter, name of a world value) pairs
    json: dict | None = None  # a "$name" string is replaced by the world value of that name
    data: dict | None = None
    file: bool = False
    query: str = ""
    has: tuple = ()  # (key, value) pairs the JSON answer must carry (for the few 2xx answers)
    why: str = field(default="", compare=False)

    @property
    def label(self) -> str:
        return f"{self.actor}: {self.method} {self.route} {dict(self.ids) or ''}".strip()


def _g(actor, method, tail, expect, json=None, file=False, query="", group="group", why="", **ids):
    """A case on /api/groups/{group_id}…"""
    return Case(actor, method, "/api/groups/{group_id}" + tail, expect, (("group_id", group), *ids.items()), json=json, file=file, query=query,
                why=why)


TEXT = {"kind": "text", "envelopes": []}
CASES = [
    # ---- people, photos, requests, blocks, keys
    Case("mallory", "GET", "/api/people/{user_id}", (404,), (("user_id", "alice_id"),), why="Alice blocked her"),
    Case("mallory", "GET", "/api/users/{user_id}/avatar", (404,), (("user_id", "alice_id"),), why="Alice blocked her"),
    Case("eve", "POST", "/api/users/{user_id}/block", (200,), (("user_id", "dave_id"),), why="anyone may block anyone: only Eve's own list changes"),
    Case("eve", "POST", "/api/users/{user_id}/block", (404,), (("user_id", "nobody"),)),
    Case("eve", "POST", "/api/users/{user_id}/unblock", (200,), (("user_id", "mallory_id"),), why="removes only Eve's own block: Alice's stays"),
    Case("eve", "POST", "/api/requests/{request_id}/accept", (404,), (("request_id", "req_ad"),)),
    Case("eve", "POST", "/api/requests/{request_id}/decline", (404,), (("request_id", "req_ad"),)),
    Case("eve", "POST", "/api/requests/{request_id}/cancel", (404,), (("request_id", "req_ad"),)),
    Case("alice", "POST", "/api/requests/{request_id}/accept", (404,), (("request_id", "req_ad"),), why="the sender cannot accept her own request"),
    Case("dave", "POST", "/api/requests/{request_id}/cancel", (404,), (("request_id", "req_ad"),), why="the recipient declines, only the sender cancels"),
    Case("eve", "GET", "/api/keys/{user_id}", (403,), (("user_id", "alice_id"),)),
    Case("mallory", "GET", "/api/keys/{user_id}", (403,), (("user_id", "alice_id"),), why="Alice blocked her"),
    Case("mallory", "POST", "/api/requests", (404,), json={"to": "$alice_id"}, why="Alice blocked her"),
    # ---- contacts and 1:1 chats
    Case("eve", "POST", "/api/contacts/{user_id}/remove", (404,), (("user_id", "alice_id"),)),
    Case("eve", "GET", "/api/contacts/{user_id}/permissions", (404,), (("user_id", "alice_id"),)),
    Case("mallory", "GET", "/api/contacts/{user_id}/permissions", (404,), (("user_id", "alice_id"),)),
    Case("eve", "PATCH", "/api/contacts/{user_id}/permissions", (404,), (("user_id", "alice_id"),), json={"allow_messages": False}),
    Case("mallory", "PATCH", "/api/contacts/{user_id}/permissions", (404,), (("user_id", "alice_id"),), json={"allow_messages": False}),
    Case("eve", "PUT", "/api/conversations/{user_id}/disappearing", (404,), (("user_id", "alice_id"),), json={"seconds": 300}),
    Case("mallory", "PUT", "/api/conversations/{user_id}/disappearing", (404,), (("user_id", "alice_id"),), json={"seconds": 300}),
    Case("eve", "GET", "/api/messages/{user_id}", (404,), (("user_id", "alice_id"),)),
    Case("mallory", "GET", "/api/messages/{user_id}", (404,), (("user_id", "alice_id"),), why="Alice blocked her"),
    Case("eve", "POST", "/api/messages", (403,), json={"to": "$alice_id", **TEXT}),
    Case("mallory", "POST", "/api/messages", (403,), json={"to": "$alice_id", **TEXT}, why="Alice blocked her"),
    Case("eve", "POST", "/api/messages/read", (200,), json={"with_user": "$alice_id", "up_to": FAR}, has=(("updated", 0),), why="nothing was sent to Eve"),
    Case("eve", "POST", "/api/messages/{message_id}/opened", (404,), (("message_id", "vo_ab"),)),
    Case("alice", "POST", "/api/messages/{message_id}/opened", (404,), (("message_id", "vo_ab"),), why="the sender cannot open it for the recipient"),
    Case("eve", "POST", "/api/messages/{message_id}/flag", (404,), (("message_id", "vo_ab"),), json={"reason": "screenshot"}),
    Case("alice", "POST", "/api/messages/{message_id}/flag", (404,), (("message_id", "vo_ab"),), json={"reason": "screenshot"}),
    Case("eve", "DELETE", "/api/messages/{message_id}", (404,), (("message_id", "msg_ab"),)),
    Case("bob", "DELETE", "/api/messages/{message_id}", (404,), (("message_id", "msg_ab"),), why="only the sender deletes for everyone"),
    Case("bob", "DELETE", "/api/messages/{message_id}", (404,), (("message_id", "sched_ab"),), why="not delivered yet: it does not exist for Bob"),
    Case("eve", "POST", "/api/messages/{message_id}/send-now", (404,), (("message_id", "sched_ab"),)),
    Case("bob", "POST", "/api/messages/{message_id}/send-now", (404,), (("message_id", "sched_ab"),)),
    Case("eve", "POST", "/api/messages/{message_id}/pin", (404,), (("message_id", "msg_ab"),)),
    Case("bob", "POST", "/api/messages/{message_id}/pin", (404,), (("message_id", "sched_ab"),)),
    Case("mallory", "POST", "/api/messages/{message_id}/pin", (404,), (("message_id", "msg_ax"),), why="Alice blocked her"),
    Case("eve", "DELETE", "/api/messages/{message_id}/pin", (404,), (("message_id", "msg_ab"),)),
    Case("bob", "DELETE", "/api/messages/{message_id}/pin", (404,), (("message_id", "sched_ab"),), why="not delivered yet: it does not exist for Bob"),
    Case("mallory", "DELETE", "/api/messages/{message_id}/pin", (404,), (("message_id", "msg_ax"),)),
    Case("eve", "POST", "/api/attachments", (403,), data={"to": "$alice_id", "kind": "file"}, file=True),
    Case("mallory", "POST", "/api/attachments", (403,), data={"to": "$alice_id", "kind": "file"}, file=True),
    Case("eve", "GET", "/api/attachments/{att_id}", (404,), (("att_id", "att_ab"),)),
    Case("eve", "GET", "/api/attachments/{att_id}", (404,), (("att_id", "gatt"),)),
    Case("bob", "GET", "/api/attachments/{att_id}", (404,), (("att_id", "gatt"),), why="a group's file is not served through the 1:1 route"),
    Case("bob", "GET", "/api/attachments/{att_id}", (404,), (("att_id", "att_sched"),), why="its message is not delivered yet"),
    Case("alice", "GET", "/api/attachments/{att_id}", (403,), (("att_id", "att_vo"),), why="only the recipient opens a view-once photo"),
    # ---- calls
    Case("eve", "POST", "/api/calls", (403,), json={"to": "$alice_id", "kind": "audio"}),
    Case("mallory", "POST", "/api/calls", (403,), json={"to": "$alice_id", "kind": "video"}, why="Alice blocked her"),
    Case("eve", "POST", "/api/calls/{call_id}/answer", (404,), (("call_id", "call"),)),
    Case("eve", "POST", "/api/calls/{call_id}/decline", (404,), (("call_id", "call"),)),
    Case("eve", "POST", "/api/calls/{call_id}/end", (404,), (("call_id", "call"),)),
    Case("alice", "POST", "/api/calls/{call_id}/answer", (409,), (("call_id", "call"),), why="the caller cannot answer her own call"),
    Case("alice", "POST", "/api/calls/{call_id}/decline", (409,), (("call_id", "call"),)),
    # ---- devices and keys
    Case("eve", "DELETE", "/api/devices/{device_id}", (404,), (("device_id", "web_id"),)),
    Case("eve", "DELETE", "/api/devices/{device_id}", (404,), (("device_id", "alice_id"),), why="Alice's phone (its device id is her user id)"),
    Case("eve", "POST", "/api/keys/certify", (404,), json={"device_id": "$web_id", "cert": "$cert"}),
    # ---- reports
    Case("eve", "POST", "/api/reports", (404,), json={"user_id": "$alice_id", "group_id": "$group", "reason": "spam"}, why="she is not in that group"),
    # ---- a group, by a stranger
    _g("eve", "GET", "", (404,)),
    _g("eve", "PATCH", "", (404,), json={"name": "N5a2 taken over"}),
    _g("eve", "GET", "/keys", (404,)),
    _g("eve", "GET", "/members", (404,)),
    _g("eve", "POST", "/members", (404,), json={"members": ["$eve_id"]}),
    _g("eve", "POST", "/join", (404,)),
    _g("eve", "POST", "/join", (404,), group="sub"),
    _g("eve", "POST", "/leave", (404,)),
    _g("eve", "POST", "/members/{user_id}/remove", (404,), user_id="bob_id"),
    _g("eve", "POST", "/members/{user_id}/admin", (404,), user_id="eve_id"),
    _g("eve", "DELETE", "/members/{user_id}/admin", (404,), user_id="alice_id"),
    _g("eve", "GET", "/world", (404,)),
    _g("eve", "POST", "/avatar", (404,), file=True),
    _g("eve", "GET", "/avatar", (404,)),
    _g("eve", "GET", "/messages", (404,)),
    _g("eve", "POST", "/messages", (404,), json=TEXT),
    _g("eve", "POST", "/attachments", (404,), file=True),
    _g("eve", "GET", "/attachments/{att_id}", (404,), att_id="gatt"),
    _g("eve", "POST", "/read", (404,), query=f"up_to={FAR}"),
    _g("eve", "DELETE", "/messages/{message_id}", (404,), message_id="gmsg"),
    _g("eve", "POST", "/messages/{message_id}/send-now", (404,), message_id="gsched"),
    _g("eve", "POST", "/messages/{message_id}/pin", (404,), message_id="gmsg"),
    _g("eve", "DELETE", "/messages/{message_id}/pin", (404,), message_id="gmsg"),
    Case("eve", "POST", "/api/groups", (404,), json={"name": "N5a2 inside", "parent_id": "$com"}, why="she is not in that community"),
    Case("eve", "POST", "/api/groups", (201,), json={"name": "N5a2 uninvited", "members": ["$alice_id", "$bob_id"]}, has=(("member_count", 1),),
         why="she may make a group, but people who are not her connections are left out"),
    # ---- a group, by a plain member (Bob), where only admins or the sender may act
    _g("bob", "PATCH", "", (403,), json={"name": "N5a2 renamed", "disappearing_seconds": 300}),
    _g("bob", "POST", "/members", (403,), json={"members": ["$dave_id"]}),
    _g("bob", "POST", "/members/{user_id}/remove", (403,), user_id="alice_id"),
    _g("bob", "POST", "/members/{user_id}/admin", (403,), user_id="bob_id"),
    _g("bob", "DELETE", "/members/{user_id}/admin", (403,), user_id="alice_id"),
    _g("bob", "POST", "/avatar", (403,), file=True),
    _g("bob", "DELETE", "/messages/{message_id}", (404,), message_id="gmsg"),
    _g("bob", "DELETE", "/messages/{message_id}", (404,), message_id="gsched"),
    _g("bob", "POST", "/messages/{message_id}/send-now", (404,), message_id="gsched"),
    _g("bob", "POST", "/messages/{message_id}/pin", (404,), message_id="gsched"),
    _g("bob", "POST", "/messages/{message_id}/pin", (404,), message_id="submsg", why="a message of another group"),
    _g("bob", "DELETE", "/messages/{message_id}", (404,), message_id="submsg"),
    _g("bob", "GET", "/attachments/{att_id}", (404,), group="com", att_id="gatt", why="a file of another group"),
    _g("bob", "GET", "/attachments/{att_id}", (404,), att_id="att_ab", why="a 1:1 file through the group route"),
    _g("bob", "POST", "/messages", (403,), json=TEXT, group="com", why="only a community's admins post in its own chat"),
    # ---- a group inside a community, by a community member who is not in it (Carol): she may see that it exists
    _g("carol", "GET", "/keys", (404,), group="sub"),
    _g("carol", "GET", "/messages", (404,), group="sub"),
    _g("carol", "POST", "/messages", (404,), json=TEXT, group="sub"),
    _g("carol", "GET", "/world", (404,), group="sub"),
    _g("carol", "POST", "/attachments", (404,), file=True, group="sub"),
    _g("carol", "POST", "/read", (404,), query=f"up_to={FAR}", group="sub"),
    _g("carol", "POST", "/messages/{message_id}/pin", (404,), group="sub", message_id="submsg"),
    _g("carol", "DELETE", "/messages/{message_id}/pin", (404,), group="sub", message_id="submsg"),
    _g("carol", "DELETE", "/messages/{message_id}", (404,), group="sub", message_id="submsg"),
    _g("carol", "PATCH", "", (404,), json={"name": "N5a2 carol's now"}, group="sub"),
    _g("carol", "POST", "/members/{user_id}/remove", (404,), group="sub", user_id="bob_id"),
]


def _resolve(value, w):
    if isinstance(value, str) and value.startswith("$"):
        return getattr(w, value[1:])
    if isinstance(value, dict):
        return {k: _resolve(v, w) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve(v, w) for v in value]
    return value


def _call(client, w, case: Case):
    path = case.route
    for param, name in case.ids:
        path = path.replace("{" + param + "}", str(getattr(w, name)))
    assert "{" not in path, f"{case.label}: a path parameter has no value"
    kwargs: dict = {"headers": getattr(w, case.actor)}
    if case.json is not None:
        kwargs["json"] = _resolve(case.json, w)
    if case.data is not None:
        kwargs["data"] = _resolve(case.data, w)
    if case.file:
        kwargs["files"] = {"file": ("x.jpg", JPG, "image/jpeg")}
    return client.request(case.method, path + ("?" + case.query if case.query else ""), **kwargs)


def test_every_route_that_takes_an_id_is_tried_by_the_wrong_person():
    """The matrix cannot fall behind the app: a new route with an id in its path needs a case, and a case must name
    a route that exists."""
    tried = {(c.method, c.route) for c in CASES}
    unknown = sorted(tried - set(RULES))
    assert not unknown, f"cases for routes that are not served: {unknown}"
    untried = sorted(k for k in SESSION_ROUTES if "{" in k[1] and k not in tried)
    assert not untried, f"routes that take an id and have no wrong-person case in CASES: {untried}"


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.label)
def test_the_wrong_person_is_refused_and_changes_nothing(client, world, case):
    r = _call(client, world, case)
    assert r.status_code in case.expect, f"{case.label} ({case.why}): {r.status_code} {r.text[:200]}"
    if r.status_code >= 400:
        assert "N5a2" not in r.text, f"{case.label}: the refusal names someone: {r.text[:200]}"
    for key, value in case.has:
        assert r.json()[key] == value, f"{case.label}: {key} = {r.json()[key]!r}, expected {value!r}"
    if case.method != "GET":
        after = _snapshot(client, world)
        changed = {k: (world.before[k], after[k]) for k in after if after[k] != world.before[k]}
        assert not changed, f"{case.label} changed what is Alice's: {changed}"


def test_the_world_is_what_the_cases_assume(client, world):
    """The control for the matrix: the same things, asked by the right person, are there. Without this a typo in a
    world id would make every 404 above pass for the wrong reason."""
    w = world
    ok = {
        "bob reads the chat": client.get(f"/api/messages/{w.alice_id}", headers=w.bob),
        "bob downloads the file": client.get(f"/api/attachments/{w.att_ab}", headers=w.bob),
        "bob reads the group": client.get(f"/api/groups/{w.group}/messages", headers=w.bob),
        "bob downloads the group file": client.get(f"/api/groups/{w.group}/attachments/{w.gatt}", headers=w.bob),
        "bob fetches alice's keys": client.get(f"/api/keys/{w.alice_id}", headers=w.bob),
        "eve reads alice's public profile": client.get(f"/api/people/{w.alice_id}", headers=w.eve),
        "eve sees alice's photo (set to everyone)": client.get(f"/api/users/{w.alice_id}/avatar", headers=w.eve),
        "carol sees the community's group exists": client.get(f"/api/groups/{w.sub}", headers=w.carol),
        "carol sees its member list": client.get(f"/api/groups/{w.sub}/members", headers=w.carol),
        "dave has the request": client.get("/api/requests", headers=w.dave),
        "alice sees her scheduled messages": client.get("/api/messages/scheduled", headers=w.alice),
    }
    wrong = {k: (r.status_code, r.text[:80]) for k, r in ok.items() if r.status_code != 200}
    assert not wrong, wrong
    chat = {m["id"]: m for m in ok["bob reads the chat"].json()}
    assert set(chat) == {w.msg_ab, w.msg_file_ab, w.vo_ab}, "Bob sees the three delivered messages and neither scheduled one"
    assert chat[w.vo_ab]["kind"] == "viewonce" and not chat[w.vo_ab]["opened"]
    assert [r["id"] for r in ok["dave has the request"].json()["incoming"]] == [w.req_ad]
    assert {s["id"] for s in ok["alice sees her scheduled messages"].json()} == {w.sched_ab, w.sched_file_ab, w.gsched}
    # (the chat with Mallory from before the block stays in Alice's own list: blocking hides Alice, not her history)
    assert (w.bob_id, 0, w.msg_ab, 0) in w.before["chats"] and w.before["blocks"] == [w.mallory_id]
    assert w.before[w.group]["members"] == sorted([(w.alice_id, "admin"), (w.bob_id, "member")])
    assert (w.call, "ringing") in w.before["calls"] and w.before["files"] == (200, 200, 200)
    # and the right person can still do what the wrong one was refused: Bob opens the view-once photo exactly once
    assert client.get(f"/api/attachments/{w.att_vo}", headers=w.bob).status_code == 200


# ---- the table as Markdown (ROUTES.md) ------------------------------------------------------------------------------

def render_markdown() -> str:
    served = served_routes()
    tried: dict[tuple[str, str], list[str]] = {}
    for c in CASES:
        who = {"eve": "a stranger", "mallory": "someone the owner blocked", "bob": "a plain member / the other side",
               "carol": "a community member outside the group", "alice": "the owner herself", "dave": "the recipient"}[c.actor]
        entry = f"{who}: {'/'.join(str(s) for s in c.expect)}"
        if entry not in tried.setdefault((c.method, c.route), []):
            tried[(c.method, c.route)].append(entry)
    needs = {PUBLIC: "nothing", USER: "a session", PHONE: "a session, phone only", SENDER: "a session, certified device",
             OPERATOR: "operator cookie", METRICS: "metrics token", SOCKET: "session token in the handshake"}
    lines = [
        "# Hey server: every route, who may call it, on whose data",
        "",
        "Generated from the running app: `cd server && python tests/test_sec_n5_a2_routes.py`.",
        "The routes, handlers and the `Needs` column's basis are read from the FastAPI app itself; the rule text and the",
        "wrong-person cases are `RULES` and `CASES` in that file, and its tests fail when the app and this table disagree.",
        "",
        "- **a session**: `Authorization: Bearer` token of an account (phone, linked browser, or the 24-hour sign-in token).",
        "  No token, a dead token: 401. A suspended account: 403. Tried on every such route.",
        "- **phone only**: a linked browser's token is answered 403.",
        "- **certified device**: a device the phone has not certified is answered 400 and cannot send.",
        "- **Wrong person**: the status each wrong caller gets in the test matrix (`-` = the route takes no id of someone else's).",
        "",
        f"{len(served)} routes: " + ", ".join(f"{sum(1 for k in served if RULES[k][0] == w)} {w}" for w in (PUBLIC, USER, PHONE, SENDER, OPERATOR, METRICS, SOCKET)) + ".",
        "",
        "| Method | Path | Handler | Needs | Who may call it, on whose data | Wrong person gets |",
        "|---|---|---|---|---|---|",
    ]
    for key in sorted(served, key=lambda k: (k[1].replace("{", "~"), k[0])):
        r = served[key]
        who, rule = RULES[key]
        lines.append(f"| {r.method} | `{r.path}` | `{r.handler}` | {needs[who]} | {rule} | {'; '.join(tried.get(key, [])) or '-'} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.stdout.write(render_markdown())
