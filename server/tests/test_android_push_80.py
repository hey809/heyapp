"""8.0 — Android push through Firebase Cloud Messaging (HTTP v1), alongside APNs. The HTTP layer is mocked, so
nothing leaves the machine: one MockTransport stands in for both the OAuth2 token endpoint and fcm.googleapis.com.

The first test in this file is the one that matters most: **an FCM registration token is mixed case and up to ~4096
characters, and it must be stored exactly as sent.** The iOS rule (64–200 hex, lowercased) applied to an Android
token rejects it outright — that bug shipped once before.
"""

import json

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from e2ee_helpers import token_of
from test_appstore_52 import TOKEN_B, VOIP_B, _device_row, _register, apple  # noqa: F401  (apple is a fixture)
from test_features_51 import _connect, _group_post, _me, _next, send
from test_two_phones import sign_in

from app.config import settings
from app.push import apns, fcm, thread_id

# A real FCM registration token: an instance id, a colon, then a long base64url blob. Mixed case throughout.
FCM_TOKEN = "cXwL9rT2Sk6PqA8vNdZ0eF:APA91bH" + "Kj7_xQ2mVz-9NpRtYuIoPaSdFgHjKlZxCvBnM4w5E6r7T8y9U0i1O2p3A4s5D6f7G8h9J0k1L2z3X4c5V6b7N8m9Q0w1E2r3T4y5U6i7O8p9"
FCM_TOKEN_2 = "bQzR4nM8Ty1XcV7uJh2WsE:APA91bG" + "Zx9_wQ8nUv-4MpStXrIoPaSdFgHjKlZxCvBnM4w5E6r7T8y9U0i1O2p3A4s5D6f7G8h9J0k1L2z3X4c5V6b7N8m9Q0w1E2r3T4y5U6i7O8p0"
PROJECT = "hey-test-project"


# ---- the fake Google -------------------------------------------------------------------------------------------

class FakeGoogle:
    """Stands in for oauth2.googleapis.com and fcm.googleapis.com: records every send, answers 200 unless told
    otherwise per token, and counts how many access tokens were minted."""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.answers: dict[str, list[tuple[int, dict]]] = {}
        self.token_grants: list[dict] = []
        self.expires_in = 3599

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            body = dict(p.split("=", 1) for p in request.content.decode().split("&"))
            self.token_grants.append(body)
            return httpx.Response(200, json={"access_token": f"ya29.fake-{len(self.token_grants)}",
                                             "expires_in": self.expires_in, "token_type": "Bearer"})
        payload = json.loads(request.content)
        token = payload["message"]["token"]
        self.requests.append({"host": request.url.host, "path": request.url.path, "headers": dict(request.headers),
                              "message": payload["message"], "token": token})
        queue = self.answers.get(token)
        if queue:
            status, body = queue.pop(0)
            return httpx.Response(status, json=body)
        return httpx.Response(200, json={"name": f"projects/{PROJECT}/messages/1"})

    def to(self, token: str) -> list[dict]:
        return [r for r in self.requests if r["token"] == token]

    @property
    def assertions(self) -> list[dict]:
        """The signed JWT of every token grant, decoded without verifying (the key is checked separately)."""
        return [jwt.decode(g["assertion"], options={"verify_signature": False}) for g in self.token_grants]


@pytest.fixture
def google(client, monkeypatch, tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    creds = tmp_path / "hey-fcm.json"
    creds.write_text(json.dumps({
        "type": "service_account", "project_id": PROJECT,
        "client_email": "hey-push@hey-test-project.iam.gserviceaccount.com",
        "private_key_id": "k1", "private_key": pem,
        "token_uri": "https://oauth2.googleapis.com/token",
    }), encoding="utf-8")
    monkeypatch.setattr(settings, "fcm_credentials_path", str(creds))
    monkeypatch.setattr(settings, "fcm_project_id", PROJECT)
    fake = FakeGoogle()
    client.portal.call(fcm.close)
    fcm.reset()
    fcm.transport = httpx.MockTransport(fake.handler)
    fake.public_key = key.public_key()
    yield fake
    client.portal.call(apns.drain)
    client.portal.call(fcm.close)
    fcm.transport = None
    fcm.reset()


def _drain(client):
    client.portal.call(apns.drain)


def _register_android(client, h, token=FCM_TOKEN):
    r = client.post("/api/push/register", json={"platform": "android", "token": token}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


# ---- THE bug: an FCM token is not an APNs token -----------------------------------------------------------------

def test_an_android_token_is_stored_exactly_as_sent(client):
    """Mixed case, colons, dashes, underscores, hundreds of characters. Lowercasing it or applying the iOS hex rule
    breaks Android push completely — and silently, because the register call would just 422 or store a wrong token."""
    a = sign_in(client, "+918100000001", "Anita Android", "anitaandroid80")
    a_id = _me(client, a)
    assert _register_android(client, a) == {"ok": True, "push": False}  # stored; FCM not configured here
    d = _device_row(client, a_id)
    assert d.push_token == FCM_TOKEN, "the token was altered on the way into the database"
    assert d.push_token != FCM_TOKEN.lower()
    assert any(c.isupper() for c in d.push_token) and any(c.islower() for c in d.push_token)
    assert d.push_platform == "android" and d.voip_token is None


def test_the_database_column_can_actually_hold_an_fcm_token():
    """The tests above run on SQLite, which ignores VARCHAR lengths — so they would pass with a column that
    cannot hold the token on the server the owner actually runs. On PostgreSQL a VARCHAR(200) `push_token`
    rejects any real FCM token with a DataError, and a btree index cannot hold one at all (the maximum index
    entry is about 2704 bytes). Asserted on the model and the migration, where it is visible on any database."""
    from sqlalchemy import Text

    from app.db import _ALTERS, _NEW_INDEXES
    from app.models import Device

    col = Device.__table__.c.push_token
    assert isinstance(col.type, Text) or col.type.length is None, \
        "devices.push_token must be TEXT: an FCM registration token is far longer than 200 characters"
    assert not col.index, "devices.push_token must not be indexed: a btree entry cannot hold a 4096-byte token"
    assert not any("ix_devices_push_token" in s and "CREATE" in s.upper() for s in _NEW_INDEXES)
    # an existing database is migrated, not just a fresh one
    joined = " ".join(_ALTERS)
    assert "devices" in joined and "push_token" in joined and "TEXT" in joined.upper()
    assert "DROP INDEX" in joined.upper() and "ix_devices_push_token" in joined


def test_a_very_long_android_token_is_accepted(client):
    a = sign_in(client, "+918100000002", "Bala Android", "balaandroid80")
    long_token = "aB9_x-Y:" + "Kk7_xQ2mVz-9NpRtYuIoPaSdFgHjKlZxCvBnM4w5E6r7T8y9U0i1O2p3A4s5D6f7G8h9" * 58
    assert 3900 < len(long_token) <= 4096, len(long_token)
    assert client.post("/api/push/register", json={"platform": "android", "token": long_token}, headers=a).status_code == 200
    assert _device_row(client, _me(client, a)).push_token == long_token


def test_android_and_ios_token_rules_are_separate(client):
    a = sign_in(client, "+918100000003", "Cita Rules", "citarules80")
    bad = [
        {"platform": "android", "token": "short"},                        # far too short
        {"platform": "android", "token": "has space" + "x" * 60},         # illegal character
        {"platform": "android", "token": "semi;colon" + "x" * 60},        # illegal character
        {"platform": "android", "token": FCM_TOKEN, "voip_token": VOIP_B},  # Android has no separate VoIP token
        {"platform": "android", "token": "x" * 4097},                     # longer than FCM allows
        {"platform": "ios", "token": FCM_TOKEN},                          # an FCM token is not an APNs token
        {"platform": "ios", "token": "xyz"},
        {"platform": "ios", "token": "ab" * 10},
        {"platform": "ios", "token": TOKEN_B, "voip_token": "nothex!"},
        {"platform": "windows", "token": TOKEN_B},
    ]
    for body in bad:
        assert client.post("/api/push/register", json=body, headers=a).status_code == 422, body
    # iOS is still normalised to lower case, as APNs wants
    _register(client, a, token="AB" * 32)
    assert _device_row(client, _me(client, a)).push_token == "ab" * 32


def test_one_phone_one_token_across_accounts_and_platforms(client):
    """Re-registering the same install under another account must take the token off the first, as for iOS."""
    a = sign_in(client, "+918100000004", "Dev One", "devone80")
    b = sign_in(client, "+918100000005", "Eka Two", "ekatwo80")
    a_id, b_id = _me(client, a), _me(client, b)
    _register_android(client, a)
    _register_android(client, b)
    assert _device_row(client, a_id).push_token is None
    assert _device_row(client, b_id).push_token == FCM_TOKEN
    assert client.delete("/api/push/register", headers=b).json() == {"ok": True}
    assert _device_row(client, b_id).push_token is None and _device_row(client, b_id).push_platform is None


# ---- message push ------------------------------------------------------------------------------------------------

def test_a_message_push_to_android_carries_no_content(client, google):
    a = sign_in(client, "+918100000011", "Farid Sender", "faridsender80")
    b = sign_in(client, "+918100000012", "Gita Android", "gitaandroid80")
    a_id, b_id = _me(client, a), _me(client, b)
    _connect(client, a, b)
    _register_android(client, b)

    assert send(client, a, b_id).status_code == 201
    _drain(client)
    [req] = google.to(FCM_TOKEN)
    tid = thread_id(pair=(a_id, b_id))
    assert req["host"] == "fcm.googleapis.com"
    assert req["path"] == f"/v1/projects/{PROJECT}/messages:send"
    assert req["headers"]["authorization"] == "Bearer ya29.fake-1"
    assert req["message"] == {
        "token": FCM_TOKEN,
        "data": {"type": "message", "title": "Hey", "body": "New message", "thread_id": tid, "badge": "1"},
        "android": {"priority": "high", "collapse_key": tid},
    }
    assert "notification" not in req["message"] and "notification" not in req["message"]["android"]
    raw = json.dumps(req["message"])
    for secret in (a_id, b_id, "Farid", "faridsender80", "Gita"):
        assert secret not in raw, secret  # no sender, no ids, no content
    # the app maps the thread back to the chat, exactly as on iOS
    assert client.get("/api/push/threads", headers=b).json()["threads"][tid] == {"chat": "direct", "with": a_id}


def test_an_android_push_goes_only_to_an_offline_device_and_counts_conversations(client, google):
    a = sign_in(client, "+918100000013", "Hari Sender", "harisender80")
    b = sign_in(client, "+918100000014", "Isha Android", "ishaandroid80")
    a_id, b_id = _me(client, a), _me(client, b)
    _connect(client, a, b)
    _register_android(client, b)
    g = client.post("/api/groups", json={"name": "Android crew", "members": [b_id]}, headers=a).json()
    assert _group_post(client, a, g["id"]).status_code == 201
    _drain(client)
    assert google.to(FCM_TOKEN)[-1]["message"]["android"]["collapse_key"] == thread_id(group_id=g["id"])
    send(client, a, b_id)
    _drain(client)
    assert google.to(FCM_TOKEN)[-1]["message"]["data"]["badge"] == "2"  # group + chat
    n = len(google.requests)
    with client.websocket_connect(f"/api/ws?token={token_of(b)}") as wb:
        send(client, a, b_id)
        _next(wb, "message")
        _drain(client)
        assert len(google.requests) == n  # connected by WebSocket: no push


def test_a_group_pushes_to_apple_and_google_at_once(client, google, apple):
    a = sign_in(client, "+918100000015", "Jivan Mixed", "jivanmixed80")
    b = sign_in(client, "+918100000016", "Kiran Phone", "kiranphone80")
    c = sign_in(client, "+918100000017", "Lata Droid", "latadroid80")
    b_id, c_id = _me(client, b), _me(client, c)
    _connect(client, a, b)
    _connect(client, a, c)
    _register(client, b)  # iOS
    _register_android(client, c)  # Android
    g = client.post("/api/groups", json={"name": "Both", "members": [b_id, c_id]}, headers=a).json()
    assert _group_post(client, a, g["id"]).status_code == 201
    _drain(client)
    assert len(apple.to(TOKEN_B)) == 1 and len(google.to(FCM_TOKEN)) == 1
    assert apple.to(TOKEN_B)[0]["payload"]["aps"]["thread-id"] == google.to(FCM_TOKEN)[0]["message"]["data"]["thread_id"]


# ---- calls ---------------------------------------------------------------------------------------------------

def test_a_call_wakes_an_android_phone_and_is_cancelled(client, google):
    a = sign_in(client, "+918100000021", "Mina Caller", "minacaller80")
    b = sign_in(client, "+918100000022", "Nabil Droid", "nabildroid80")
    a_id, b_id = _me(client, a), _me(client, b)
    _connect(client, a, b)
    _register_android(client, b)

    r = client.post("/api/calls", json={"to": b_id, "kind": "video"}, headers=a)
    assert r.status_code == 201 and r.json()["status"] == "ringing", r.text
    call_id = r.json()["id"]
    _drain(client)
    [req] = google.to(FCM_TOKEN)
    assert req["message"] == {
        "token": FCM_TOKEN,
        "data": {"type": "call", "call_id": call_id, "from": a_id, "name": "Mina Caller", "kind": "video"},
        "android": {"priority": "high", "ttl": "0s"},
    }
    # the caller hangs up before B answers
    assert client.post(f"/api/calls/{call_id}/end", headers=a).json()["status"] == "missed"
    _drain(client)
    assert google.to(FCM_TOKEN)[-1]["message"]["data"] == {"type": "call_end", "call_id": call_id}
    assert google.to(FCM_TOKEN)[-1]["message"]["android"] == {"priority": "high", "ttl": "0s"}


def test_an_offline_android_phone_can_be_rung_at_all(client, google):
    """Without this, POST /api/calls answers 409 "isn't online right now" for every Android user."""
    a = sign_in(client, "+918100000023", "Omar Caller", "omarcaller80")
    b = sign_in(client, "+918100000024", "Pranav Droid", "pranavdroid80")
    c = sign_in(client, "+918100000025", "Qadir Nothing", "qadirnothing80")
    b_id, c_id = _me(client, b), _me(client, c)
    _connect(client, a, b)
    _connect(client, a, c)
    _register_android(client, b)
    assert client.post("/api/calls", json={"to": b_id, "kind": "audio"}, headers=a).status_code == 201
    _drain(client)
    assert client.post("/api/calls", json={"to": c_id, "kind": "audio"}, headers=a).status_code == 409


def test_answering_elsewhere_tells_the_other_android_devices(client, google):
    a = sign_in(client, "+918100000026", "Rita Caller", "ritacaller80")
    b = sign_in(client, "+918100000027", "Sami Droid", "samidroid80")
    b_id = _me(client, b)
    _connect(client, a, b)
    _register_android(client, b)
    call = client.post("/api/calls", json={"to": b_id, "kind": "audio"}, headers=a).json()["id"]
    _drain(client)
    client.post(f"/api/calls/{call}/decline", headers=b)
    _drain(client)
    # declined on the device itself: that device is not told again
    assert [r["message"]["data"]["type"] for r in google.to(FCM_TOKEN)] == ["call"]


# ---- dead tokens, outages, caching -------------------------------------------------------------------------------

@pytest.mark.parametrize("status,body", [
    (404, {"error": {"code": 404, "status": "NOT_FOUND",
                     "details": [{"@type": "type.googleapis.com/google.firebase.fcm.v1.FcmError",
                                  "errorCode": "UNREGISTERED"}]}}),
    (400, {"error": {"code": 400, "status": "INVALID_ARGUMENT",
                     "details": [{"@type": "type.googleapis.com/google.firebase.fcm.v1.FcmError",
                                  "errorCode": "INVALID_ARGUMENT"}]}}),
])
def test_a_dead_fcm_token_is_cleared(client, google, status, body):
    a = sign_in(client, f"+91810000003{status % 10}", "Tara Dead", f"taradead{status}80")
    b = sign_in(client, f"+91810000004{status % 10}", "Uday Dead", f"udaydead{status}80")
    b_id = _me(client, b)
    _connect(client, a, b)
    _register_android(client, b)
    google.answers[FCM_TOKEN] = [(status, body)]
    send(client, a, b_id)
    _drain(client)
    assert _device_row(client, b_id).push_token is None
    assert _device_row(client, b_id).push_platform is None


def test_other_fcm_errors_keep_the_token(client, google):
    a = sign_in(client, "+918100000051", "Vinod Keep", "vinodkeep80")
    b = sign_in(client, "+918100000052", "Wasi Keep", "wasikeep80")
    b_id = _me(client, b)
    _connect(client, a, b)
    _register_android(client, b)
    google.answers[FCM_TOKEN] = [(503, {"error": {"code": 503, "status": "UNAVAILABLE"}})]
    send(client, a, b_id)
    _drain(client)
    assert _device_row(client, b_id).push_token == FCM_TOKEN


def test_an_fcm_outage_never_breaks_sending_a_message(client, google):
    """Push runs in the background: Google being down must not slow or fail the request that caused it."""
    a = sign_in(client, "+918100000053", "Xavi Live", "xavilive80")
    b = sign_in(client, "+918100000054", "Yusra Live", "yusralive80")
    b_id = _me(client, b)
    _connect(client, a, b)
    _register_android(client, b)

    def explode(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("fcm.googleapis.com is unreachable")

    fcm.transport = httpx.MockTransport(explode)
    try:
        assert send(client, a, b_id).status_code == 201
        _drain(client)
    finally:
        fcm.transport = httpx.MockTransport(google.handler)
    assert _device_row(client, b_id).push_token == FCM_TOKEN  # not treated as a dead token


def test_the_access_token_is_signed_by_the_service_account_and_cached(client, google):
    a = sign_in(client, "+918100000055", "Zed Token", "zedtoken80")
    b = sign_in(client, "+918100000056", "Amin Token", "amintoken80")
    b_id = _me(client, b)
    _connect(client, a, b)
    _register_android(client, b)
    send(client, a, b_id)
    _drain(client)
    send(client, a, b_id)
    _drain(client)
    assert len(google.token_grants) == 1, "the access token must be cached, not minted per push"
    grant = google.token_grants[0]
    assert grant["grant_type"] == "urn%3Aietf%3Aparams%3Aoauth%3Agrant-type%3Ajwt-bearer"
    claims = jwt.decode(grant["assertion"], google.public_key, algorithms=["RS256"],
                        audience="https://oauth2.googleapis.com/token")
    assert claims["iss"] == "hey-push@hey-test-project.iam.gserviceaccount.com"
    assert claims["scope"] == "https://www.googleapis.com/auth/firebase.messaging"
    assert jwt.get_unverified_header(grant["assertion"])["kid"] == "k1"
    assert len(google.to(FCM_TOKEN)) == 2
    # a fresh token is minted once the cached one is near its end
    fcm.reset()
    send(client, a, b_id)
    _drain(client)
    assert len(google.token_grants) == 2


def test_the_access_token_is_reused_until_it_is_nearly_expired(client, google):
    """A fresh OAuth token per notification would be slow and would eventually be rate-limited. It is cached and
    reused, and refreshed EARLY — a safety margin before Google's own expiry, so a few minutes of clock drift on
    the owner's laptop cannot make us send one Google has already retired."""
    t0 = 1_000_000.0
    assert client.portal.call(fcm.access_token, t0) == "ya29.fake-1"
    assert client.portal.call(fcm.access_token, t0 + 60) == "ya29.fake-1"
    assert client.portal.call(fcm.access_token, t0 + 3000) == "ya29.fake-1"
    assert len(google.token_grants) == 1
    # Google said expires_in 3599; with the safety margin the cached one is dropped before that
    assert client.portal.call(fcm.access_token, t0 + 3400) == "ya29.fake-2"
    assert len(google.token_grants) == 2


def test_a_short_lived_access_token_is_honoured(client, google):
    """The lifetime comes from Google's `expires_in`, not from an assumption that it is always an hour."""
    google.expires_in = 400
    t0 = 2_000_000.0
    assert client.portal.call(fcm.access_token, t0) == "ya29.fake-1"
    assert client.portal.call(fcm.access_token, t0 + 50) == "ya29.fake-1"  # inside 400 - margin
    assert client.portal.call(fcm.access_token, t0 + 150) == "ya29.fake-2"  # past it, refreshed
    assert len(google.token_grants) == 2


def test_a_token_google_rejects_is_refreshed_and_the_push_retried(client, google):
    """If the cached token is stale anyway — a skewed clock, a revoked key, Google retiring it early — FCM answers
    401. That must mint a new token and retry, not drop the notification and not clear the device's token."""
    a = sign_in(client, "+918100000071", "Gita Stale", "gitastale80")
    b = sign_in(client, "+918100000072", "Hari Stale", "haristale80")
    b_id = _me(client, b)
    _connect(client, a, b)
    _register_android(client, b)
    google.answers[FCM_TOKEN] = [(401, {"error": {"code": 401, "status": "UNAUTHENTICATED",
                                                  "message": "Request had invalid authentication credentials."}})]
    send(client, a, b_id)
    _drain(client)
    assert len(google.token_grants) == 2, "the rejected token must be replaced, not reused"
    sent = google.to(FCM_TOKEN)
    assert len(sent) == 2, "the push must be retried once with the new token"
    assert sent[0]["headers"]["authorization"] != sent[1]["headers"]["authorization"]
    assert _device_row(client, b_id).push_token == FCM_TOKEN, "a server-side auth problem is not a dead device token"


def test_the_signed_assertion_is_what_googles_token_endpoint_expects(client, google):
    """The exact claims of the JWT bearer grant for a service account: iss, scope, aud, iat/exp, RS256, and the
    grant_type. Hand-rolled instead of using google-auth, so it is pinned here."""
    t0 = 3_000_000.0
    client.portal.call(fcm.access_token, t0)
    grant = google.token_grants[0]
    assert grant["grant_type"] == "urn%3Aietf%3Aparams%3Aoauth%3Agrant-type%3Ajwt-bearer"
    header = jwt.get_unverified_header(grant["assertion"])
    assert header["alg"] == "RS256" and header["kid"] == "k1"
    # `t0` is a fixed instant, not now, so the signature is checked but not the clock
    claims = jwt.decode(grant["assertion"], google.public_key, algorithms=["RS256"],
                        audience="https://oauth2.googleapis.com/token", options={"verify_exp": False})
    assert claims["iss"] == "hey-push@hey-test-project.iam.gserviceaccount.com"
    assert claims["aud"] == "https://oauth2.googleapis.com/token"  # the token endpoint, not the FCM API
    assert claims["scope"] == "https://www.googleapis.com/auth/firebase.messaging"
    assert claims["iat"] == int(t0)
    assert claims["exp"] == int(t0) + 3600, "Google allows at most one hour"
    assert "sub" not in claims  # no domain-wide delegation


def test_android_push_is_a_noop_when_fcm_is_not_configured(client):
    a = sign_in(client, "+918100000057", "Pavan Noop", "pavannoop80")
    b = sign_in(client, "+918100000058", "Chand Noop", "chandnoop80")
    b_id = _me(client, b)
    _connect(client, a, b)
    _register_android(client, b)
    seen = []
    fcm.transport = httpx.MockTransport(lambda req: seen.append(req) or httpx.Response(200, json={}))
    try:
        assert send(client, a, b_id).status_code == 201
        assert client.post("/api/calls", json={"to": b_id, "kind": "audio"}, headers=a).status_code == 409
        _drain(client)
        assert seen == [] and not apns.tasks
    finally:
        fcm.transport = None


def test_register_and_health_report_push_per_platform(client, google):
    a = sign_in(client, "+918100000059", "Dilip Health", "diliphealth80")
    assert client.get("/api/health").json()["push"] is True  # FCM alone counts
    assert _register_android(client, a)["push"] is True
    assert _register(client, a)["push"] is False  # ...but APNs is not configured, so an iPhone gets nothing


def test_the_credentials_file_is_never_read_into_a_push_payload(client, google):
    """A service account's private key must never leave the server. Cheap belt-and-braces over the payload."""
    a = sign_in(client, "+918100000061", "Ela Secret", "elasecret80")
    b = sign_in(client, "+918100000062", "Faiz Secret", "faizsecret80")
    b_id = _me(client, b)
    _connect(client, a, b)
    _register_android(client, b)
    send(client, a, b_id)
    _drain(client)
    raw = json.dumps(google.requests)
    assert "PRIVATE KEY" not in raw and "private_key" not in raw
