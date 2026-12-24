"""Gemma at Cloudflare, with a stand-in for the network."""

import json

import httpx
import pytest
from cited_engine.llm import Model, ModelsUnavailable, ask_live

from bot import gemma

NEXT = Model("fake", "next", 5)


@pytest.fixture
def cloudflare(monkeypatch):
    """Set .reply to a (status, body) or an error. .seen lists the requests."""
    class Fake:
        reply, seen = None, []

        def respond(self, request):
            self.seen.append(request)
            if isinstance(self.reply, Exception):
                raise self.reply
            return httpx.Response(self.reply[0], json=self.reply[1])
    fake = Fake()
    fake.seen = []
    client = httpx.Client(transport=httpx.MockTransport(fake.respond))
    monkeypatch.setattr(gemma.httpx, "post", client.post)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc ")
    monkeypatch.setenv("CLOUDFLARE_AI_TOKEN", "tok ")
    return fake


def said(text, why="stop"):
    return 200, {"model": gemma.GEMMA.name, "usage": {"prompt_tokens": 9, "completion_tokens": 2},
                 "choices": [{"message": {"content": text}, "finish_reason": why}]}


def test_gemma_answers(cloudflare, ask_model):
    cloudflare.reply = said(" Yes [1]. ")
    r = ask_live((gemma.GEMMA, NEXT), "rules", "question")
    assert (r.text, r.model_version, r.prompt_tokens) == ("Yes [1].", gemma.GEMMA.name, 9)
    request = cloudflare.seen[0]
    body = json.loads(request.content)
    assert "/accounts/acc/ai/" in str(request.url)
    assert request.headers["authorization"] == "Bearer tok"
    assert [m["content"] for m in body["messages"]] == ["rules", "question"]
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert request.extensions["timeout"]["read"] == 10 and not ask_model.seen


@pytest.mark.parametrize("reply, why", [
    ((429, {"errors": [{"code": 3036}]}), "HTTP 429"), ((500, {}), "HTTP 500"),
    ((200, {"odd": 1}), "KeyError"), (said(""), "empty"), (said(None), "empty"),
    (said("Half an ans", "length"), "cut off"), (httpx.ReadTimeout("slow"), "ReadTimeout")])
def test_when_gemma_fails_the_next_model_answers(cloudflare, ask_model, reply, why):
    cloudflare.reply, ask_model.answer = reply, "From the next one [1]."
    assert ask_live((gemma.GEMMA, NEXT), "s", "u").text == "From the next one [1]."
    with pytest.raises(ModelsUnavailable, match=why):
        ask_live((gemma.GEMMA,), "s", "u")


def test_without_keys_the_next_model_answers(cloudflare, ask_model, monkeypatch):
    monkeypatch.delenv("CLOUDFLARE_AI_TOKEN")
    assert ask_live((gemma.GEMMA, NEXT), "s", "u").model_version == "next"
    assert not cloudflare.seen
