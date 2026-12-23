import socket

import httpx
import pytest

from bot import web_page
from bot.parsing import BadFile

PUBLIC = "93.184.216.34"


@pytest.fixture
def names(monkeypatch):
    table = {"shop.test": [PUBLIC], "inside.test": ["10.0.0.5"],
             "mixed.test": [PUBLIC, "127.0.0.1"]}

    def lookup(host, port, **_):
        try:
            socket.inet_pton(socket.AF_INET6 if ":" in host else socket.AF_INET, host)
            found = [host]
        except OSError:
            found = table[host]
        return [(0, 0, 0, "", (a, port)) for a in found]
    monkeypatch.setattr(web_page.socket, "getaddrinfo", lookup)


def serve(handler):
    seen = []

    def wrapped(request):
        seen.append(request)
        return handler(request)
    return httpx.MockTransport(wrapped), seen


HTML = {"content-type": "text/html; charset=utf-8"}


def test_a_public_page_is_loaded_from_the_checked_address(names):
    t, seen = serve(lambda r: httpx.Response(200, headers=HTML, text="<p>Hi</p>"))
    assert web_page.fetch("https://shop.test/faq?x=1", t) == (b"<p>Hi</p>",
                                                              "https://shop.test/faq?x=1")
    r = seen[0]
    assert r.url.host == PUBLIC and r.headers["host"] == "shop.test"
    assert r.extensions["sni_hostname"] == "shop.test"  # the certificate is still checked


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://169.254.169.254/latest/meta-data", "http://[::1]/",
    "http://[::ffff:10.0.0.1]/", "http://inside.test/", "http://mixed.test/", "file:///etc/passwd",
    "http://shop.test:5432/", "http://user:pw@shop.test/", "http://", "ftp://shop.test/",
    "http://100.64.0.1/", "http://shop.test:99999/"])
def test_private_addresses_are_never_contacted(names, url):
    t, seen = serve(lambda r: httpx.Response(200, headers=HTML, text="secret"))
    with pytest.raises(BadFile):
        web_page.fetch(url, t)
    assert not seen


def test_a_redirect_to_a_private_address_is_refused(names):
    t, seen = serve(lambda r: httpx.Response(302, headers={"location": "http://inside.test/"}))
    with pytest.raises(BadFile, match="can't be used"):
        web_page.fetch("https://shop.test/", t)
    assert len(seen) == 1


def test_loops_large_pages_and_other_files_are_refused(names):
    loop, _ = serve(lambda r: httpx.Response(302, headers={"location": "/again"}))
    big, _ = serve(lambda r: httpx.Response(200, headers=HTML, content=b"a" * 2_000_001))
    pic, _ = serve(lambda r: httpx.Response(200, headers={"content-type": "image/png"}))
    for t, message in ((loop, "too many times"), (big, "too large"), (pic, "not a web page")):
        with pytest.raises(BadFile, match=message):
            web_page.fetch("https://shop.test/", t)
