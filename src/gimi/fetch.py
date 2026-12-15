"""Fetch a page for the caller. This is the slow path, and the dangerous one.

Danger: a service that fetches any URL it is given can be pointed at its own
network ("http://169.254.169.254/" is where cloud machines keep credentials).
This is called SSRF. The defence here:

1. only http and https, only ports 80 and 443;
2. resolve the host name ourselves and refuse any private or local address;
3. connect to the exact address we checked, so the name cannot be re-pointed
   between the check and the connection (DNS rebinding);
4. follow redirects by hand, checking every hop the same way;
5. cap time and size.

Fetching is off by default (GIMI_ALLOW_FETCH). The normal way to use gimi is
to send the HTML you already scraped. Step 3 over HTTPS relies on httpx's
`sni_hostname` extension and could not be exercised against real hosts in the
build environment; test it against your own targets before turning it on.
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from time import perf_counter
from urllib.parse import urljoin, urlsplit

import httpx

from .config import get_settings

MAX_REDIRECTS = 3
ALLOWED_TYPES = ("text/html", "application/xhtml+xml", "text/plain")
USER_AGENT = "gimi-fetch/0.1 (+pre-trade content screening)"


class FetchError(Exception):
    """The page could not be fetched safely. The message is safe to show the caller."""


Resolver = Callable[[str, int], list[str]]


def _resolve(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise FetchError(f"could not resolve {host}") from exc
    return [info[4][0] for info in infos]


def check_url(
    url: str, resolver: Resolver = _resolve, allow_private: bool = False
) -> tuple[str, str, int]:
    """Validate one URL. Returns (host, checked ip address, port)."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise FetchError("only http and https URLs can be fetched")
    host = parts.hostname
    if not host or parts.username or parts.password:
        raise FetchError("the URL has no host, or carries credentials")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as exc:
        raise FetchError("the URL has an invalid port") from exc
    if port not in (80, 443) and not allow_private:
        raise FetchError("only ports 80 and 443 can be fetched")
    addresses = resolver(host, port)
    if not addresses:
        raise FetchError(f"could not resolve {host}")
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if not ip.is_global and not allow_private:
            raise FetchError("the URL points to a private or local address")
    return host, addresses[0], port


def fetch(
    url: str,
    *,
    resolver: Resolver = _resolve,
    transport: httpx.BaseTransport | None = None,
    allow_private: bool = False,
) -> tuple[str, str, float]:
    """Fetch a page. Returns (final url, body text, milliseconds taken)."""
    settings = get_settings()
    started = perf_counter()
    current = url
    with httpx.Client(
        transport=transport,
        timeout=settings.fetch_timeout_s,
        follow_redirects=False,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.8"},
    ) as client:
        for _hop in range(MAX_REDIRECTS + 1):
            host, address, port = check_url(current, resolver, allow_private)
            parts = urlsplit(current)
            ip_host = f"[{address}]" if ":" in address else address
            default_port = 443 if parts.scheme == "https" else 80
            netloc = ip_host if port == default_port else f"{ip_host}:{port}"
            pinned = parts._replace(netloc=netloc, fragment="").geturl()
            host_header = host if port == default_port else f"{host}:{port}"
            request = client.build_request(
                "GET", pinned, headers={"Host": host_header}, extensions={"sni_hostname": host}
            )
            try:
                response = client.send(request, stream=True)
            except httpx.HTTPError as exc:
                raise FetchError(f"could not fetch the page ({type(exc).__name__})") from exc
            try:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location:
                        raise FetchError("redirect without a destination")
                    current = urljoin(current, location)
                    continue
                if response.status_code != 200:
                    raise FetchError(f"the page answered with status {response.status_code}")
                content_type = (
                    response.headers.get("content-type", "").split(";")[0].strip().lower()
                )
                if content_type and content_type not in ALLOWED_TYPES:
                    raise FetchError(f"unsupported content type: {content_type}")
                chunks, size = [], 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > settings.fetch_max_bytes:
                        raise FetchError("the page is larger than the fetch limit")
                    chunks.append(chunk)
                    if perf_counter() - started > settings.fetch_timeout_s * 2:
                        raise FetchError("the page took too long to download")
                body = b"".join(chunks).decode(response.encoding or "utf-8", errors="replace")
                return current, body, (perf_counter() - started) * 1000
            finally:
                response.close()
    raise FetchError("too many redirects")
