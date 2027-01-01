"""Limits, the AI budget, the robot check and who the service believes."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from itertools import count
from uuid import uuid4

import httpx
import pytest
from cited_engine.llm import Model
from fastapi.testclient import TestClient

from bot import guard
from bot.app import app
from bot.chat import DOWN, SPENT
from bot.guard import BudgetedModel, CheckDown, Guard, LimitReached, Limits, Refused, network

ROOMY = Limits.all(10_000)
names = (f"visitor-{i}" for i in count())


@pytest.fixture
def web(bot, monkeypatch):
    app.state.bot = bot
    monkeypatch.setenv("SITE_SECRET", "site")

    def make(limits=ROOMY, **kw):
        app.state.guard = Guard(bot.db, limits, **kw)
        return TestClient(app, headers={"X-Site-Secret": "site", "X-Visitor": next(names)})
    yield make
    del app.state.bot, app.state.guard


def cloudflare(answer, seen=None):
    def respond(request):
        if seen is not None:
            seen.append(request.content.decode())
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(200, json=answer)
    return httpx.Client(transport=httpx.MockTransport(respond))


def test_the_last_place_goes_to_one_of_many(db):
    with ThreadPoolExecutor(8) as ex:
        waits = list(ex.map(lambda _: db.spend("race", "hour", 5), range(40)))
    assert waits.count(0) == 5 and all(0 < w <= 3600 for w in waits if w)
    assert db.used("race", "hour") == 5 and db.spend("off", "day", 0) > 0
    db.run("UPDATE cited.usage SET starts_at = starts_at - interval '1 hour' WHERE key = 'race'")
    assert db.spend("race", "hour", 5) == 0  # a new hour


def test_each_visitor_has_their_own_limit(web):
    a = web(replace(ROOMY, questions_hour=2))
    b = TestClient(app, headers={"X-Site-Secret": "site", "X-Visitor": next(names)})
    conv = a.post("/sandboxes").json()["conversation_id"]

    def ask(who):
        return who.post(f"/conversations/{conv}/messages", json={"text": "hello"})
    assert [ask(a).status_code for _ in range(3)] == [200, 200, 429]
    r = ask(a)
    assert "ask again in" in r.json()["error"] and int(r.headers["Retry-After"]) > 0
    assert ask(b).status_code == 200


def test_spaces_uploads_and_requests_are_limited(web):
    v = web(replace(ROOMY, sandboxes_hour=1, uploads_hour=1, requests_hour=1))
    s = v.post("/sandboxes").json()
    assert v.post("/sandboxes").status_code == 429

    def upload():
        page = b"<h1>Note</h1><p>wash the filter</p>"
        return v.post(f"/sandboxes/{s['id']}/documents",
                      files={"file": ("a.html", page)}).status_code
    assert (upload(), upload()) == (201, 429)
    path = f"/conversations/{s['conversation_id']}/handoff"
    assert [v.post(path, json={}).status_code for _ in range(2)] == [201, 429]
    app.state.guard = Guard(app.state.bot.db, replace(ROOMY, live_sandboxes=0))
    assert "very busy" in v.post("/sandboxes").json()["error"]


def test_only_the_website_can_say_who_is_asking(web):
    web()
    for headers in ({}, {"X-Site-Secret": "wrong", "X-Visitor": "1.2.3.4"}):
        c = TestClient(app, headers=headers)
        assert c.post("/sandboxes").status_code == 403
        assert c.get("/health").status_code == 200


def test_addresses_are_grouped_and_never_stored(db):
    assert network("2001:db8:1:2:aaaa::1") == network("2001:db8:1:2:bbbb::9") != network(
        "2001:db8:1:3::1")
    assert network("::ffff:9.9.9.9") == network("9.9.9.9") == "9.9.9.9"
    Guard(db).question("203.0.113.77")
    assert not db.all("SELECT 1 FROM cited.usage WHERE key LIKE %s", "%203.0.113%")


def test_the_robot_check(web):
    seen = []
    v = web(turnstile_secret="s", client=cloudflare({"success": True}, seen))
    assert v.post("/sandboxes").status_code == 403 and not seen
    assert v.post("/sandboxes", json={"robot_check": "abc"}).status_code == 201
    assert "response=abc" in seen[0]
    g = app.state.guard
    for answer, error in (({"success": False, "error-codes": ["timeout-or-duplicate"]}, Refused),
                          ({"success": False, "error-codes": ["invalid-input-secret"]}, CheckDown),
                          (httpx.ConnectError("x"), CheckDown), ({"odd": 1}, CheckDown)):
        g._client = cloudflare(answer)
        with pytest.raises(error):
            g.new_sandbox("someone", "abc")
    assert v.post("/sandboxes", json={"robot_check": "abc"}).status_code == 503


def test_the_ai_budget_moves_on_to_the_next_model(bot, sandbox, ask_model, db):
    def model(name, n):
        return BudgetedModel("fake", name, 5, db=db, per_day=n)
    bot.models = (model("first", 1), model("second", 1))
    conv = db.new_conversation(sandbox, "web")

    def ask():
        r = bot.reply(conv, "Can I return opened headphones?")
        return r["kind"], r["retry"], db.one(
            "SELECT model FROM cited.messages WHERE id = %s", r["id"])["model"], r["text"]
    assert ask()[:3] == ("answer", False, "first")
    assert ask()[:3] == ("answer", False, "second")
    assert ask() == ("unavailable", False, None, SPENT) and len(ask_model.seen) == 2
    ask_model.answer = httpx.ConnectError("down")
    bot.models = (model("third", 9),)
    assert ask() == ("unavailable", True, None, DOWN)


def test_the_live_models_have_a_budget(db):
    from bot import demo
    models = guard.budgeted(demo.MODELS, db, Limits())
    assert [(m.backend, m.per_day, m.period) for m in models] == [
        ("gemini", 350, "day"), ("cloudflare", 600, "utc day"), ("nvidia", 1000, "day")]
    assert [(m.name, m.thinking) for m in models] == [(m.name, m.thinking) for m in demo.MODELS]
    assert all(isinstance(m, Model) for m in models)


def test_upkeep(web, db, monkeypatch):
    v = web()
    monkeypatch.delenv("CRON_SECRET", raising=False)
    assert v.post("/upkeep").status_code == 404
    monkeypatch.setenv("CRON_SECRET", "cron")
    assert v.post("/upkeep").status_code == 403
    old = db.new_sandbox()["id"]
    db.run("UPDATE cited.workspaces SET expires_at = now() - interval '1 minute' WHERE id = %s",
           old)
    quiet, busy = (db.new_chat(n, db.shop()) for n in (71, 72))
    db.run("UPDATE cited.conversations SET created_at = now() - interval '31 days' "
           "WHERE id = ANY(%s::uuid[])", [quiet, busy])
    db.add_message(busy, "customer", "still here")
    db.run("INSERT INTO cited.usage VALUES ('old', now() - interval '3 days', 1)")
    r = v.post("/upkeep", headers={"Authorization": "Bearer cron"})
    assert r.status_code == 200 and r.json()["deleted"] >= 1
    left = {str(r["id"]) for r in db.all("SELECT id FROM cited.conversations")}
    assert busy in left and quiet not in left
    assert not db.one("SELECT 1 FROM cited.usage WHERE key = 'old'")
    db.run("DELETE FROM cited.conversations WHERE id = %s", busy)


def test_the_live_service_refuses_to_start_unprotected(monkeypatch):
    for n in ("SITE_SECRET", "TURNSTILE_SECRET_KEY", "CRON_SECRET", "CLOUDFLARE_AI_TOKEN",
              "VERCEL"):
        monkeypatch.delenv(n, raising=False)
    guard.check_settings()
    monkeypatch.setenv("VERCEL", "1")
    with pytest.raises(RuntimeError, match="SITE_SECRET, TURNSTILE.*CRON.*AI_TOKEN"):
        guard.check_settings()


def test_a_limit_is_a_429_not_a_crash():
    assert str(LimitReached("x", 5)) == "x" and guard.wait(61) == "2 minutes"
    assert guard.wait(5) == "1 minute" and guard.wait(9 * 3600) == "9 hours"


def test_custom_questions(web, bot, ask_model, db):
    bot.prepared = {"can i return opened headphones": "Can I return opened headphones?"}
    v = web(replace(ROOMY, custom_visitor=3, prepared_network=2))
    me = str(uuid4())

    def start():
        return v.post("/sandboxes").json()["conversation_id"]

    def ask(text, who=me):
        r = v.post(f"/conversations/{conv}/messages", json={"text": text, "visitor": who})
        assert r.status_code == 200
        return r.json()["kind"], r.json()["custom_left"]
    conv = start()
    # Orders, small talk and prepared questions are free
    assert ask("Where's my order #1042?") == ("question", 3)
    assert ask("sam@example.com") == ("order", 3)
    assert ask("thanks") == ("chat", 3)
    # One that nothing matches isn't: an AI looks for it in other words
    assert ask("Who won the cup?") == ("not_sure", 2)
    assert ask("can I return OPENED headphones") == ("answer", 2)
    assert "Question: Can I return opened headphones?" in ask_model.seen[-1]
    # An outage or a crash gives the question back
    ask_model.answer = httpx.ConnectError("down")
    assert ask("Can I wash the filter?") == ("unavailable", 2)
    ask_model.answer = RuntimeError("bug")
    with pytest.raises(RuntimeError):
        ask("Can I wash the filter?")
    ask_model.answer = "Yes [1]."
    assert ask("Can I wash the filter?") == ("answer", 1)
    conv = start()  # starting over doesn't reset the count
    assert ask("Are the headphones under warranty?") == ("answer", 0)
    asked = len(ask_model.seen)
    assert ask("Is the filter under warranty?") == ("used_up", 0) and len(ask_model.seen) == asked
    assert ask("Can I return opened headphones?") == ("answer", 0)
    assert ask("Can I return opened headphones?") == ("used_up", 0)  # the prepared ones' own limit
    assert ask("Where's my order #1042?") == ("question", 0)
    assert ask("Can I wash the filter?", str(uuid4())) == ("answer", 2)  # another browser


def test_a_network_has_a_limit_for_custom_questions(db):
    g = Guard(db, replace(ROOMY, custom_visitor=3, custom_network=4))
    net = next(names)
    assert Guard(db).limits.custom_visitor == 3 and Guard(db).limits.custom_network == 10

    def take(_):
        try:
            return g.allowance(next(names), net).take(False)
        except guard.UsedUp as e:
            return str(e)
    with ThreadPoolExecutor(8) as ex:
        said = list(ex.map(take, range(20)))
    assert said.count(None) == 4 and all("Your network" in s for s in said if s)
    fresh = g.allowance(next(names), net)
    assert fresh.left() == 0
    with pytest.raises(guard.UsedUp):
        fresh.take(False)
    fresh.give_back()  # nothing was taken, so nothing comes back
    assert fresh.left() == 0 and g.allowance(next(names)).left() == 3
    assert fresh._custom[0][0] not in {r["key"] for r in db.all("SELECT key FROM cited.usage")}


def test_a_question_goes_back_to_the_day_it_came_from(db):
    a = Guard(db, replace(ROOMY, custom_visitor=2)).allowance(next(names))
    a.take(False)
    key = a._custom[0][0]
    db.run("UPDATE cited.usage SET starts_at = starts_at - interval '1 day' WHERE key = %s", key)
    a._taken = [key], a._taken[1] - timedelta(days=1)  # midnight passed while the AI was writing
    db.take([(key, 2)])
    a.give_back()
    assert [r["used"] for r in db.all("SELECT used FROM cited.usage WHERE key = %s "
                                      "ORDER BY starts_at", key)] == [0, 1]


def test_a_utc_day_follows_cloudflare(db):
    assert db.spend("cf", "utc day", 1) == 0 and db.used("cf", "utc day") == 1
    left = db.spend("cf", "utc day", 1)
    row = db.one("""SELECT starts_at = date_trunc('day', now() AT TIME ZONE 'UTC')
        AT TIME ZONE 'UTC' AS midnight, extract(epoch FROM starts_at + interval '1 day' - now())
        AS left FROM cited.usage WHERE key = 'cf'""")
    assert row["midnight"] and abs(left - float(row["left"])) < 5


def test_a_minute_is_a_minute(db):
    assert db.spend("m", "minute", 1) == 0 and 0 < db.spend("m", "minute", 1) <= 60
