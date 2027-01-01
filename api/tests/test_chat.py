import httpx
import pytest

from bot.chat import ASK_NUMBER, NO_ORDER, is_about_a_parcel, review


@pytest.fixture
def talk(bot, db, sandbox):
    conv = db.new_conversation(sandbox, "web")

    def say(text):
        return bot.reply(conv, text)
    say.conversation = conv
    return say


def test_an_answer_carries_its_source(talk, ask_model):
    ask_model.answer = "Within 14 days [1]."
    r = talk("Can I return opened headphones?")
    c = r["citations"][0]
    assert r["kind"] == "answer" and not r["offer_person"]
    assert (c["title"], c["version"], c["heading"], c["page"]) == (
        "Returns Policy", 2, "3. Opened items", 2)
    assert "within 14 days" in c["text"]


def test_an_order_is_shown_only_after_the_right_email(talk, ask_model):
    r = talk("Where's my order #1042?")
    assert r["kind"] == "question" and "#1042" in r["text"] and r["order"] is None
    r = talk("sam@example.com")
    assert r["kind"] == "order" and r["order"]["status"] == "Out for delivery"
    assert "email" not in r["order"] and not ask_model.seen  # the model saw none of it


def test_a_wrong_email_and_an_unknown_order_get_the_same_replies(bot, db, sandbox):
    def replies(number, email):
        conv = db.new_conversation(sandbox, "web")
        a, b = bot.reply(conv, f"Where is order #{number}?"), bot.reply(conv, email)
        for r in (a, b):
            r.pop("id")
            r["text"] = r["text"].replace(number, "N")
        return a, b
    wrong, unknown = replies("1042", "eve@example.com"), replies("9999", "eve@example.com")
    assert wrong == unknown and wrong[1]["text"] == NO_ORDER


def test_guessing_emails_stops_working(talk):
    talk("Where's my order #1042?")
    for i in range(5):
        assert talk(f"guess{i}@example.com")["text"] == NO_ORDER
    assert talk("sam@example.com")["text"] == NO_ORDER


def test_order_questions_in_other_shapes(talk):
    assert talk("where is my parcel")["text"] == ASK_NUMBER
    assert "#1043" in talk("it's 1043")["text"]
    assert talk("my address is lee@example.com")["order"]["order_no"] == "1043"
    assert talk("status of order 1051, noor@example.com")["order"]["order_no"] == "1051"


def test_changing_the_subject_leaves_the_order(talk, ask_model):
    talk("Where's my order #1042?")
    ask_model.answer = "Cold water [1]."
    assert talk("How do I wash a filter?")["kind"] == "answer"
    assert talk("sam@example.com")["kind"] != "order"


@pytest.mark.parametrize(("text", "parcel"), [
    ("Where's my order #1042?", True), ("#1042", True), ("order 1042", True),
    ("track my parcel", True), ("When will my delivery arrive?", True),
    ("Where is my refund for order #1042?", False), ("Order #1042 arrived broken", False),
    ("When will my order leave if I change the address?", False),
    ("Where do you deliver?", False), ("Can I return an order?", False),
    ("How much is delivery?", False), ("The filter lasts 3000 hours", False)])
def test_which_questions_are_about_a_parcel(text, parcel):
    assert is_about_a_parcel(text) is parcel


def test_not_sure_offers_a_person_and_becomes_a_gap(talk, ask_model, db, sandbox):
    r = talk("Do you sell kayaks?")
    assert (r["kind"], r["offer_person"], r["citations"]) == ("not_sure", True, [])
    ask_model.answer = "Our documents do not cover whether we rent filters [1][2]."
    assert talk("Do you rent filters?")["kind"] == "not_sure"
    assert {g["question"] for g in db.gaps(sandbox)} == {"Do you sell kayaks?",
                                                         "Do you rent filters?"}


def test_an_outage_is_not_a_gap(talk, ask_model, db, sandbox):
    ask_model.answer = httpx.ConnectError("down")
    r = talk("How do I wash a filter?")
    assert r["kind"] == "unavailable" and "try again" in r["text"] and not db.gaps(sandbox)


def test_emails_are_masked_when_saved_and_never_sent_to_the_model(talk, ask_model, db):
    talk("Can sam@example.com return headphones?")
    assert "sam@" not in ask_model.seen[0]
    assert "s***@example.com" in db.transcript(talk.conversation)[0]["text"]


def test_small_talk_needs_no_model(talk, ask_model):
    assert talk("Hi!")["kind"] == talk("thank you")["kind"] == "chat"
    assert talk("can I talk to a human please")["offer_person"] and not ask_model.seen


@pytest.mark.parametrize(("answer", "text", "missing"), [
    ("Use soapy water [1]. Our documents do not cover other methods of leak testing.",
     "Use soapy water [1].", False),
    ("20 days is fine [1]. Our documents do not cover whether the seal has been broken or removed.",
     "20 days is fine [1].", False),
    ("Based on our documents, it uses gas [1]. Our documents do not cover petrol.",
     "It uses gas [1]. Our documents do not cover petrol.", True),
    ("Our documents say the warranty does not cover drops [1].",
     "Our documents say the warranty does not cover drops [1].", False),
    ("The warranty does not cover damage from dropping [1].",
     "The warranty does not cover damage from dropping [1].", False),
    ("Our documents don't cover the first step in section 3.3 [1].",
     "Our documents don't cover the first step in section 3.3 [1].", True),
    ("Our documents don't cover part 2 (Fig. A) [1].",
     "Our documents don't cover part 2 (Fig. A) [1].", True)])
def test_notes_about_gaps(answer, text, missing):
    assert review(answer) == (text, missing)
