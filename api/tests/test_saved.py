import json
from dataclasses import replace
from uuid import uuid4

import pytest
from cited_engine.llm import Reply

from bot import demo, library, saved
from bot.chat import Bot
from bot.db import to_pgvector
from bot.guard import Allowance, Limits
from bot.parsing import read
from bot.vectors import make_embedder


@pytest.fixture
def real(db, bot, sandbox, tmp_path, monkeypatch):
    """The shop with its real search vectors, as visitors have it. No model runs: they are saved."""
    monkeypatch.setenv("VECTOR_CACHE", str(tmp_path / "v.db"))
    monkeypatch.delenv("CLOUDFLARE_AI_TOKEN", raising=False)
    embedder = make_embedder()
    for p in db.all("SELECT p.id, p.content FROM cited.passages p JOIN cited.documents d ON "
                    "d.id = p.document_id WHERE d.workspace_id = %s", sandbox):
        db.run("UPDATE cited.passages SET embedding = %s::vector WHERE id = %s",
               to_pgvector(embedder.documents([p["content"]])[0]), p["id"])
    return Bot(db, embedder, demo.PROMPT, [m.model for m in bot.models], demo.MIN_SCORE,
               demo.SUGGESTIONS, saved.load())


@pytest.fixture
def ask(real, db, sandbox):
    who = str(uuid4())

    def go(text):
        return real.reply(db.new_conversation(sandbox, "web"), text,
                          Allowance(db, replace(Limits(), prepared_network=1), who, None))
    return go


def newer_policy(db, embedder, ws):
    f = demo.FILES / demo.NEWER_POLICY
    library.add(db, embedder, ws, read(f.read_bytes(), f.name), f.name)


def test_every_suggested_question_has_an_answer_that_still_fits(ask, real, db, sandbox,
                                                                ask_model):
    """If this fails, the prompt or a document changed: run `make answers` and read the result."""
    for version in (2, 3):
        if version == 3:
            newer_policy(db, real.embedder, sandbox)
        for q in demo.SUGGESTIONS:
            r = ask(q)
            assert r["custom_left"] == 3, (version, q)
            assert r["kind"] == ("not_sure" if q == demo.NOT_COVERED else "answer"), (version, q)
            assert r["saved"] == (r["kind"] == "answer")  # the "not sure" text is the bot's own
            assert bool(r["citations"]) == (r["kind"] == "answer")
        assert ask(demo.SUGGESTIONS[0])["citations"][0]["version"] == version
    assert not ask_model.seen  # and so none was counted, though the limit here is one


def test_a_changed_document_gets_a_live_answer(ask, db, sandbox, ask_model):
    db.run("UPDATE cited.passages p SET content = replace(content, '14 days', '15 days') FROM "
           "cited.documents d WHERE d.id = p.document_id AND d.workspace_id = %s", sandbox)
    ask_model.answer = "Within 15 days [1]."
    r = ask(demo.SUGGESTIONS[0])
    assert r["text"] == "Within 15 days [1]." and not r["saved"] and len(ask_model.seen) == 1
    assert ask(demo.SUGGESTIONS[0])["kind"] == "used_up"  # live ones are counted


def test_a_saved_answer_passes_the_same_checks(ask, real, monkeypatch, tmp_path):
    real.saved = dict.fromkeys(real.saved, Reply("Yes [9].", 0, 0, False, "saved: m"))
    assert ask(demo.SUGGESTIONS[0])["kind"] == "not_sure"  # there is no passage 9
    f = tmp_path / "a.json"
    f.write_text(json.dumps([{"fingerprint": "x", "model": "m",
                              "text": "40 days is over the 60-day limit [1]."}]))
    monkeypatch.setattr(saved, "FILE", f)
    assert saved.load() == {}


def test_scripts_always_get_live_answers(real, db, sandbox, ask_model):
    r = real.reply(db.new_conversation(sandbox, "web"), demo.SUGGESTIONS[0])
    assert not r["saved"] and len(ask_model.seen) == 1
