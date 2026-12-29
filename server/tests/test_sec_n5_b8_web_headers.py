"""Night 5 (B8, web client security): the page that holds a browser's end-to-end keys gets its browser security
headers from the SERVER ITSELF, not only from the Caddy proxy in front of it.

Finding N5-B8-1. Night 3 (N3-I5) put the Content-Security-Policy, X-Frame-Options and Permissions-Policy in
deploy/Caddyfile. Served any other way (a developer's machine, the cloudflared tunnel docs/WEB-API.md describes,
another proxy), `GET /` answered with Cache-Control, Content-Type, ETag and Vary and nothing else: the page that keeps
`hey.web.token` in localStorage and the device keys in IndexedDB had no policy against injected script, could be put
in a frame, and no /api answer said "do not store" (the device-link poll returns a session token without needing an
Authorization header). app/webheaders.py now fills these in for every HTTP answer that did not set them itself.

Rules pinned here:
  * the web client (shell, /assets, service worker, fonts, legal pages) carries the same policy as deploy/Caddyfile;
  * a header a route set itself is never replaced (/admin's `default-src 'none'`, attachments' Cache-Control);
  * /api answers are `nosniff`, inert if a browser is ever pointed at one, and `no-store` unless the route said otherwise;
  * the request's Host goes into the policy only when it is a plain host[:port];
  * the built files in server/web need nothing the policy forbids (no inline script, no other origin).
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest

from app import webheaders

SERVER = Path(__file__).resolve().parents[1]
WEB = SERVER / "web"
CADDYFILE = SERVER.parent / "deploy" / "Caddyfile"


def _directives(policy: str) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for part in policy.split(";"):
        words = part.split()
        if words:
            assert words[0] not in out, f"directive {words[0]} is there twice (a browser uses only the first)"
            out[words[0]] = set(words[1:])
    return out


def _bundle_path() -> str:
    if not (WEB / "index.html").is_file():
        pytest.skip("the built web client is not in this checkout")
    m = re.search(r'<script[^>]+src="(/assets/[^"]+\.js)"', (WEB / "index.html").read_text())
    assert m, "index.html no longer loads its bundle from /assets"
    return m.group(1)


def _web_paths() -> list[str]:
    return ["/", "/index.html", "/chats/anything", _bundle_path(), "/sw.js", "/manifest.webmanifest",
            "/fonts/figtree_regular.ttf", "/ort/ort-wasm-simd-threaded.mjs", "/PROTOCOL.md", "/legal/privacy"]


# ---- the web client, served straight from the app ------------------------------------------------------------

def test_every_web_client_answer_carries_the_browser_headers(client):
    for path in _web_paths():
        r = client.get(path)
        assert r.status_code == 200, path
        h = r.headers
        assert "content-security-policy" in h, f"{path}: no Content-Security-Policy"
        assert h["x-content-type-options"] == "nosniff", path
        assert h["x-frame-options"] == "DENY", path
        assert h["referrer-policy"] == "no-referrer", path
        assert h["cross-origin-opener-policy"] == "same-origin", path
        assert "camera=(self)" in h["permissions-policy"] and "microphone=(self)" in h["permissions-policy"], path


def test_policy_allows_script_from_this_origin_only(client):
    d = _directives(client.get("/").headers["content-security-policy"])
    assert d["default-src"] == {"'self'"}
    # 'wasm-unsafe-eval' is libsodium and the camera-check model (compiled WebAssembly); it does not allow eval().
    assert d["script-src"] == {"'self'", "'wasm-unsafe-eval'"}
    assert d["object-src"] == {"'none'"} and d["base-uri"] == {"'none'"} and d["frame-ancestors"] == {"'none'"}
    assert d["form-action"] == {"'self'"}
    for name, sources in d.items():
        assert "*" not in sources and "https:" not in sources and "http:" not in sources, f"{name} is open to any site"
        if name != "style-src":
            assert "'unsafe-inline'" not in sources, name
        assert "'unsafe-eval'" not in sources, name
    assert "blob:" not in d["script-src"] and "data:" not in d["script-src"]


def test_policy_is_the_one_the_proxy_sends(client):
    """deploy/Caddyfile only fills in the policy when the server sent none (`?Content-Security-Policy`), so from now
    on the app's policy is the one browsers get. The two must not drift apart."""
    if not CADDYFILE.is_file():
        pytest.skip("deploy/ is not in this checkout")
    caddy = re.search(r'\?Content-Security-Policy\s+"([^"]+)"', CADDYFILE.read_text())
    assert caddy, "deploy/Caddyfile no longer sets a default Content-Security-Policy"
    theirs = _directives(caddy.group(1).replace("{$HEY_DOMAIN}", "hey.example.org"))
    ours = _directives(client.get("/", headers={"host": "hey.example.org"}).headers["content-security-policy"])
    assert theirs.pop("connect-src") <= ours.pop("connect-src")  # the app also names ws:// for a plain-http dev page
    assert ours == theirs


def test_the_socket_host_comes_from_a_checked_host_header(client):
    d = _directives(client.get("/", headers={"host": "hey.example.org"}).headers["content-security-policy"])
    assert d["connect-src"] == {"'self'", "wss://hey.example.org", "ws://hey.example.org"}
    d = _directives(client.get("/", headers={"host": "127.0.0.1:8000"}).headers["content-security-policy"])
    assert d["connect-src"] == {"'self'", "wss://127.0.0.1:8000", "ws://127.0.0.1:8000"}


@pytest.mark.parametrize("host", [
    "evil.example; script-src *", "evil.example 'unsafe-inline'", "a,b", "x\"y", "evil.example/path", "user@evil.example",
    "evil.example:99999999", "*.example.org", "'self'", "", "a" * 300, "exa mple.org", "[::1]:8000;x", "évil.example",
])
def test_a_hostile_host_header_never_reaches_the_policy(host):
    policy = webheaders.web_csp(host)
    assert _directives(policy)["connect-src"] == {"'self'"}, host
    assert policy == webheaders.web_csp(None)


def test_plain_hosts_are_accepted():
    for host in ("hey.example.org", "HEY.Example.ORG:8443", "127.0.0.1:8208", "[::1]:8000", "localhost"):
        assert f"wss://{host.lower()}" in webheaders.web_csp(host), host


# ---- answers of the API --------------------------------------------------------------------------------------

def test_api_answers_are_not_stored_not_sniffed_and_inert(client):
    for path, code in (("/api/health", 200), ("/api/me", 401), ("/api/does-not-exist", 404), ("/api/legal/version", 200)):
        r = client.get(path)
        assert r.status_code == code, path
        assert r.headers["cache-control"] == "no-store", path
        assert r.headers["x-content-type-options"] == "nosniff", path
        assert _directives(r.headers["content-security-policy"]) == {"default-src": {"'none'"}, "frame-ancestors": {"'none'"}}, path
        assert r.headers["x-frame-options"] == "DENY", path


def test_the_link_poll_that_hands_out_a_session_token_is_never_stored(client):
    """GET /api/devices/link/<id> needs no Authorization header and, once the phone approved, answers with the new
    device's session token. With no Cache-Control a shared cache in front of the server was free to keep it."""
    start = client.post("/api/devices/link/start", json={"name": "Chrome", "kind": "web"})
    assert start.status_code == 200, start.text
    poll = client.get(f"/api/devices/link/{start.json()['link_id']}")
    assert poll.status_code == 200 and poll.json()["status"] == "pending"
    assert poll.headers["cache-control"] == "no-store"
    assert start.headers["cache-control"] == "no-store"


# ---- what a route sets itself always wins (unit tests of the middleware with a stand-in app) ------------------

def _run(inner_headers: list[tuple[bytes, bytes]], path: str, scheme: str = "http", host: bytes | None = b"hey.example.org",
         scope_type: str = "http") -> tuple[dict[str, str], list[str]]:
    seen: list[str] = []

    async def inner(scope, receive, send):
        seen.append(scope["type"])
        if scope["type"] != "http":
            return
        await send({"type": "http.response.start", "status": 200, "headers": list(inner_headers)})
        await send({"type": "http.response.body", "body": b"ok"})

    sent: list[dict] = []

    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    scope = {"type": scope_type, "path": path, "scheme": scheme, "method": "GET",
             "headers": [(b"host", host)] if host is not None else []}
    asyncio.run(webheaders.WebHeaders(inner)(scope, receive, send))
    start = next((m for m in sent if m["type"] == "http.response.start"), {"headers": []})
    names = [k.decode().lower() for k, _ in start["headers"]]
    assert len(names) == len(set(names)), f"a header was sent twice: {names}"
    return {k.decode().lower(): v.decode() for k, v in start["headers"]}, seen


def test_a_stricter_policy_set_by_the_route_is_kept():
    admin = [(b"content-type", b"text/html; charset=utf-8"), (b"Content-Security-Policy", b"default-src 'none'; style-src 'self'"),
             (b"Cache-Control", b"no-store"), (b"X-Frame-Options", b"DENY"), (b"Referrer-Policy", b"no-referrer")]
    h, _ = _run(admin, "/admin/reviews")
    assert h["content-security-policy"] == "default-src 'none'; style-src 'self'"
    assert h["cache-control"] == "no-store"
    assert h["x-content-type-options"] == "nosniff"  # only what was missing is added


def test_a_cache_rule_set_by_the_route_is_kept():
    blob = [(b"content-type", b"application/octet-stream"), (b"cache-control", b"private, max-age=31536000, immutable")]
    h, _ = _run(blob, "/api/attachments/7")
    assert h["cache-control"] == "private, max-age=31536000, immutable"
    photo = [(b"content-type", b"image/jpeg"), (b"Cache-Control", b"private, no-cache")]
    assert _run(photo, "/api/users/abc/avatar")[0]["cache-control"] == "private, no-cache"
    shell = [(b"content-type", b"text/html; charset=utf-8"), (b"cache-control", b"no-cache")]
    assert _run(shell, "/")[0]["cache-control"] == "no-cache"
    assert "cache-control" not in _run([(b"content-type", b"font/ttf")], "/fonts/x.ttf")[0]  # static caching: E9's


def test_sockets_and_other_scopes_are_not_touched():
    assert _run([], "/api/ws", scope_type="websocket") == ({}, ["websocket"])
    assert _run([], "", scope_type="lifespan") == ({}, ["lifespan"])


def test_hsts_only_when_the_request_came_over_https():
    assert "strict-transport-security" not in _run([], "/", scheme="http")[0]
    assert _run([], "/", scheme="https")[0]["strict-transport-security"] == "max-age=31536000"
    assert _run([], "/api/me", scheme="https")[0]["strict-transport-security"] == "max-age=31536000"


def test_the_api_docs_keep_working_for_developers(client):
    """/docs and /redoc load Swagger UI and ReDoc from a CDN with an inline script (N3-I6: not for the internet, the
    proxy answers 404 and the app turns them off outside development). Where they exist, the web client's policy would
    only break them, so they get every header except that one."""
    h, _ = _run([(b"content-type", b"text/html; charset=utf-8")], "/docs")
    assert "content-security-policy" not in h and h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
    assert "content-security-policy" not in _run([(b"content-type", b"text/html")], "/docs/oauth2-redirect")[0]
    assert "content-security-policy" not in _run([(b"content-type", b"text/html")], "/redoc")[0]
    assert "content-security-policy" in _run([(b"content-type", b"text/html")], "/docsify")[0]  # only the two tools
    r = client.get("/openapi.json")
    if r.status_code == 200:
        assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"


# ---- the built files must fit the policy -----------------------------------------------------------------------

def test_index_html_needs_nothing_the_policy_forbids():
    if not (WEB / "index.html").is_file():
        pytest.skip("the built web client is not in this checkout")
    html = (WEB / "index.html").read_text()
    for tag in re.findall(r"<script\b[^>]*>", html, re.I):
        assert re.search(r'\bsrc="/[^/"][^"]*"', tag), f"inline or off-site script in index.html: {tag}"
    assert not re.search(r"<script\b[^>]*>\s*[^<\s]", html, re.I), "index.html has an inline script: the policy blocks it"
    assert not re.search(r"\son[a-z]+\s*=", html, re.I), "index.html has an inline event handler: the policy blocks it"
    for url in re.findall(r'\b(?:src|href)="([^"]+)"', html):
        assert url.startswith("/") and not url.startswith("//"), f"index.html loads {url} from another origin"
    assert "<base" not in html.lower() and "<iframe" not in html.lower()


# Every absolute URL in the served code, with why it is there. None of them is fetched by the page on its own.
KNOWN_URLS = {
    "http://www.w3.org/": "XML namespaces (SVG, MathML, XLink): names, never fetched",
    "https://reactjs.org/docs/error-decoder.html": "text of React's production error message",
    "https://web.dev/cross-origin-isolation-guide/": "text of an onnxruntime-web warning",
    "https://www.google.com": "default decoy site of the panic key: a navigation the person asks for, never a fetch",
    "https://$": "template text (`https://${...}`) that puts https:// in front of a typed address",
}
KNOWN_ICE = {"stun:stun.l.google.com:19302", "stun:stun1.l.google.com:19302"}  # N5-B8-11: fallback when /api/calls/ice is empty


def test_served_code_names_no_other_origin():
    """Third-party requests: the web client must not load or call anything outside its own server. A new build that
    adds an analytics script, a font CDN or an API host fails here until someone has looked at it."""
    if not (WEB / "assets").is_dir():
        pytest.skip("the built web client is not in this checkout")
    files = [p for p in WEB.rglob("*") if p.suffix in {".js", ".mjs", ".css", ".html", ".webmanifest", ".svg"}]
    assert files
    unknown, ice = set(), set()
    for f in files:
        text = f.read_text(encoding="utf-8", errors="replace")
        for url in re.findall(r"""(?:https?:)?//[A-Za-z0-9$][A-Za-z0-9.\-]*\.[A-Za-z]{2,}[^\s"'`<>)\\]*|https?://\$""", text):
            if url.startswith("//"):
                # `//x.yz` inside minified code is nearly always a comment or a regular expression, not a URL
                continue
            if not any(url.startswith(k) for k in KNOWN_URLS):
                unknown.add(f"{f.relative_to(WEB)}: {url[:80]}")
        ice.update(re.findall(r"""(?:stun|turns?):[A-Za-z0-9.\-]+(?::\d+)?""", text))
    assert not unknown, "served web code names another origin:\n" + "\n".join(sorted(unknown))
    assert ice <= KNOWN_ICE, f"a new STUN/TURN host is built into the web client: {sorted(ice - KNOWN_ICE)}"
