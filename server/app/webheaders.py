"""Night 5 (N5-B8-1): browser security headers from the server itself, not only from the proxy in front of it.

Night 3 (N3-I5) put the Content-Security-Policy, X-Frame-Options and Permissions-Policy in deploy/Caddyfile. Served
any other way (a developer's machine, a tunnel, another proxy) `GET /` answered with none of them: the page that
keeps the sign-in token and the device keys in the browser had no policy against injected script and could be put in
a frame, and no /api answer said "do not store" (the device-link poll hands out a session token without needing an
Authorization header).

This pure-ASGI middleware fills in what an answer did not set itself. It never replaces a header: /admin's stricter
policy, an attachment's Cache-Control and the legal pages' own headers stay exactly as the route wrote them.

  what is answered                              gets, where missing
  /api, /admin, /openapi.json                   no-store, nosniff, `default-src 'none'`, no framing
  /docs, /redoc (development only)              nosniff, no framing (their pages load from a CDN: no policy)
  everything else: the web client and /legal    the web client's policy (the one deploy/Caddyfile names), nosniff,
                                                no framing, no referrer, same-origin opener, Permissions-Policy
  any of them over https                        Strict-Transport-Security

Static caching (Cache-Control on /assets, fonts) is not decided here.

Wired in app/main.py after everything else, so it is the outermost layer and also covers the answers the other
middleware give (401 and 413 from BodyGuard, a CORS preflight).
"""

from __future__ import annotations

import re

# One host, optionally with a port: letters, digits, dots and hyphens, or an IPv6 address in brackets. Anything
# else (a space, a quote, a semicolon, a path, a wildcard) would be text an attacker chose inside the policy.
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9.\-]*[a-z0-9])?|\[[0-9a-f:.]+\])(?::(\d{1,5}))?")
_MAX_HOST = 255

_WEB_CSP = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self'; connect-src 'self'{sockets}; "
            "worker-src 'self' blob:; manifest-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
            "frame-ancestors 'none'")
_INERT_CSP = b"default-src 'none'; frame-ancestors 'none'"
_PERMISSIONS = b"camera=(self), microphone=(self), geolocation=(self), payment=(), usb=(), interest-cohort=()"
_HSTS = (b"strict-transport-security", b"max-age=31536000")

_NOSNIFF = (b"x-content-type-options", b"nosniff")
_NO_FRAME = (b"x-frame-options", b"DENY")
_INERT = ((b"cache-control", b"no-store"), _NOSNIFF, (b"content-security-policy", _INERT_CSP), _NO_FRAME)
_TOOLS = (_NOSNIFF, _NO_FRAME)
_WEB = (_NOSNIFF, _NO_FRAME, (b"referrer-policy", b"no-referrer"), (b"cross-origin-opener-policy", b"same-origin"),
        (b"permissions-policy", _PERMISSIONS))


def _plain_host(host: str | None) -> str | None:
    """The Host header in lower case if it is a plain host[:port], else None."""
    if not host or len(host) > _MAX_HOST or not host.isascii():
        return None
    host = host.lower()
    m = _HOST.fullmatch(host)
    if not m or (m.group(1) and int(m.group(1)) > 65535):
        return None
    return host


def web_csp(host: str | None) -> str:
    """The web client's policy. `'self'` does not cover the WebSocket scheme in every browser, so the socket is
    named by host, and only when the request's Host header is a plain host[:port]."""
    host = _plain_host(host)
    return _WEB_CSP.format(sockets=f" wss://{host} ws://{host}" if host else "")


def _kind(path: str) -> str:
    if path.startswith(("/api/", "/admin")) or path in ("/api", "/openapi.json"):
        return "inert"
    if path in ("/docs", "/redoc") or path.startswith(("/docs/", "/redoc/")):
        return "tools"
    return "web"


class WebHeaders:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        kind = _kind(scope.get("path") or "")
        secure = scope.get("scheme") == "https"

        async def send_with_headers(message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or ())
                have = {name.lower() for name, _ in headers}
                wanted = _INERT if kind == "inert" else _TOOLS if kind == "tools" else _WEB
                headers.extend(pair for pair in wanted if pair[0] not in have)
                if kind == "web" and b"content-security-policy" not in have:
                    host = next((v for k, v in scope.get("headers") or () if k == b"host"), b"")
                    headers.append((b"content-security-policy", web_csp(host.decode("latin-1")).encode("ascii")))
                if secure and _HSTS[0] not in have:
                    headers.append(_HSTS)
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)
