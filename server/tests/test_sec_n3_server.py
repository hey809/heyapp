"""Security testing, night 3 (22 Dec 2026) — SEC1, docs/SECURITY-AUDIT.md "Night 3" (/home/claude/team/n3/SEC1-report.md).

Each test was written against the running server first (a live attack on 127.0.0.1:8201), failed for the reason in its
docstring, and passes since the fix next to it. Phone numbers +9190033xxxxx and the "Qn3 …" names are used only here,
so people search in other tests never finds them."""

import asyncio

import pytest

from e2ee_helpers import DeviceKeys, group_send, link_web, register_phone, token_of
from test_two_phones import sign_in

_n = iter(range(100, 1000))


def _phone() -> str:
    return f"+9190033{next(_n):05d}"


def _person(client, name: str) -> tuple[dict, str]:
    h = sign_in(client, _phone(), f"Qn3 {name}", f"qn3_{name.lower()}_{next(_n)}")
    return h, client.get("/api/me", headers=h).json()["id"]


def _connect(client, a, a_id, b, b_id):
    assert client.post("/api/requests", json={"to": b_id}, headers=a).status_code == 201
    rid = [r for r in client.get("/api/requests", headers=b).json()["incoming"] if r["person"]["id"] == a_id][0]["id"]
    assert client.post(f"/api/requests/{rid}/accept", headers=b).status_code == 200


# ---- N3-1: a linked browser can approve further links, and the child outlives the parent's revocation ---------------

def test_a_linked_device_cannot_approve_another_link(client):
    """Stolen browser session (XSS in the web app, a shared computer): from the web device's token the attacker links
    a second device of their own. Revoking the browser from the phone then leaves the second one signed in — it is
    listed only under Linked devices, keeps full API access (contacts, groups, profile, metadata), and comes back no
    matter how often the owner revokes the one they know about. Only the phone may approve a link (as on WhatsApp);
    no web app ever calls /link/approve."""
    phone = sign_in(client, _phone(), "Qn3 Linker", f"qn3_linker_{next(_n)}", register=False)
    phone_h, _, keys = register_phone(client, phone)
    web_h, web_id, _, _ = link_web(client, phone_h, keys)
    start = client.post("/api/devices/link/start", json={"name": "Second", "kind": "web", **DeviceKeys().public()}).json()
    r = client.post("/api/devices/link/approve", json={"code": start["qr_text"]}, headers=web_h)
    assert r.status_code == 403, f"a linked browser approved a new device link: {r.status_code} {r.text}"
    # The phone still can.
    assert client.post("/api/devices/link/approve", json={"code": start["qr_text"]}, headers=phone_h).status_code == 200


# ---- N3-2: deeply nested JSON → 500 and a traceback thousands of lines long, on an unauthenticated endpoint ---------

@pytest.mark.parametrize("path", ["/api/devices/link/status", "/api/auth/start"])
def test_deeply_nested_json_is_a_clean_422_not_a_500(client, path):
    """`[[[[…]]]]` 5000 deep parses as JSON, then the NUL check in schemas.Strict recursed once per level and hit
    RecursionError: a 500, plus a traceback of ~2,500 lines in the server log per request. /link/status has no rate
    limit, so anyone could fill the operator's disk and burn the CPU with a 10 KB request."""
    depth = 5000
    body = '{"link_id":' + "[" * depth + "]" * depth + "}"
    r = client.post(path, content=body, headers={"content-type": "application/json"})
    assert r.status_code == 422, (r.status_code, r.text[:200])
    assert "nested" in r.json()["detail"]


def test_ordinary_nesting_still_works(client):
    """Report bodies nest three levels (body → messages → item); nothing a real client sends comes near the cap."""
    h, _ = _person(client, "Nest")
    _, other = _person(client, "Nested")
    r = client.post("/api/reports", json={"user_id": other, "reason": "spam", "messages": [{"id": 1, "text": "x"}]}, headers=h)
    assert r.status_code == 201, r.text


# ---- N3-3 / N3-4: community moderation ------------------------------------------------------------------------------

def _community(client):
    adm, adm_id = _person(client, "Cadmin")
    troll, troll_id = _person(client, "Ctroll")
    mem, mem_id = _person(client, "Cmember")
    _connect(client, adm, adm_id, troll, troll_id)
    _connect(client, adm, adm_id, mem, mem_id)
    com = client.post("/api/groups", json={"name": "Qn3 Com", "kind": "community", "members": [troll_id, mem_id]}, headers=adm).json()
    sub = client.post("/api/groups", json={"name": "Qn3 Sub", "parent_id": com["id"], "members": [troll_id, mem_id]}, headers=adm).json()
    return adm, troll, troll_id, mem, com, sub


def test_someone_removed_from_a_community_group_cannot_join_it_again(client):
    """An admin removes a troll from a group of a community. One tap on "Join" (POST /join, open to every community
    member) and the troll is back, with the admin's removal undone. A removal must stick until an admin adds them."""
    adm, troll, troll_id, _, _, sub = _community(client)
    assert client.post(f"/api/groups/{sub['id']}/members/{troll_id}/remove", headers=adm).status_code == 200
    r = client.post(f"/api/groups/{sub['id']}/join", headers=troll)
    assert r.status_code == 403, f"a removed member re-joined: {r.status_code} {r.text}"
    # An admin adding them back is the way in again, and after that /join is no obstacle (they are a member).
    assert client.post(f"/api/groups/{sub['id']}/members", json={"members": [troll_id]}, headers=adm).status_code == 200
    assert client.get(f"/api/groups/{sub['id']}", headers=troll).json()["my_role"] == "member"


def test_leaving_a_community_group_yourself_does_not_lock_you_out(client):
    _, troll, _, _, _, sub = _community(client)
    assert client.post(f"/api/groups/{sub['id']}/leave", headers=troll).status_code == 200
    assert client.post(f"/api/groups/{sub['id']}/join", headers=troll).status_code == 200


def test_removal_from_a_community_removes_you_from_its_groups(client):
    """Removed from a community, the person stayed a member of every group in it: they read its messages and kept
    posting (201), invisible to the community admin, whose member list no longer showed them."""
    adm, troll, troll_id, _, com, sub = _community(client)
    assert client.post(f"/api/groups/{com['id']}/members/{troll_id}/remove", headers=adm).status_code == 200
    assert client.get(f"/api/groups/{sub['id']}/messages", headers=troll).status_code == 404
    assert group_send(client, troll, sub["id"]).status_code == 404
    names = [m["id"] for m in client.get(f"/api/groups/{sub['id']}/members", headers=adm).json()]
    assert troll_id not in names


# ---- N3-10: an admin removing the group's creator --------------------------------------------------------------------

def test_the_creator_cannot_be_removed_by_another_admin(client):
    """"The person who created the group stays an admin" (dismiss_admin) — but any admin could simply remove them, and
    in an ordinary group the creator has no way back. A promoted admin took the whole group over this way."""
    adm, adm_id = _person(client, "Creator")
    other, other_id = _person(client, "Promoted")
    _connect(client, adm, adm_id, other, other_id)
    g = client.post("/api/groups", json={"name": "Qn3 G", "members": [other_id]}, headers=adm).json()
    assert client.post(f"/api/groups/{g['id']}/members/{other_id}/admin", headers=adm).status_code == 200
    r = client.post(f"/api/groups/{g['id']}/members/{adm_id}/remove", headers=other)
    assert r.status_code == 400, (r.status_code, r.text)
    assert client.get(f"/api/groups/{g['id']}", headers=adm).json()["my_role"] == "admin"


# ---- N3-5: invisible and direction-changing characters in names ------------------------------------------------------

@pytest.mark.parametrize("raw,shown", [
    ("\u202eRekab Ylime", "Rekab Ylime"),            # RIGHT-TO-LEFT OVERRIDE: displays reversed text
    ("Emily\u200b Baker", "Emily Baker"),            # ZERO WIDTH SPACE: same look, a different string
    ("\u2066Emily Baker\u2069", "Emily Baker"),      # isolates
    ("Emily\u00adBaker", "EmilyBaker"),               # SOFT HYPHEN
    ("Emily\u200dBaker", "EmilyBaker"),               # ZWJ between Latin letters: invisible
])
def test_names_lose_invisible_and_bidi_control_characters(client, raw, shown):
    """A display name with U+202E or zero-width characters looks exactly like someone else's (or renders the text
    backwards), while being a different string — the classic impersonation and spoofing trick in chat apps."""
    h, _ = _person(client, "Bidi")
    r = client.patch("/api/me", json={"name": raw}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["name"] == shown


@pytest.mark.parametrize("name", ["अभिषेक", "क्\u200dष", "ശ്രീ\u200cരാഗ്", "👩\u200d👩\u200d👧", "José Núñez", "王小明", "محمد"])
def test_real_names_in_every_script_are_kept_as_typed(client, name):
    """ZWJ / ZWNJ are part of how Indic scripts and emoji sequences are written; they stay after a non-Latin letter."""
    h, _ = _person(client, "Script")
    r = client.patch("/api/me", json={"name": name}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["name"] == name


def test_a_name_that_is_only_invisible_characters_is_refused(client):
    h, _ = _person(client, "Blank")
    for raw in ("\u200b\u200b", "\u3164", "\u202e \u202c"):
        r = client.patch("/api/me", json={"name": raw}, headers=h)
        assert r.status_code == 422, (raw, r.status_code, r.text)


def test_group_and_device_names_are_cleaned_too(client):
    h, _ = _person(client, "Grouper")
    g = client.post("/api/groups", json={"name": "Fam\u202eily", "members": []}, headers=h)
    assert g.status_code == 201 and g.json()["name"] == "Family", g.text
    start = client.post("/api/devices/link/start", json={"name": "Chrome\u202e on Windows", "kind": "web"})
    assert start.status_code == 200
    phone_h = h
    appr = client.post("/api/devices/link/approve", json={"code": start.json()["qr_text"]}, headers=phone_h)
    assert appr.json()["name"] == "Chrome on Windows"


# ---- N3-6: a profile website that is not a web address ---------------------------------------------------------------

@pytest.mark.parametrize("site", ["javascript:alert(document.cookie)", "JaVaScRiPt:alert(1)", "data:text/html,<script>x</script>",
                                  "vbscript:x", "hey://link/abc", "file:///etc/passwd", "javascript:1,alert(1)", "javascript:1/alert(1)", "http s://x",
                                  "java\u200bscript:alert(1)", "java\tscript:alert(1)"])
def test_profile_website_must_be_a_web_address(client, site):
    """The website field took any text and every client shows it as a link. iOS prefixes "https://" when it doesn't
    start with "http", but Hey for web (unaudited, holds keys in IndexedDB) and any future client would get a
    `javascript:` link on a stranger's profile."""
    h, _ = _person(client, "Site")
    r = client.patch("/api/me", json={"website": site}, headers=h)
    assert r.status_code == 422, (site, r.status_code, r.text)


@pytest.mark.parametrize("site", ["", "example.com", "https://example.com/me?x=1#y", "HTTP://EXAMPLE.COM", "example.com:8080/x",
                                  "linkedin.com/in/someone", "münchen.de"])
def test_ordinary_websites_are_accepted(client, site):
    h, _ = _person(client, "Siteok")
    r = client.patch("/api/me", json={"website": site}, headers=h)
    assert r.status_code == 200, (site, r.text)


# ---- N3-7: sign-in codes compared in constant time (first audit L4, still open) ---------------------------------------

def test_sign_in_codes_are_compared_in_constant_time(client, monkeypatch):
    import app.routers.auth as auth_mod

    calls = []
    real = auth_mod.secrets.compare_digest

    def spy(a, b):
        calls.append((a, b))
        return real(a, b)

    monkeypatch.setattr(auth_mod.secrets, "compare_digest", spy)
    phone = _phone()
    code = client.post("/api/auth/start", json={"phone": phone}).json()["demo_code"]
    wrong = "000000" if code != "000000" else "111111"
    assert client.post("/api/auth/verify", json={"phone": phone, "code": wrong}).status_code == 400
    assert any(code.encode() in pair for pair in calls), "the demo / fallback code path compared the code with !="


# ---- N3-11: a non-ASCII code to a review number answered 500 — and so told which number is the review account -----

def test_a_non_ascii_code_is_just_a_wrong_code_on_every_number(client, monkeypatch):
    """`secrets.compare_digest` raises TypeError on a str with a non-ASCII character. On the App Store review number
    (the one account with a fixed, standing code) "١٢٣٤٥٦" answered 500, on every other number 400: a free way to
    find the review account among all numbers, and then the only account worth guessing a code for."""
    from app.config import settings

    review = _phone()
    monkeypatch.setattr(settings, "review_accounts", lambda: {review: "246810"})
    for phone in (review, _phone()):
        client.post("/api/auth/start", json={"phone": phone})
        r = client.post("/api/auth/verify", json={"phone": phone, "code": "١٢٣٤٥٦"})
        assert r.status_code == 400, (phone == review, r.status_code, r.text)
    assert client.post("/api/auth/verify", json={"phone": review, "code": "246810"}).status_code == 200


# ---- N3-8: rate limits per IPv6 address are no limit at all -----------------------------------------------------------

class _Req:
    def __init__(self, host, path="/api/auth/start"):
        self.client = type("C", (), {"host": host})()
        self.url = type("U", (), {"path": path})()


def test_rate_limit_counts_an_ipv6_slash64_as_one_address():
    """Every home and mobile IPv6 connection gets a /64 — 18 quintillion addresses. Keyed on the full address, the
    per-address limits (sign-in, the login/signup oracle, device links, /admin login) were bypassed by changing the
    last bits for each request."""
    from fastapi import HTTPException

    from app.security import RateLimiter

    lim = RateLimiter(limit=3, window_seconds=60)
    hit = lambda host: asyncio.run(lim(_Req(host)))  # noqa: E731
    for i in range(3):
        hit(f"2001:db8:1:2::{i + 1:x}")
    with pytest.raises(HTTPException):
        hit("2001:db8:1:2:ffff:ffff:ffff:fff0")
    hit("2001:db8:1:3::1")  # another /64 is another address
    for i in range(3):  # IPv4 unchanged: per address
        hit(f"203.0.113.{i}")
    hit("::ffff:203.0.113.200")  # IPv4-mapped counts as that IPv4 address


# ---- N3-9: the /admin password hash runs on the event loop ----------------------------------------------------------

def test_admin_password_hash_does_not_block_the_event_loop(client, monkeypatch):
    """PBKDF2 with 120,000 rounds is ~0.1 s of pure CPU. Run inline in the async handler, every sign-in attempt (any
    address, before a password is known) froze every chat socket and request of the server for that long."""
    import app.routers.admin as admin_mod
    from app.config import settings

    monkeypatch.setattr(settings, "admin_password_hash", admin_mod.hash_admin_password("qn3-admin-password-long-enough"))
    threads = []
    real = admin_mod.hash_admin_password

    def spy(pw, salt=""):
        threads.append(_in_loop())
        return real(pw, salt)

    monkeypatch.setattr(admin_mod, "hash_admin_password", spy)
    admin_mod.login_limit.hits.clear()
    page = client.get("/admin/login")
    csrf = page.text.split('name="csrf" value="')[1].split('"')[0]
    client.post("/admin/login", data={"csrf": csrf, "password": "wrong"})
    assert threads and not any(threads), "hash_admin_password ran on the event loop thread"


def _in_loop() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


# ---- N3-12: a device-less sign-in token lived 30 days ------------------------------------------------------------------

def test_a_sign_in_token_without_a_device_expires_within_a_day(client):
    """What /auth/verify returns is only the bridge to POST /api/keys/device. Taken by someone who read the code off a
    lock screen, it opened the account (contacts, groups, profile, link approval, identity re-registration) for 30
    days, as long as the owner's phone never re-registered (N2-V2 recommended minutes)."""
    import jwt

    from app.config import settings

    phone = _phone()
    code = client.post("/api/auth/start", json={"phone": phone}).json()["demo_code"]
    tok = client.post("/api/auth/verify", json={"phone": phone, "code": code}).json()["token"]
    p = jwt.decode(tok, settings.secret_key, algorithms=["HS256"])
    assert "dev" not in p
    import time

    assert p["exp"] - time.time() <= 24 * 3600 + 60, f"device-less token lives {(p['exp'] - time.time()) / 86400:.1f} days"
    # A device token still lasts TOKEN_DAYS.
    h, _, _ = register_phone(client, {"Authorization": f"Bearer {tok}"})
    q = jwt.decode(token_of(h), settings.secret_key, algorithms=["HS256"])
    assert q["exp"] - time.time() > 7 * 86400


# ---- N3-13: a file name with RIGHT-TO-LEFT OVERRIDE ------------------------------------------------------------------

def test_an_attachment_file_name_cannot_disguise_its_extension(client):
    """"invoice\\u202efdp.exe" is shown as "invoiceexe.pdf" by every bidi-aware renderer: the oldest trick for making a
    program look like a document. The name is stored in the clear next to the encrypted blob and shown by the apps."""
    a, a_id = _person(client, "Filer")
    b, b_id = _person(client, "Filee")
    _connect(client, a, a_id, b, b_id)
    up = client.post("/api/attachments", files={"file": ("invoice\u202efdp.exe", b"cipher")}, data={"to": b_id, "kind": "file"}, headers=a)
    assert up.status_code == 201, up.text
    from app.db import SessionLocal
    from app.models import Attachment

    async def name():
        async with SessionLocal() as s:
            return (await s.get(Attachment, up.json()["id"])).filename

    assert client.portal.call(name) == "invoicefdp.exe"


# ---- N3-14: usernames that pass for Hey's own staff --------------------------------------------------------------------

@pytest.mark.parametrize("u", ["hey.support", "hey_admin", "heyofficial", "a.d.m.i.n", "support_", "hey.safety.team", "s.u.p.p.o.r.t"])
def test_staff_looking_usernames_are_reserved(client, u):
    """Only the exact words were reserved, so "hey.support" or "a.d.m.i.n" were free — the first thing a scammer takes,
    then sends connection requests as "Hey Support" asking for the code just texted to you."""
    h, _ = _person(client, "Staffy")
    r = client.patch("/api/me", json={"username": u}, headers=h)
    assert r.status_code == 400 and "reserved" in r.text, (u, r.status_code, r.text)


@pytest.mark.parametrize("u", ["heather", "hey_priya", "teamwork_raj", "helpful.sam"])
def test_ordinary_usernames_near_those_words_are_fine(client, u):
    h, _ = _person(client, "Normal")
    r = client.patch("/api/me", json={"username": u + str(next(_n))}, headers=h)
    assert r.status_code == 200, (u, r.text)


# ---- N3-15: one SIM, several accounts, by writing the trunk 0 -------------------------------------------------------

def test_a_trunk_zero_does_not_make_a_second_account_for_the_same_number(client):
    """"+91 09876543210" and "+91 9876543210" are the same Indian mobile (the 0 is dialled only inside India), but
    the server made two accounts of them. A suspended number signed up again with one extra 0; a blocked person came
    back as a "new" account; the per-number code and guess limits counted the two spellings apart."""
    national = f"9003{next(_n):06d}"
    first = client.post("/api/auth/start", json={"phone": "+91" + national}).json()
    again = client.post("/api/auth/start", json={"phone": "+91 0" + national}).json()
    assert again["phone"] == first["phone"] == "+91" + national
    assert client.post("/api/auth/start", json={"phone": "+91 00" + national}).json()["phone"] == "+91" + national


def test_a_zero_that_belongs_to_the_number_is_kept():
    """Italian landlines keep their 0 internationally (+39 06 … is Rome)."""
    from app.security import normalise_phone

    assert normalise_phone("+39 06 1234 5678") == "+390612345678"
    assert normalise_phone("+1 (415) 555-0100") == "+14155550100"


def test_link_start_keeps_the_kind_the_device_sent(client):
    """Regression (SEC2 review of N3-5): an edit put `kind=` inside a comment, so every link became "web"."""
    h, _ = _person(client, "Kinder")
    start = client.post("/api/devices/link/start", json={"name": "Desk", "kind": "desktop"}).json()
    appr = client.post("/api/devices/link/approve", json={"code": start["qr_text"]}, headers=h)
    assert appr.status_code == 200 and appr.json()["kind"] == "desktop", appr.text



# ---- DO2 request 1: with several workers, one shared count -------------------------------------------------------------

def _two_workers():
    """Two in-memory "workers" on one broker: what app/scale gives every process when REDIS_URL is set."""
    from app.scale.bus import MemoryBroker, MemoryBus

    broker = MemoryBroker()
    return MemoryBus(broker, "w1"), MemoryBus(broker, "w2")


def test_a_limit_is_shared_by_every_worker():
    """Per-process windows meant N workers = N times the SMS codes, code guesses and sign-ins per number/address."""
    from fastapi import HTTPException

    from app import scale
    from app.security import RateLimiter, UserRateLimiter

    w1, w2 = _two_workers()
    per_user = UserRateLimiter(limit=4, window_seconds=60, name="qn3-shared-user")
    per_addr = RateLimiter(limit=2, window_seconds=60, name="qn3-shared-addr")
    try:
        for bus in (w1, w2, w1, w2):  # alternate workers, as a load balancer would
            scale.activate(bus)
            asyncio.run(per_user.acheck("+919003300000"))
        scale.activate(w1)
        with pytest.raises(HTTPException) as e:
            asyncio.run(per_user.acheck("+919003300000"))
        assert e.value.status_code == 429
        assert per_user.hits == {}, "with a shared store nothing is counted in the process"
        scale.activate(w1)
        asyncio.run(per_addr(_Req("198.51.100.7")))
        scale.activate(w2)
        asyncio.run(per_addr(_Req("198.51.100.7")))
        with pytest.raises(HTTPException):
            asyncio.run(per_addr(_Req("198.51.100.7")))
    finally:
        scale.activate(None)


def test_one_process_counts_exactly_as_before():
    from fastapi import HTTPException

    from app import scale
    from app.security import UserRateLimiter

    assert scale.active() is None
    lim = UserRateLimiter(limit=2, window_seconds=60, name="qn3-local")
    asyncio.run(lim.acheck("k"))
    lim.check("k")  # the sync form counts in the same window
    with pytest.raises(HTTPException):
        asyncio.run(lim.acheck("k"))
    assert len(lim.hits["k"]) == 2


def test_an_unreachable_shared_store_falls_back_to_counting_here():
    from fastapi import HTTPException

    from app import scale
    from app.security import UserRateLimiter

    class Down:
        async def window_hit(self, *a):
            raise ConnectionError("redis gone")

    lim = UserRateLimiter(limit=1, window_seconds=60, name="qn3-down")
    scale.activate(Down())
    try:
        asyncio.run(lim.acheck("k"))
        with pytest.raises(HTTPException):
            asyncio.run(lim.acheck("k"))
    finally:
        scale.activate(None)


def test_every_limiter_has_its_own_shared_name():
    from app import security
    from app.routers import admin, attachments, links

    lims = [security.auth_limit, security.report_limit, security.phone_code_limit, security.phone_verify_limit,
            security.recover_limit, attachments.upload_limit, links.link_limit, admin.login_limit]
    names = [x.name for x in lims]
    assert len(set(names)) == len(names), names
