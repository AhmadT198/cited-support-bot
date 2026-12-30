"""Vectors from Cloudflare, with a stand-in for its answers."""

import json

import httpx
import numpy as np
import pytest
from cited_engine import CachedEmbedder, ModelNotAllowed
from fastapi.testclient import TestClient

from bot.app import app
from bot.chat import DOWN, SEARCH_SPENT
from bot.guard import Guard, Limits
from bot.vectors import Cloudflare, Embedder, SearchDown, SearchUsedUp, load_saved


def cloudflare(answer=None, seen=None, status=200):
    def respond(request):
        body = json.loads(request.content)
        if seen is not None:
            seen.append((request, body))
        if isinstance(answer, Exception):
            raise answer
        texts = body.get("queries") or body.get("documents")
        data = [[float(len(t)), 1.0] + [0.5] * 1022 for t in texts]
        return httpx.Response(status, json=answer or {"result": {"data": data}, "success": True})
    return Cloudflare("acc", "tok", httpx.Client(transport=httpx.MockTransport(respond)))


def test_only_new_texts_are_sent_and_only_once(tmp_path):
    seen = []
    e = Embedder(CachedEmbedder(tmp_path / "v.db"), cloudflare(seen=seen))
    v = e.question("hello")
    assert len(v) == 768 and np.linalg.norm(v) == pytest.approx(1)
    assert v[0] == pytest.approx(5 * v[1])
    assert e.question("hello") == pytest.approx(v) and len(seen) == 1
    request, body = seen[0]
    assert request.headers["Authorization"] == "Bearer tok" and "/acc/ai/run/" in str(request.url)
    assert body["queries"] == ["hello"] and body["instruction"].startswith("Given a web search")
    texts = ["x" * n for n in range(1, 71)]
    vs = e.documents([*texts, "x"])
    assert [len(b["documents"]) for _, b in seen[1:]] == [32, 32, 6]
    assert [round(v[0] / v[1]) for v in vs] == [*range(1, 71), 1]  # still in order
    e.question("x")  # a question and a document with the same words are different
    assert len(seen) == 5


def test_trouble_is_never_a_vector(tmp_path):
    for answer, status, error in (
            ({"errors": [{"code": 3036}]}, 429, SearchUsedUp),
            ({"errors": [{"code": 3040}]}, 429, SearchDown), ({"errors": []}, 500, SearchDown),
            (httpx.ReadTimeout("slow"), 200, SearchDown), ({"result": None}, 200, SearchDown),
            ([1], 200, SearchDown), ({"result": {"data": [[1.0] * 768] * 2}}, 200, SearchDown),
            ({"result": {"data": [[1.0] * 10]}}, 200, SearchDown),
            ({"result": {"data": [[0.0] * 1024]}}, 200, SearchDown)):
        saved = CachedEmbedder(tmp_path / "v.db")
        with pytest.raises(SearchDown) as e:
            Embedder(saved, cloudflare(answer, status=status)).question("q")
        assert e.type is error and "tok" not in str(e.value)
        with pytest.raises(ModelNotAllowed):
            saved.question("q")


def test_the_saved_vectors_cover_the_demo(tmp_path):
    from bot import demo
    cache = CachedEmbedder(tmp_path / "v.db")
    assert load_saved(cache)["document"] > 20
    e = Embedder(cache)
    assert all(len(e.question(q)) == 768 for q in demo.SUGGESTIONS)
    with pytest.raises(ModelNotAllowed):
        e.question("something new")


def test_visitors_are_told_when_search_is_down(bot, monkeypatch):
    monkeypatch.delenv("SITE_SECRET", raising=False)
    app.state.bot, app.state.guard = bot, Guard(bot.db, Limits.all(10_000))
    try:
        web = TestClient(app)
        s = web.post("/sandboxes").json()

        def ask():
            r = web.post(f"/conversations/{s['conversation_id']}/messages",
                         json={"text": "Can I wash the filter?"}).json()
            return r["kind"], r["text"], r["retry"]
        for error, text, retry in ((SearchDown("x"), DOWN, True),
                                   (SearchUsedUp(), SEARCH_SPENT, False)):
            def fail(*_, error=error):
                raise error
            monkeypatch.setattr(bot.embedder, "_vector", fail)
            assert ask() == ("unavailable", text, retry)
            r = web.post(f"/sandboxes/{s['id']}/documents",
                         files={"file": ("a.html", b"<h1>Filter</h1><p>wash it</p>")})
            assert r.status_code == 503 and "error" in r.json()
        assert web.get(f"/sandboxes/{s['id']}/gaps").json() == []
    finally:
        del app.state.bot, app.state.guard
