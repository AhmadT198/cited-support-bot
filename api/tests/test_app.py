from uuid import uuid4

import pytest
from cited_engine import CachedEmbedder
from fastapi.testclient import TestClient

from bot import demo
from bot.app import app
from bot.db import Database, open_pool
from bot.guard import Guard, Limits


@pytest.fixture
def web(bot):
    app.state.bot, app.state.guard = bot, Guard(bot.db, Limits.all(10_000))
    yield TestClient(app)  # without `with`, so it leaves the shared database open
    del app.state.bot, app.state.guard


@pytest.fixture
def visit(web):
    return web.post("/sandboxes").json()


def test_the_whole_visit(web, visit, ask_model):
    ws, conv = visit["id"], visit["conversation_id"]
    assert len(visit["documents"]) == 5 and visit["shop"] == demo.SHOP

    def ask(text):
        return web.post(f"/conversations/{conv}/messages", json={"text": text}).json()
    ask_model.answer = "Yes [1]."
    first = ask("Can I return opened headphones?")["citations"][0]
    with open(demo.FILES / demo.NEWER_POLICY, "rb") as f:
        up = web.post(f"/sandboxes/{ws}/documents", files={"file": ("new.pdf", f)})
    assert up.status_code == 201 and (up.json()["version"], up.json()["replaced"]) == (3, 2)
    second = ask("Can I return opened headphones?")["citations"][0]
    assert (first["version"], second["version"]) == (2, 3)
    for c in (first, second):  # "View document" works for the old answer too
        d = web.get(f"/sandboxes/{ws}/documents/{c['document_id']}/versions/{c['version']}").json()
        assert c["text"] in [p["text"] for p in d["passages"] if p["id"] == c["passage_id"]]
    ask("Do you sell kayaks?")
    assert [g["question"] for g in web.get(f"/sandboxes/{ws}/gaps").json()] == [
        "Do you sell kayaks?"]
    h = web.post(f"/conversations/{conv}/handoff", json={"contact": "sam@example.com"}).json()
    again = web.post(f"/conversations/{conv}/handoff", json={}).json()
    assert h["id"] == again["id"] and again["contact"] == "sam@example.com"
    assert len(h["transcript"]) == 6 and h["delivered"] is False
    assert "draft" not in h["transcript"][-1]


def test_the_shops_own_space_is_closed_to_the_web(web, db):
    shop = db.shop()
    conv = db.new_conversation(shop, "telegram")
    assert web.get(f"/sandboxes/{shop}/gaps").status_code == 404
    assert web.get(f"/sandboxes/{shop}/documents").status_code == 404
    assert web.post(f"/sandboxes/{shop}/documents",
                    files={"file": ("a.html", b"<p>x</p>")}).status_code == 404
    assert web.post(f"/conversations/{conv}/messages", json={"text": "hi"}).status_code == 404
    assert web.post(f"/conversations/{conv}/handoff", json={}).status_code == 404


def test_bad_requests_get_a_message_and_not_a_crash(web, visit):
    ws, conv = visit["id"], visit["conversation_id"]
    for text in ("", "   ", "x" * 501):
        assert web.post(f"/conversations/{conv}/messages", json={"text": text}).status_code == 422
    assert web.post(f"/conversations/{conv}/messages", json={"text": "a\x00b"}).status_code == 200
    r = web.post(f"/sandboxes/{ws}/documents", files={"file": ("a.pdf", b"nope")})
    assert r.status_code == 422 and "PDF" in r.json()["error"]
    assert web.post(f"/sandboxes/{ws}/documents").status_code == 422
    r = web.post(f"/sandboxes/{ws}/documents", data={"url": "http://127.0.0.1/"})
    assert r.status_code == 422 and "public web page" in r.json()["error"]
    assert web.get(f"/sandboxes/{uuid4()}/documents").status_code == 404


def test_without_the_model_an_unprepared_question_says_so(web, visit, bot, tmp_path):
    bot.embedder = CachedEmbedder(tmp_path / "v.db")
    r = web.post(f"/conversations/{visit['conversation_id']}/messages",
                 json={"text": "Something new?"})
    assert r.status_code == 501 and "prepared questions" in r.json()["error"]


def test_a_database_outage_is_a_clear_503(web, bot):
    good = bot.db
    bot.db = Database(open_pool("postgresql://x:x@127.0.0.1:1/x", 1))
    bot.db.pool.timeout = 0.5
    try:
        r = web.post("/sandboxes")
    finally:
        bot.db.pool.close()
        bot.db = good
    assert r.status_code == 503 and "database isn't responding" in r.json()["error"]
