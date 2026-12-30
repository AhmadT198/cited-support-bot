"""One message in, one reply out. The web page and Telegram both use this.

Order questions are handled by code, not by the model: the model never sees an order or an
email address, so nobody can talk it into revealing one.
"""

import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from cited_engine import Engine, Prompt
from cited_engine.citations import renumber
from cited_engine.engine import Embedder
from cited_engine.llm import LIVE_MODELS, Model, ask_live
from cited_engine.llm import Reply as Draft

from bot.db import EMAIL, Database, WorkspaceStore
from bot.guard import Allowance, UsedUp
from bot.numbers import Checked
from bot.saved import MARK, Store, fingerprint
from bot.vectors import SearchDown, SearchUsedUp

log = logging.getLogger("bot")
Kind = Literal["answer", "not_sure", "order", "question", "chat", "unavailable", "used_up"]
MAX_QUESTION = 500

NUMBER = re.compile(r"#\s?(\d{3,8})\b|\border\s*(?:number|no\.?|nr\.?)?\s*:?\s*#?\s*(\d{3,8})\b",
                    re.I)
BARE_NUMBER = re.compile(r"\s*(?:it'?s\s+)?#?\s?(\d{3,8})[\s.]*", re.I)
WHERE = re.compile(r"\b(where|track\w*|status|arriv\w*|shipped|dispatched|on its way|"
                   r"on the way|when)\b", re.I)
PARCEL = re.compile(r"\b(order|parcel|package|delivery|shipment)\b", re.I)
MINE = re.compile(r"\bmy\b", re.I)
# "Where is my refund for order #1042?" is about the policy, not about where the parcel is.
POLICY = re.compile(r"\b(return\w*|refund\w*|exchang\w*|cancel\w*|chang\w*|damaged?|broken|"
                    r"wrong|lost|address)\b", re.I)
PERSON = re.compile(r"\b(talk|speak|chat|connect\w*|contact)\b.*\b(human|person|agent|"
                    r"someone|representative|staff|support)\b", re.I)
HELLO = re.compile(r"\W*(hi|hello|hey|good (morning|afternoon|evening))( there)?\W*", re.I)
THANKS = re.compile(r"\W*(thanks?|thank you|cheers|great|ok(ay)?|perfect)( (so|very) much| a lot)?"
                    r"\W*", re.I)

ASK_NUMBER = "Sure. What is your order number? You'll find it in your confirmation email."
ASK_EMAIL = "Which email address did you use for order #{}? I need it to check that it's yours."
NO_ORDER = ("I can't find an order with that number and email address. Please check both, or I "
            "can pass this to a person.")
NOT_SURE = " Want me to pass this to a person?"
DOWN = "I can't answer right now because the AI service isn't responding. Please try again in a " \
       "minute, or I can pass this to a person."
SPENT = "Today's free AI budget for this demo is used up. Order questions still work, or I can " \
        "pass this to a person."
SEARCH_SPENT = "Today's free search budget for this demo is used up. The suggested questions and " \
               "order lookups still work, or I can pass this to a person."
PERSON_OFFER = "Of course. I can pass this conversation to a person."
HI = "Hi! Ask me about returns, delivery, warranty, the robot vacuum or coffee machines."
WELCOME = "You're welcome. Is there anything else?"

# "Our documents do not cover whether we match prices [1][2]." A don't-know, even with sources.
GAP = re.compile(
    r"[^.!?\n]*\bdocuments?(?: provided| available)? (?:do(?:es)?|did) ?(?:not|n['’]t) "
    r"(?:\w+ )?(?:cover|mention|say|state|include|contain|provide|specify|explain|address)\b"
    r"[^.!?\n]*(?:[.!?]|$)(?:\s*\[\d+\])*", re.I | re.M)
# "... do not cover other methods": nobody asked, so the customer doesn't need to read it
# "... do not cover whether the seal has been broken": only the customer can know that
UNASKED = re.compile(r"\b(other|others|else|additional|further|exceptions?)\b"
                     r"|\bwhether (?:the|your|you)\b.*\b(?:has|have) been\b", re.I)


def review(text: str) -> tuple[str, bool]:
    """Clean up what the model says about gaps. Returns (text, is part of the answer missing)."""
    missing = False

    def judge(m: re.Match) -> str:
        nonlocal missing
        if UNASKED.search(m[0]):
            return ""
        missing = True
        return m[0]
    text = GAP.sub(judge, text)
    text = re.sub(r"^(?:Based on|According to) our documents, (\w)", lambda m: m[1].upper(), text)
    return re.sub(r"\n{3,}", "\n\n", text).strip(), missing


@dataclass(frozen=True)
class Reply:
    kind: Kind
    text: str
    citations: Sequence[dict] = ()
    order: dict | None = None
    offer_person: bool = False
    retry: bool = False  # asking again soon could help
    log: dict = field(default_factory=dict)  # saved, never sent to the visitor


def plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


class Counted:
    """All the models as one. Takes a question from the allowance just before asking them. A saved
    answer costs nothing, so it takes none."""
    name, timeout_s = "all models", 28.0

    def __init__(self, models: Sequence[Model], allowance: Allowance, prepared: bool,
                 saved: Mapping[str, Draft] | Store):
        self.models, self.allowance, self.prepared = models, allowance, prepared
        self.saved = saved

    def ask(self, system: str, user: str, timeout_s: float) -> Draft:
        if draft := self.saved.get(fingerprint(system, user)):
            return draft
        self.allowance.take(self.prepared)
        return ask_live(self.models, system, user, timeout_s)


class Given:
    """Stands in for a model whose answer is already here."""
    name, timeout_s = "given", 1.0

    def __init__(self, draft: Draft):
        self.draft = draft

    def ask(self, system: str, user: str, timeout_s: float) -> Draft:
        return self.draft


def is_about_a_parcel(text: str) -> bool:
    if POLICY.search(text):
        return False
    number = NUMBER.search(text)
    if number and not re.sub(r"[\W\d_]|order|number|no|my|is|it|s", "", text, flags=re.I):
        return True  # nothing but an order number
    return bool(WHERE.search(text) and (number or PARCEL.search(text) and MINE.search(text)))


class Bot:
    def __init__(self, db: Database, embedder: Embedder, prompt: Prompt,
                 models: Sequence[Model] = LIVE_MODELS, min_score: float = 0.60,
                 prepared: Sequence[str] = (),
                 saved: Mapping[str, Draft] | Store | None = None):
        self.db, self.embedder, self.prompt = db, embedder, prompt
        self.models, self.min_score = tuple(Checked(m) for m in models), min_score
        self.prepared, self.saved = {plain(q): q for q in prepared}, saved or {}

    def engine(self, workspace_id: str, models: Sequence[Model] | None = None) -> Engine:
        return Engine(self.embedder, WorkspaceStore(self.db, workspace_id), self.prompt,
                      models or self.models, self.min_score)

    def reply(self, conversation_id: str, text: str, allowance: Allowance | None = None) -> dict:
        """Without an allowance nothing is counted and no saved answer is used: for scripts and
        tests, never for visitors."""
        conv = self.db.conversation(conversation_id)
        text = " ".join(text.split())[:MAX_QUESTION]
        self.db.add_message(conversation_id, "customer", text)
        r = (self._order(conv, text) or self._small_talk(text)
             or self._counted(conv, text, allowance))
        message_id = self.db.add_message(conversation_id, "bot", r.text, kind=r.kind,
                                         citations=r.citations, **r.log)
        return {"id": message_id, "kind": r.kind, "text": r.text, "citations": list(r.citations),
                # The bot's own "I couldn't find this" is not something a model wrote
                "saved": r.kind == "answer" and (r.log.get("model") or "").startswith(MARK),
                "order": r.order, "offer_person": r.offer_person, "retry": r.retry,
                "custom_left": allowance.left() if allowance else None}

    def with_draft(self, workspace_id: str, text: str, draft: Draft) -> Reply:
        """What the visitor would see if a model had written `draft`, after every check."""
        return self._answer({"workspace_id": workspace_id}, text, [Given(draft)])

    def _order(self, conv: dict, text: str) -> Reply | None:
        email = EMAIL.search(text)
        # Digits inside the email address are not an order number
        rest = EMAIL.sub(" ", text)
        found = NUMBER.search(rest)
        number = next((g for g in found.groups() if g), None) if found else None
        waiting = conv["waiting_for"]
        if waiting and (bare := BARE_NUMBER.fullmatch(rest)):
            number = bare[1]
        continues = waiting and (email or number and not POLICY.search(rest))
        if not continues and not is_about_a_parcel(rest):
            if waiting:  # they moved on to something else
                self.db.wait_for(conv["id"], None)
            return None
        number = number or (conv["order_no"] if waiting else None)
        if not number:
            self.db.wait_for(conv["id"], "order_no")
            return Reply("question", ASK_NUMBER)
        if not email:
            # Asked for every number, real or not, so the question gives nothing away
            self.db.wait_for(conv["id"], "email", number)
            return Reply("question", ASK_EMAIL.format(number))
        order = self.db.find_order(conv["id"], number, email[0])
        if not order:
            self.db.wait_for(conv["id"], "email", number)
            return Reply("question", NO_ORDER, offer_person=True)
        self.db.wait_for(conv["id"], None)
        return Reply("order", f"Order #{order['order_no']}: {order['status']}. "
                              f"{order['expected']}.", order=order)

    def _small_talk(self, text: str) -> Reply | None:
        if PERSON.search(text) and len(text) < 120:
            return Reply("chat", PERSON_OFFER, offer_person=True)
        if HELLO.fullmatch(text):
            return Reply("chat", HI)
        return Reply("chat", WELCOME) if THANKS.fullmatch(text) else None

    def _counted(self, conv: dict, text: str, allowance: Allowance | None) -> Reply:
        # Decided here, from the text: the browser can't claim that a question is a prepared one
        prepared = self.prepared.get(plain(text))
        text = prepared or text
        if not allowance:
            return self._answer(conv, text)
        try:
            r = self._answer(conv, text, [Counted(self.models, allowance, bool(prepared),
                                                 self.saved)])
        except UsedUp as e:
            return Reply("used_up", str(e))
        except Exception:
            allowance.give_back()
            raise
        if r.kind == "unavailable":  # no fault of theirs
            allowance.give_back()
        return r

    def _answer(self, conv: dict, text: str, models: Sequence[Model] | None = None) -> Reply:
        # An email address typed into a question has no business at an AI provider
        try:
            a = self.engine(conv["workspace_id"], models).answer(
                EMAIL.sub("(email address)", text))
        except SearchDown as e:
            log.error("search is down: %s", e or type(e).__name__)
            spent = isinstance(e, SearchUsedUp)
            return Reply("unavailable", SEARCH_SPENT if spent else DOWN, offer_person=True,
                         retry=not spent, log={"reason": "unavailable"})
        notes = {"reason": a.reason, "draft": a.draft or None, "model": a.model,
                 "confidence": a.confidence}
        if a.reason == "unavailable":
            spent = all(getattr(m, "used_up", bool)() for m in self.models)
            return Reply("unavailable", SPENT if spent else DOWN, offer_person=True,
                         retry=not spent, log=notes)
        if a.handoff:
            return Reply("not_sure", a.text + NOT_SURE, offer_person=True, log=notes)
        answer, missing = review(a.text)
        if not renumber(GAP.sub("", answer))[1]:  # nothing with a source is left
            notes |= {"reason": "uncited", "draft": a.text}
            return Reply("not_sure", self.prompt.refusal + NOT_SURE, offer_person=True, log=notes)
        answer, used = renumber(answer)
        cites = [{"number": i, "document_id": p.document_id, "title": p.title,
                  "version": p.version, "heading": p.heading, "page": p.page,
                  "last_page": p.last_page, "passage_id": p.id, "text": p.text}
                 for i, p in enumerate((a.citations[n - 1].passage for n in used), 1)]
        return Reply("answer", answer, cites, offer_person=missing, log=notes)
