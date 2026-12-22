"""v5.1 §9 — "Reveal real destination": the server follows a link's redirects for the user, with strict SSRF
protection. The device does every other link check itself; this only answers "where does this lead?".

Rules, at EVERY hop:
- http/https only, no user:password@ in the URL, ports 80/443/8080/8443 only;
- the host name is resolved here, and every address it resolves to must be public (no private, loopback,
  link-local, multicast, reserved, unspecified, shared/CGNAT, IPv4-mapped/6to4/NAT64-embedded private, Teredo …);
- the request goes to the vetted IP itself (Host header + TLS SNI/certificate check use the name), so a second DNS
  answer can't swap in an internal address (DNS rebinding); proxies from the environment are ignored;
- redirects are never followed by the HTTP library: we read `Location` and start the next hop over these rules;
- HEAD first, then GET if HEAD isn't answered; the body is never read (streamed and closed), no cookies are kept or
  sent, user-agent "HeyLinkCheck/1.0", 5 s per request, 10 s for the whole chain, at most 5 redirects.

`_resolve` and `_fetch` are the only functions that touch the network; tests replace them."""

import asyncio
import ipaddress
import logging
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

USER_AGENT = "HeyLinkCheck/1.0"
MAX_REDIRECTS = 5
REQUEST_TIMEOUT = 5.0
TOTAL_TIMEOUT = 10.0
ALLOWED_PORTS = {80, 443, 8080, 8443}
REDIRECTS = {301, 302, 303, 307, 308}
NAT64 = ipaddress.ip_network("64:ff9b::/96")

# httpx logs every request URL at INFO: the links people check are private, keep them out of the server log.
logging.getLogger("httpx").setLevel(logging.WARNING)


class Refused(Exception):
    """This hop must not be visited (the message is shown to the user)."""


class Unreachable(Exception):
    """DNS or network failure."""


@dataclass
class Target:
    url: str
    scheme: str
    host: str  # ASCII (punycode) host name or IP literal, no brackets
    port: int
    path: str  # path + query, never empty


def ip_allowed(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return ip_allowed(ip.ipv4_mapped)
        if ip.sixtofour is not None:
            return ip_allowed(ip.sixtofour)
        if ip.teredo is not None:
            return False
        if ip in NAT64:
            return ip_allowed(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
        if ip.is_site_local:
            return False
    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
        return False
    return ip.is_global


def parse_target(url: str) -> Target:
    url = (url or "").strip()
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise Refused("That doesn't look like a valid link.") from None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        raise Refused("Only http and https links can be checked.")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise Refused("The link hides a user name before the address (@), so Hey won't visit it.")
    host = (parts.hostname or "").rstrip(".")
    if not host:
        raise Refused("That doesn't look like a valid link.")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        try:
            host = host.encode("idna").decode("ascii").lower()
        except UnicodeError:
            raise Refused("The address has characters Hey can't check.") from None
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".home.arpa")) or "." not in host:
            raise Refused(f"{host} is a local network name, so Hey won't visit it.")
        last = host.rsplit(".", 1)[-1]
        if last.isdigit() or last.startswith("0x"):  # 2130706433, 0x7f.1, 0177.0.0.1 … (legacy numeric IPv4 forms)
            raise Refused("The address is written in an unusual numeric form, so Hey won't visit it.")
    port = port or (443 if scheme == "https" else 80)
    if port not in ALLOWED_PORTS:
        raise Refused(f"Hey only checks links on the usual web ports (not {port}).")
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    shown_host = f"[{host}]" if ":" in host else host
    default = (scheme == "https" and port == 443) or (scheme == "http" and port == 80)
    clean = f"{scheme}://{shown_host}{'' if default else f':{port}'}{path}"
    return Target(url=clean, scheme=scheme, host=host, port=port, path=path)


async def _resolve(host: str, port: int) -> list[str]:
    """Every address the name resolves to (an IP literal resolves to itself)."""
    try:
        ipaddress.ip_address(host)
        return [host]
    except ValueError:
        pass
    loop = asyncio.get_running_loop()
    try:
        infos = await asyncio.wait_for(loop.getaddrinfo(host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP), REQUEST_TIMEOUT)
    except (OSError, asyncio.TimeoutError) as exc:
        raise Unreachable(f"Couldn't find {host}.") from exc
    return list(dict.fromkeys(info[4][0] for info in infos))


async def _fetch(method: str, target: Target, ip: str) -> tuple[int, str | None]:
    """One request to the vetted IP. Returns (status, Location header). The body is never read."""
    import httpx  # noqa: PLC0415

    ip_host = f"[{ip}]" if ":" in ip else ip
    default = (target.scheme == "https" and target.port == 443) or (target.scheme == "http" and target.port == 80)
    host_header = target.host if default else f"{target.host}:{target.port}"
    extensions = {"sni_hostname": target.host} if target.scheme == "https" else {}
    try:
        async with httpx.AsyncClient(follow_redirects=False, trust_env=False, timeout=httpx.Timeout(REQUEST_TIMEOUT)) as client:
            request = client.build_request(
                method, f"{target.scheme}://{ip_host}:{target.port}{target.path}",
                headers={"Host": host_header, "User-Agent": USER_AGENT, "Accept": "*/*"}, extensions=extensions,
            )
            response = await client.send(request, stream=True)
            try:
                return response.status_code, response.headers.get("location")
            finally:
                await response.aclose()
    except httpx.HTTPError as exc:
        raise Unreachable(f"Couldn't reach {target.host}.") from exc


async def _vetted_ip(target: Target) -> str:
    ips = await _resolve(target.host, target.port)
    if not ips:
        raise Unreachable(f"Couldn't find {target.host}.")
    for raw in ips:
        try:
            ip = ipaddress.ip_address(raw.split("%", 1)[0])
        except ValueError:
            raise Refused(f"{target.host} has an address Hey can't check.") from None
        if not ip_allowed(ip):
            raise Refused(f"{target.host} points to a private or local network address, so Hey won't visit it.")
    return ips[0]


async def _visit(target: Target) -> tuple[int, str | None]:
    ip = await _vetted_ip(target)
    try:
        status, location = await _fetch("HEAD", target, ip)
        if status < 400:
            return status, location
    except Unreachable:
        pass
    return await _fetch("GET", target, ip)


async def _follow(url: str) -> dict:
    first = parse_target(url)  # Refused here → the caller answers 400
    await _vetted_ip(first)  # a private first hop is refused outright too
    hops: list[str] = []
    target = first
    for hop in range(MAX_REDIRECTS + 1):
        hops.append(target.url)
        try:
            status, location = await _visit(target)
        except Refused as exc:
            return {"final_url": target.url, "hops": hops, "status": None, "error": str(exc)}
        except Unreachable as exc:
            return {"final_url": target.url, "hops": hops, "status": None, "error": str(exc)}
        if status not in REDIRECTS or not location:
            return {"final_url": target.url, "hops": hops, "status": status, "error": None}
        nxt = urljoin(target.url, location.strip())
        try:
            target = parse_target(nxt)
        except Refused as exc:
            hops.append(nxt)
            return {"final_url": nxt, "hops": hops, "status": None, "error": str(exc)}
        if hop == MAX_REDIRECTS:
            hops.append(target.url)
            return {"final_url": target.url, "hops": hops, "status": None, "error": f"Too many redirects (more than {MAX_REDIRECTS})."}
    raise AssertionError("unreachable")


async def resolve_link(url: str) -> dict:
    """→ {"final_url", "hops": [url, …], "status", "error"}. Raises Refused for a link that can't be checked at all
    (bad scheme, credentials, odd port, private/local first hop)."""
    try:
        return await asyncio.wait_for(_follow(url), TOTAL_TIMEOUT)
    except asyncio.TimeoutError:
        return {"final_url": url, "hops": [url], "status": None, "error": "The link took too long to answer."}
    except Unreachable as exc:
        target = parse_target(url)
        return {"final_url": target.url, "hops": [target.url], "status": None, "error": str(exc)}
