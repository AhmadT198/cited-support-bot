"""Download a page a visitor typed in, without letting them reach anything private.

The server can see addresses the visitor can't, such as the cloud's own metadata service. So
the name is looked up once, every address it points to must be public, and the download goes to
that exact address: looking it up again could give a different, private one.
"""

import ipaddress
import socket
import time
from urllib.parse import urljoin, urlsplit

import httpx

from bot.parsing import BadFile

MAX_BYTES, SECONDS, REDIRECTS = 2_000_000, 10, 3
NOT_ALLOWED = "This address can't be used. Please enter a public web page."


def public_address(host: str, port: int) -> str:
    try:
        found = {i[4][0] for i in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    except (OSError, UnicodeError):
        raise BadFile("This web address can't be found.") from None
    for a in found:
        ip = ipaddress.ip_address(a.split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            raise BadFile(NOT_ALLOWED)
    return sorted(found, key=lambda a: ":" in a)[0]  # IPv4 first


def fetch(url: str, transport: httpx.BaseTransport | None = None) -> tuple[bytes, str]:
    """Returns (html, final address)."""
    deadline = time.monotonic() + SECONDS
    with httpx.Client(timeout=5, transport=transport, trust_env=False) as client:
        for _ in range(REDIRECTS + 1):
            try:
                parts = urlsplit(url)
                port = parts.port or (443 if parts.scheme == "https" else 80)
            except ValueError:
                raise BadFile(NOT_ALLOWED) from None
            host = parts.hostname
            if parts.scheme not in ("http", "https") or not host or port not in (80, 443) \
                    or parts.username:
                raise BadFile(NOT_ALLOWED)
            ip = public_address(host, port)
            target = httpx.URL(url).copy_with(host=ip, fragment=None)
            try:
                with client.stream("GET", target, headers={
                        "Host": parts.netloc, "User-Agent": "cited-support-bot",
                        "Accept": "text/html"}, extensions={"sni_hostname": host}) as r:
                    if r.is_redirect:
                        url = urljoin(url, r.headers["location"])
                        continue
                    if r.status_code != 200:
                        raise BadFile(f"The page answered with an error ({r.status_code}).")
                    if "html" not in r.headers.get("content-type", ""):
                        raise BadFile("This address is not a web page. Download the file and "
                                      "upload it instead.")
                    data = b""
                    for chunk in r.iter_bytes():
                        data += chunk
                        if len(data) > MAX_BYTES:
                            raise BadFile("This page is too large.")
                        if time.monotonic() > deadline:
                            raise BadFile("This page took too long to load.")
                    return data, url
            except (httpx.HTTPError, httpx.InvalidURL):
                raise BadFile("This page can't be loaded.") from None
    raise BadFile("This address redirects too many times.")
