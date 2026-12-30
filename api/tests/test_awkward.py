"""Things found by throwing awkward input at the running service."""

import httpx
import pytest
from cited_engine import ModelNotAllowed
from fastapi.testclient import TestClient

from bot import db as database
from bot import web_page
from bot.app import app
from bot.guard import Guard, LimitReached, Limits
from bot.parsing import BadFile
from bot.vectors import Embedder

HTML = httpx.Response(200, headers={"content-type": "text/html"}, content=b"<p>x</p>")


@pytest.fixture
def web(bot):
    app.state.bot, app.state.guard = bot, Guard(bot.db, Limits.all(10_000))
    yield TestClient(app)
    del app.state.bot, app.state.guard


@pytest.fixture
def visit(web):
    return web.post("/sandboxes").json()


@pytest.mark.parametrize("bad", ["\\ud800", "\\u0000"])
def test_characters_that_cannot_be_stored_are_dropped(web, visit, ask_model, bad):
    conv, json = f"/conversations/{visit['conversation_id']}", {"content-type": "application/json"}
    r = web.post(f"{conv}/messages", content=f'{{"text": "wash {bad}filter"}}', headers=json)
    assert r.status_code == 200 and "wash filter" in ask_model.seen[-1]
    r = web.post(f"{conv}/handoff", content=f'{{"contact": "sam{bad}"}}', headers=json)
    assert r.status_code == 201 and r.json()["contact"] == "sam"
    assert web.post(f"{conv}/messages", content=f'{{"text": "{bad}"}}',
                    headers=json).status_code == 422


def test_every_refusal_has_a_message_the_website_can_show(web, visit):
    conv = visit["conversation_id"]
    for r in (web.post(f"/conversations/{conv}/messages", json={"text": "x" * 501}),
              web.post(f"/sandboxes/{visit['id']}/documents"), web.get("/nothing")):
        assert r.status_code >= 400 and isinstance(r.json()["error"], str)


def test_web_addresses_with_other_letters_work(monkeypatch):
    asked = []
    monkeypatch.setattr(web_page, "public_address", lambda h, p: asked.append(h) or "93.184.216.34")

    def site(req):
        asked.append(req.headers["host"])
        return HTML
    web_page.fetch("https://münchen.de/zelt", httpx.MockTransport(site))
    assert asked == ["xn--mnchen-3ya.de"] * 2


@pytest.mark.parametrize("url", ["http://example.com/\x7f", "http://example.com/nowhere"])
def test_a_broken_address_or_redirect_is_not_a_crash(monkeypatch, url):
    monkeypatch.setattr(web_page, "public_address", lambda h, p: "93.184.216.34")
    with pytest.raises(BadFile):
        web_page.fetch(url, httpx.MockTransport(lambda r: httpx.Response(302)))


@pytest.mark.parametrize("ip", ["64:ff9b::7f00:1", "2002:7f00:1::", "::ffff:10.0.0.1"])
def test_private_addresses_inside_ipv6_ones_are_refused(monkeypatch, ip):
    monkeypatch.setattr(web_page.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (ip, 80))])
    with pytest.raises(BadFile):
        web_page.public_address("example.com", 80)


def test_a_document_that_does_not_fit_costs_no_search_budget(web, visit, bot, monkeypatch):
    asked = []
    monkeypatch.setattr(bot.embedder, "documents", asked.append, raising=False)
    monkeypatch.setattr(database, "MAX_PASSAGES", 31)
    page = b"".join(b"<h2>H%d</h2><p>filter</p>" % i for i in range(5))
    r = web.post(f"/sandboxes/{visit['id']}/documents", files={"file": ("a.html", page)})
    assert r.status_code == 409 and not asked


def test_new_text_has_a_daily_budget(db):
    class Saved:
        put = staticmethod(lambda *a: None)

        def documents(self, texts):
            raise ModelNotAllowed

    class Model:
        made = 0

        def make(self, kind, texts):
            self.made += len(texts)
            return [[0.0]] * len(texts)
    db.run("DELETE FROM cited.usage WHERE key = 'text:all'")
    guard, model = Guard(db, Limits(text_day=5)), Model()
    e = Embedder(Saved(), model, guard.new_text)
    e.documents(["a", "b", "c"])
    with pytest.raises(LimitReached, match="new text"):
        e.documents(["d", "e", "f"])
    e.documents(["g", "h"])  # what still fits is let in
    assert model.made == 5
