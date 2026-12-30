"""The real handler and database, with a pretend Telegram on the other end of the wire."""

import json
import logging
from dataclasses import replace
from itertools import count

import httpx
import pytest
from cited_engine import ModelNotAllowed
from fastapi.testclient import TestClient

from bot import demo, telegram
from bot.app import app
from bot.guard import Guard, Limits
from bot.telegram import Api, Telegram, TelegramError, answer_message, clip, size

ROOMY = Limits.all(10_000)
TOKEN, GROUP, SECRET = "777:not-a-real-token", -500, "s" * 40
ids, chats = count(1), count(1000)


class FakeTelegram:
    def __init__(self):
        self.sent, self.presses, self.fail = [], [], {}  # fail: {chat id: (code, extra)}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        method, p = request.url.path.rsplit("/", 1)[1], json.loads(request.content)
        if method == "answerCallbackQuery":
            self.presses.append(p)
        if method == "sendMessage":
            if bad := self.fail.get(p["chat_id"]):
                if bad == "down":
                    raise httpx.ConnectError(f"no route to {request.url}")
                return httpx.Response(bad[0], json={"ok": False, "error_code": bad[0],
                                                    "description": "no", "parameters": bad[1]})
            self.sent.append(p)
        return httpx.Response(200, json={"ok": True, "result": {}})

    def to(self, chat):
        return [m for m in self.sent if m["chat_id"] == chat]


@pytest.fixture
def wire():
    return FakeTelegram()


@pytest.fixture
def tg(bot, wire):
    return Telegram(bot, Api(TOKEN, httpx.Client(transport=httpx.MockTransport(wire))), GROUP,
                    Guard(bot.db, ROOMY))


@pytest.fixture
def chat(db):
    n = next(chats)
    yield n
    db.run("DELETE FROM cited.conversations WHERE chat_id = %s", n)


def says(chat, text=None, **more):
    m = {"message_id": 1, "chat": {"id": chat, "type": "private"}, **more}
    return {"update_id": next(ids), "message": m | ({"text": text} if text else {})}


def presses(chat, data, username="sam"):
    return {"update_id": next(ids), "callback_query": {
        "id": "1", "data": data, "from": {"username": username},
        "message": {"chat": {"id": chat, "type": "private"}}}}


def button(m):
    return m["reply_markup"]["inline_keyboard"][0][0]["callback_data"]


def agent(text, to_text, author=777, chat=GROUP):
    return {"update_id": next(ids), "message": {
        "message_id": 9, "text": text, "chat": {"id": chat, "type": "group"},
        "reply_to_message": {"text": to_text, "from": {"id": author}}}}


def test_an_answer_shows_the_exact_passage(tg, wire, chat):
    tg.handle(says(chat, "Can I return opened headphones?"))
    [m] = wire.to(chat)
    assert m["text"].startswith("Yes [1].") and "Returns Policy, version 2, page" in m["text"]
    [e] = m["entities"]
    raw = m["text"].encode("utf-16-le")
    quote = raw[e["offset"] * 2:(e["offset"] + e["length"]) * 2].decode("utf-16-le")
    assert e["type"] == "expandable_blockquote" and "return an opened item" in quote
    assert "parse_mode" not in m


def test_the_same_update_twice_gets_one_answer(tg, wire, chat, ask_model, db):
    u = says(chat, "Can I return opened headphones?")
    tg.handle(u)
    tg.handle(u)
    db.run("UPDATE cited.telegram_updates SET claimed_at = now() - interval '1 hour' "
           "WHERE update_id = %s", u["update_id"])
    tg.handle(u)  # a late repeat
    assert len(wire.to(chat)) == 1 and len(ask_model.seen) == 1


def test_an_update_being_worked_on_is_not_started_twice(tg, db, chat, ask_model):
    u = says(chat, "Can I return opened headphones?")
    db.claim_update(u["update_id"])
    with pytest.raises(telegram.Busy):
        tg.handle(u)
    assert not ask_model.seen
    db.run("UPDATE cited.telegram_updates SET claimed_at = now() - interval '91 seconds' "
           "WHERE update_id = %s", u["update_id"])  # that worker died
    tg.handle(u)
    assert len(ask_model.seen) == 1


def test_a_failed_send_is_repeated_without_asking_the_ai_again(tg, wire, chat, ask_model):
    u = says(chat, "Can I return opened headphones?")
    wire.fail[chat] = "down"
    with pytest.raises(TelegramError):
        tg.handle(u)
    wire.fail.clear()
    tg.handle(u)
    assert len(wire.to(chat)) == 1 and len(ask_model.seen) == 1


def test_gives_up_after_five_tries_and_when_blocked(tg, wire, chat, db):
    u = says(chat, "hello")
    wire.fail[chat] = "down"
    for _ in range(telegram.MAX_ATTEMPTS):
        with pytest.raises(TelegramError):
            tg.handle(u)
    tg.handle(u)
    assert db.update_is_done(u["update_id"])
    wire.fail[chat] = (403, {})
    u = says(chat, "hello")
    tg.handle(u)  # the customer blocked the bot
    assert db.update_is_done(u["update_id"])


def test_a_person_gets_the_conversation_and_can_answer(tg, wire, chat):
    tg.handle(says(chat, "Hello, I'm sam@example.com"))
    tg.handle(says(chat, "Do you sell kayaks?"))
    data = button(wire.to(chat)[-1])
    tg.handle(presses(chat, data))
    [request] = wire.to(GROUP)
    assert "Contact: @sam" in request["text"] and "Do you sell kayaks?" in request["text"]
    assert "sam@example.com" not in request["text"] and "s***@example.com" in request["text"]
    assert wire.to(chat)[-1]["text"] == telegram.SENT and wire.presses
    tg.handle(agent("We don't, sorry.", request["text"]))
    assert wire.to(chat)[-1]["text"] == "Support team: We don't, sorry."
    assert wire.to(GROUP)[-1]["text"] == "Sent to the customer."


def test_asking_again_sends_only_what_is_new(tg, wire, chat):
    tg.handle(says(chat, "Do you sell kayaks?"))
    data = button(wire.to(chat)[-1])
    tg.handle(presses(chat, data))
    tg.handle(presses(chat, data))
    assert len(wire.to(GROUP)) == 1
    tg.handle(says(chat, "Do you sell skis?"))
    tg.handle(presses(chat, button(wire.to(chat)[-1])))
    assert len(wire.to(GROUP)) == 2 and "skis" in wire.to(GROUP)[-1]["text"]


def test_when_the_group_cannot_be_reached_the_customer_is_told(tg, wire, chat):
    tg.handle(says(chat, "talk to a person please"))
    data = button(wire.to(chat)[-1])
    wire.fail[GROUP] = "down"
    tg.handle(presses(chat, data))
    m = wire.to(chat)[-1]
    assert m["text"] == telegram.NOT_SENT and button(m) == data
    wire.fail.clear()
    tg.handle(presses(chat, data))
    assert len(wire.to(GROUP)) == 1 and wire.to(chat)[-1]["text"] == telegram.SENT


def test_the_group_can_change_its_number(tg, wire, chat):
    tg.handle(says(chat, "talk to a person please"))
    wire.fail[GROUP] = (400, {"migrate_to_chat_id": -100500})
    tg.handle(presses(chat, button(wire.to(chat)[-1])))
    assert len(wire.to(-100500)) == 1 and wire.to(chat)[-1]["text"] == telegram.SENT


def test_only_replies_to_the_bots_own_requests_reach_a_customer(tg, wire, chat, db):
    tg.handle(says(chat, "talk to a person please"))
    tg.handle(presses(chat, button(wire.to(chat)[-1])))
    request, before = wire.to(GROUP)[0]["text"], len(wire.sent)
    tg.handle(agent("hi", request, author=5))  # someone else's copy of the text
    tg.handle(agent("hi", "Sent to the customer."))
    tg.handle(agent("hi", request, chat=-9))  # another group
    tg.handle({"update_id": next(ids), "message": {
        "message_id": 1, "text": "lunch?", "chat": {"id": GROUP, "type": "group"}}})
    assert len(wire.sent) == before


def test_a_button_works_only_in_its_own_chat(tg, wire, chat):
    tg.handle(says(chat, "talk to a person please"))
    tg.handle(presses(next(chats), button(wire.to(chat)[-1])))
    tg.handle(presses(chat, "person:nonsense"))
    assert not wire.to(GROUP) and wire.to(chat)[-1]["text"] == telegram.CHAT_ENDED


def test_start_does_not_reset_the_order_guesses(tg, wire, chat):
    for i in range(5):
        tg.handle(says(chat, f"order #1042 wrong{i}@example.com"))
    tg.handle(says(chat, "/start"))
    tg.handle(says(chat, "order #1042 sam@example.com"))
    assert "Out for delivery" not in wire.to(chat)[-1]["text"]


def test_an_order_over_two_messages(tg, wire, chat):
    tg.handle(says(chat, "Where's my order #1042?"))
    tg.handle(says(chat, "sam@example.com"))
    assert "Out for delivery" in wire.to(chat)[-1]["text"]


def test_the_websites_link_brings_the_uploaded_policy(tg, wire, chat, bot, sandbox, db):
    from bot import library
    from bot.parsing import read
    f = demo.FILES / demo.NEWER_POLICY
    library.add(db, bot.embedder, sandbox, read(f.read_bytes(), f.name), f.name)
    tg.handle(says(chat, f"/start {sandbox}"))
    assert telegram.OWN_COPY in wire.to(chat)[-1]["text"]
    tg.handle(says(chat, "Can I return opened headphones?"))
    assert "version 3" in wire.to(chat)[-1]["text"]
    for wrong in (db.shop(), "nonsense", "00000000-0000-0000-0000-000000000000"):
        tg.handle(says(chat, f"/start {wrong}"))
        assert telegram.OWN_COPY not in wire.to(chat)[-1]["text"]
        tg.handle(says(chat, "Can I return opened headphones?"))
        assert "version 2" in wire.to(chat)[-1]["text"]


def test_a_new_conversation_after_a_long_silence(db, chat):
    first = db.chat_conversation(chat)
    assert db.chat_conversation(chat) == first
    db.run("UPDATE cited.conversations SET created_at = now() - interval '13 hours' "
           "WHERE id = %s", first)
    assert db.chat_conversation(chat) != first


def test_things_it_cannot_read(tg, wire, chat, bot, monkeypatch):
    tg.handle(says(chat, photo=[{}]))
    tg.handle(says(chat, "x" * 501))

    def no_model(*_):
        raise ModelNotAllowed("no")
    monkeypatch.setattr(bot, "reply", no_model)
    tg.handle(says(chat, "something new"))
    assert [m["text"] for m in wire.to(chat)] == [telegram.TEXT_ONLY, telegram.TOO_LONG,
                                                  telegram.NOT_PREPARED]
    for odd in ({}, {"update_id": next(ids)}, {"update_id": next(ids), "message": {}},
                {"update_id": next(ids), "callback_query": {"id": "1"}}):
        tg.handle(odd)


def test_long_messages_fit(tg):
    c = {"number": 1, "title": "T", "version": 1, "page": 2, "heading": "H", "text": "😀 " * 900}
    r = {"text": "😀" * 2500, "citations": [c | {"number": i} for i in range(8)],
         "offer_person": True}
    m = answer_message(1, "c", r)
    assert size(m["text"]) <= 4096 and len(m["entities"]) == 8
    assert all(e["offset"] + e["length"] <= size(m["text"]) for e in m["entities"])
    r = {"text": "😀 Yes", "citations": [c | {"text": "the passage"}], "offer_person": False}
    m = answer_message(1, "c", r)
    [e], raw = m["entities"], m["text"].encode("utf-16-le")
    assert raw[e["offset"] * 2:(e["offset"] + e["length"]) * 2] == "the passage".encode("utf-16-le")
    assert clip("short", 10) == "short" and size(clip("😀" * 9, 10)) <= 10


@pytest.fixture
def web(bot, tg):
    app.state.bot, app.state.telegram, app.state.guard = bot, tg, tg.guard
    yield TestClient(app, raise_server_exceptions=False)
    del app.state.bot, app.state.telegram, app.state.guard


def test_the_webhook_needs_the_secret(web, wire, chat, monkeypatch):
    def post(secret):
        return web.post("/telegram", json=says(chat, "hello"),
                        headers={"X-Telegram-Bot-Api-Secret-Token": secret}).status_code
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    assert post("") == 404
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", SECRET)
    assert post("") == 403 and post("wrong") == 403 and not wire.sent
    assert post(SECRET) == 200 and len(wire.to(chat)) == 1


def test_telegram_is_told_to_try_again(web, wire, db, chat, monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", SECRET)
    head, u = {"X-Telegram-Bot-Api-Secret-Token": SECRET}, says(chat, "hello")
    wire.fail[chat] = "down"
    assert web.post("/telegram", json=u, headers=head).status_code == 500
    wire.fail.clear()
    assert web.post("/telegram", json=u, headers=head).status_code == 200
    busy = says(chat, "hello")
    db.claim_update(busy["update_id"])
    assert web.post("/telegram", json=busy, headers=head).status_code == 503


def test_a_website_request_reaches_the_group(web, wire):
    conv = web.post("/sandboxes").json()["conversation_id"]
    web.post(f"/conversations/{conv}/messages", json={"text": "Do you sell kayaks?"})
    wire.fail[GROUP] = "down"
    assert web.post(f"/conversations/{conv}/handoff", json={}).json()["delivered"] is False
    wire.fail.clear()
    h = web.post(f"/conversations/{conv}/handoff", json={"contact": "a@example.com"}).json()
    [m] = wire.to(GROUP)
    assert h["delivered"] and "the website" in m["text"] and "a@example.com" in m["text"]
    web.post("/telegram", json={})


def test_the_token_never_shows_up(tg, wire, chat, caplog):
    caplog.set_level(logging.DEBUG)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    wire.fail[chat] = "down"
    with pytest.raises(TelegramError) as e:
        tg.handle(says(chat, "hello"))
    tg.handle(says(next(chats), "hello"))
    assert "not-a-real-token" not in str(e.getrepr()) + caplog.text


def test_a_chat_has_limits_too(tg, wire, chat, ask_model):
    tg.guard = Guard(tg.db, replace(ROOMY, questions_hour=1, requests_hour=1))
    tg.handle(says(chat, "talk to a person please"))
    data = button(wire.to(chat)[-1])
    tg.handle(says(chat, "Can I return opened headphones?"))
    assert "ask again in" in wire.to(chat)[-1]["text"] and not ask_model.seen
    tg.handle(presses(chat, data))
    tg.handle(presses(chat, data))
    assert len(wire.to(GROUP)) == 1 and "several requests" in wire.to(chat)[-1]["text"]


def test_upkeep_passes_on_what_got_stuck(web, tg, wire, db, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "cron")
    conv = web.post("/sandboxes").json()["conversation_id"]
    wire.fail[GROUP] = "down"
    h = web.post(f"/conversations/{conv}/handoff", json={"contact": "stuck@example.com"}).json()
    db.run("UPDATE cited.handoffs SET created_at = now() - interval '5 minutes' WHERE id = %s",
           h["id"])
    wire.fail.clear()
    r = web.post("/upkeep", headers={"Authorization": "Bearer cron"}).json()
    assert r["delivered"] >= 1 and any("stuck@" in m["text"] for m in wire.to(GROUP))


def test_a_chat_gets_a_few_custom_questions(tg, wire, chat, ask_model):
    tg.guard = Guard(tg.db, replace(ROOMY, custom_visitor=1))
    for text in ("/start", "Can I return opened headphones?", "/start", "Can I wash the filter?"):
        tg.handle(says(chat, text))
    said = [m["text"] for m in wire.to(chat)]
    assert "1 questions of your own a day" in said[0] and "[1]" in said[1]
    assert "used your 1 custom questions" in said[3] and len(ask_model.seen) == 1
