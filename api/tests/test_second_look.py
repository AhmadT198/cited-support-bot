"""The second look: other words, then the whole document. The stand-in for the AI answers each of
the three steps in its own way."""

import re
from dataclasses import replace
from uuid import uuid4

import httpx
import pytest
from cited_engine import Block
from cited_engine.llm import Model

from bot import chat, demo, library
from bot.chat import Bot
from bot.guard import Allowance, Limits
from bot.parsing import Parsed
from bot.second_look import REWORD, language, late_no, merge, queries
from bot.vectors import SearchDown

GAP = "Our documents don't cover this."
QUESTION = "What do I do with the filter?"


@pytest.fixture
def manual(db, bot, sandbox):
    """Ten sections about a filter, which the first search finds, and one that it can't find."""
    blocks = [Block(f"The filter, part {i}.", f"Filter {i}", i) for i in range(1, 11)]
    library.add(db, bot.embedder, sandbox, Parsed("Lamp Manual", 12, [
        *blocks, Block("Squeeze the blue tab.", "Opening the lid", 12)]), "lamp.pdf")


class Steps:
    """Says something else at each step, and remembers which steps there were."""

    def __init__(self, first=GAP, words="blue tab", second=GAP, whole=GAP):
        self.say = {"first": first, "words": words, "second": second, "whole": whole}
        self.took = []

    def __call__(self, system, user):
        step = ("words" if system == REWORD else "whole" if "[11] " in user and "[12] " not in user
                and "[10] Lamp Manual\nFilter 10" in user else
                "second" if "first" in self.took else "first")
        self.took.append(step)
        text = self.say[step]
        return text(user) if callable(text) else text


def number_of(words):
    """Cites the passage that holds these words."""
    def answer(user):
        n = next(m[1] for m in re.finditer(r"^\[(\d+)\] (.*?)(?=\n\n\[|\n\nQuestion)", user,
                                           re.M | re.S) if words in m[2])
        return f"Squeeze the tab [{n}]."
    return answer


@pytest.fixture
def ask(bot, db, sandbox, ask_model, request):
    if "two_languages" not in request.fixturenames:
        request.getfixturevalue("manual")

    def go(steps, text=QUESTION, allowance=None, who=bot):
        ask_model.answer = steps
        r = who.reply(db.new_conversation(sandbox, "web"), text, allowance)
        return r, steps.took
    return go


def test_a_good_first_answer_needs_no_second_look(ask):
    r, took = ask(Steps(first="Clean it [1]."))
    assert r["kind"] == "answer" and took == ["first"]


def test_other_words_find_what_the_first_search_missed(ask):
    r, took = ask(Steps(words="1. battery life\n2. warranty", second="It has a battery [2]."))
    assert r["kind"] == "answer" and took == ["first", "words", "second"]
    assert len(r["citations"]) == 1


def test_the_whole_document_is_read_last_and_cited_correctly(ask):
    r, took = ask(Steps(whole=number_of("blue tab")))
    assert r["kind"] == "answer" and took[-1] == "whole"
    c = r["citations"][0]
    assert (c["title"], c["heading"], c["page"]) == ("Lamp Manual", "Opening the lid", 12)
    assert r["text"] == "Squeeze the tab [1]."


def test_every_later_answer_passes_the_same_checks(ask):
    for bad in ("Our documents don't cover the step in section 3.3 [1].", "Squeeze the tab.",
                "Squeeze the tab [99].", GAP + " [1]",
                "5 days is over the 7 day limit [1].",
                "You can read about it in [1], [2], and [3]."):
        r, took = ask(Steps(words="battery", second=bad, whole=bad))
        assert r["kind"] == "not_sure" and "couldn't find" in r["text"], bad
        assert took[-1] == "whole"


def test_still_nothing_is_a_gap_as_before(ask, db, sandbox):
    r, _ = ask(Steps())
    assert (r["kind"], r["offer_person"], r["citations"]) == ("not_sure", True, [])
    assert [g["question"] for g in db.gaps(sandbox)] == [QUESTION]


def test_a_second_look_that_fails_changes_nothing(ask, bot, monkeypatch, db, sandbox):
    down = httpx.ConnectError("down")
    for steps in (Steps(words=down), Steps(words="battery", second=down, whole=down)):
        assert ask(steps)[0]["kind"] == "not_sure"
    monkeypatch.setattr(bot.embedder.__class__, "questions",
                        lambda *a: (_ for _ in ()).throw(SearchDown("down")))
    assert ask(Steps())[0]["kind"] == "not_sure"
    assert db.gaps(sandbox)[0]["times"] == 3


def test_an_outage_at_the_first_look_gets_no_second(ask):
    r, took = ask(Steps(first=httpx.ConnectError("down")))
    assert r["kind"] == "unavailable" and took == ["first"]


def test_all_looks_together_cost_one_question(ask, db):
    a = Allowance(db, replace(Limits(), custom_visitor=3), str(uuid4()), None)
    r, took = ask(Steps(), allowance=a)
    assert len(took) >= 3 and r["custom_left"] == 2


def test_without_questions_left_an_unmatched_one_gets_the_usual_reply(ask, db):
    a = Allowance(db, replace(Limits(), custom_visitor=0), str(uuid4()), None)
    r, took = ask(Steps(), "Do you sell kayaks?", a)
    assert r["kind"] == "not_sure" and not took


def test_a_question_that_no_ai_could_look_at_is_given_back(ask, db):
    a = Allowance(db, Limits(), str(uuid4()), None)
    r, _ = ask(Steps(words=httpx.ConnectError("down")), "Do you sell kayaks?", a)
    assert r["kind"] == "not_sure" and r["custom_left"] == 3


def test_a_question_about_something_else_stops_after_the_search(ask):
    r, took = ask(Steps(words="canoes\npaddles"), "Do you sell kayaks?")
    assert r["kind"] == "not_sure" and took == ["words"]


def test_prepared_questions_get_one_look(ask, db, ask_model, bot):
    prepared = Bot(db, bot.embedder, demo.PROMPT, [m.model for m in bot.models], 0.3, [QUESTION])
    r, took = ask(Steps(), allowance=Allowance(db, Limits(), str(uuid4()), None), who=prepared)
    assert r["kind"] == "not_sure" and took == ["first"]


def test_only_the_first_model_reads_a_whole_document(ask, db, bot, ask_model, monkeypatch):
    names = []
    real = ask_model.__class__.__call__

    def call(self, system, user, cfg):
        names.append(cfg["model"])
        if cfg["model"] == "best":
            raise httpx.ConnectError("down")
        return real(self, system, user, cfg)
    monkeypatch.setattr(ask_model.__class__, "__call__", call)
    two = Bot(db, bot.embedder, demo.PROMPT, (Model("fake", "best", 5), Model("fake", "small", 5)),
              min_score=0.3)
    r, took = ask(Steps(whole=number_of("blue tab")), who=two)
    assert r["kind"] == "not_sure" and "whole" not in took and names[-1] == "best"


def test_a_very_long_document_is_not_read_whole(ask, monkeypatch):
    monkeypatch.setattr(chat, "MAX_DOCUMENT", 100)
    assert "whole" not in ask(Steps(whole=number_of("blue tab")))[1]


def test_it_stops_when_the_time_is_up(ask, db, bot):
    hurried = Bot(db, bot.embedder, demo.PROMPT, [m.model for m in bot.models], 0.3, seconds=1.2)
    hurried.embedder = bot.embedder
    steps = Steps()

    def slow(system, user):
        import time
        time.sleep(0.3)
        return Steps.__call__(steps, system, user)
    slow.took = steps.took
    r, took = ask(slow, who=hurried)
    assert r["kind"] == "not_sure" and took == ["first"]


def test_an_email_address_is_hidden_at_every_step(ask, ask_model):
    ask(Steps(), "Is sam@example.com the one with the filter?")
    assert len(ask_model.seen) >= 3 and not any("sam@" in s for s in ask_model.seen)


def test_the_models_searches_are_cleaned_up():
    assert queries('1. "blue tab"\n- lid\n\nQ?\n* lid\n4. more', "q?") == [
        "blue tab", "lid", "more"]
    assert queries("x" * 900, "q") == ["x" * 200] and queries("...", "q") == []


def test_searches_take_turns():
    from cited_engine import Passage

    def p(i):
        return Passage(i, "d", "t", "c", "c")
    assert [x.id for x in merge([[p(1), p(2), p(3)], [p(2), p(4)], []], 4)] == [1, 2, 4, 3]


def test_pages_are_told_only_when_asked_for(ask, ask_model):
    ask(Steps(first="Clean it [1]."))
    assert "(page " not in ask_model.seen[-1]
    r, _ = ask(Steps(first="That is on page 1 of the PDF [1]."), "On what page is the filter?")
    assert "[1] (page " in ask_model.seen[-1] and r["kind"] == "answer"
    assert "(page" not in r["citations"][0]["text"]


def test_a_late_no_goes_to_a_person(ask):
    no = "No, it can't be washed, because it must stay dry [1]."
    r, took = ask(Steps(words="battery", second=no, whole=no))
    assert r["kind"] == "not_sure" and took[-1] == "whole"
    assert ask(Steps(first=no))[0]["kind"] == "answer"  # the first look may say no
    assert ask(Steps(words="battery", second="No. 5 is the filter [1]."))[0]["kind"] == "answer"


@pytest.fixture
def two_languages(db, bot, sandbox):
    """The same list twice. The other words below find only the Spanish one."""
    library.add(db, bot.embedder, sandbox, Parsed("Saw Manual", 3, [
        *[Block(f"The filter of the saw, part {i}.", f"Saw {i}", 1) for i in range(1, 12)],
        Block("This is the list of the parts: main handle", "Parts", 2),
        Block("Esta es la lista de las partes (battery): agarradera principal", "Partes", 3),
    ]), "saw.pdf")


def handle(words, text):
    """Cites the passage that holds these words, if it is there."""
    def answer(user):
        n = next((m[1] for m in re.finditer(r"^\[(\d+)\] (.*?)(?=\n\n\[|\n\nQuestion)", user,
                                            re.M | re.S) if words in m[2]), None)
        return f"{text} [{n}]." if n else GAP
    return answer


def in_order(*answers):
    """One answer a step: the first look, the other words, what those find, the whole document."""
    left = list(answers)

    def go(system, user):
        a = left.pop(0)
        return a(user) if callable(a) else a
    go.took = left
    return go


SPANISH = handle("agarradera", "It is the agarradera principal")


def test_an_answer_from_another_language_makes_it_read_on(ask, two_languages):
    r, left = ask(in_order(GAP, "battery", SPANISH,
                           handle("main handle", "It is the main handle")),
                  "What is the handle of the saw filter?")
    assert r["text"] == "It is the main handle [1]." and not left
    assert r["citations"][0]["page"] == 2


def test_that_answer_is_kept_when_reading_on_finds_nothing(ask, two_languages):
    for last in (GAP, httpx.ConnectError("down"), "No, it isn't [1]."):
        r, left = ask(in_order(GAP, "battery", SPANISH, last, last),
                      "What is the handle of the saw filter?")
        assert "agarradera" in r["text"] and r["kind"] == "answer", last


def test_languages():
    assert language("What is part number 2 on the saw diagram (Fig. A)?") == "en"
    assert language("2 Agarradera principal del ángulo de bisel\n3 Bloqueador de la hoja") == "es"
    assert language("2 Poignée principale\n3 Verrouillage\n11 Levier du protège-lame") == "fr"
    assert language("Wie lange habe ich Zeit, um die Kopfhörer zurückzugeben?") == "de"
    for unsure in ("", "1 Trigger switch\n2 Main handle", "18 °C - 38 °C"):
        assert language(unsure) is None


def test_a_late_no_in_any_wording():
    mop = "Can the robot vacuum mop the floor?"
    for no in ("No, it can't [1].", "The robot vacuum cannot mop the floor [1].",
               "It does not mop [1].", "It doesn't mop [1].", "You should never use it wet [1].",
               "The robot vacuum is for dry floors [1]. It is not a mop [1]."):
        assert late_no(mop, no), no
        assert late_no("I have a wet floor. Can it mop?", no), no
    assert late_no("Kann er wischen?", "Nein, er kann nicht wischen [1].")
    assert not late_no(mop, "Yes, but never on wet floors [1].")
    assert not late_no(mop, "It mops with the No. 5 pad [1].")
    # Not a yes/no question, so "not" is part of the answer
    assert not late_no("What is the main safety concern about outlets?",
                       "Do not use damaged or corroded outlets [1].")
    assert not late_no("What is part 2?", "Non-slip foot [1].")
