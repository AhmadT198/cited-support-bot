"""One message in, one reply out. The web page and Telegram both use this.

Order questions are handled by code, not by the model: the model never sees an order or an
email address, so nobody can talk it into revealing one.
"""

import logging
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from cited_engine import Engine, ModelNotAllowed, Passage, Prompt
from cited_engine.citations import renumber
from cited_engine.engine import Embedder
from cited_engine.llm import LIVE_MODELS, Model, ModelsUnavailable, ask_live
from cited_engine.llm import Reply as Draft

from bot.db import EMAIL, Database, WorkspaceStore
from bot.guard import Allowance, UsedUp
from bot.numbers import Checked
from bot.saved import MARK, Store, fingerprint
from bot.second_look import (
    MAX_DOCUMENT,
    REWORD,
    RULE,
    language,
    late_no,
    merge,
    queries,
    reword_prompt,
)
from bot.vectors import SearchDown, SearchUsedUp

log = logging.getLogger("bot")
Kind = Literal["answer", "not_sure", "order", "question", "chat", "unavailable", "used_up"]
MAX_QUESTION = 500
FIRST_S = 28.0  # the longest wait for the first answer
ALL_S = 45.0  # with a second look. The website stops waiting after 60 s, Telegram's claim after 90
MORE_PASSAGES = 12  # for the second look; the first gets 8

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
IN_SENTENCE = r"(?:[^.!?\n]|\.(?=\d)|(?<=\b[Ff]ig)\.|(?<=\b[Nn]o)\.)*"  # "3.3", "Fig. A", "No. 5"
GAP = re.compile(
    IN_SENTENCE + r"\bdocuments?(?: provided| available)? (?:do(?:es)?|did) ?(?:not|n['’]t) "
    r"(?:\w+ )?(?:cover|mention|say|state|include|contain|provide|specify|explain|address)\b"
    + IN_SENTENCE + r"(?:[.!?]|$)(?:\s*\[\d+\])*", re.I | re.M)
# "... do not cover other methods": nobody asked, so the customer doesn't need to read it
# "... do not cover whether the seal has been broken": only the customer can know that
UNASKED = re.compile(r"\b(other|others|else|additional|further|exceptions?)\b"
                     r"|\bwhether (?:the|your|you)\b.*\b(?:has|have) been\b", re.I)

# "On what page is ...?" Only then is the AI told the pages, so other prompts stay the same
PAGE = re.compile(r"\b(?:what|which) pages?\b|\bpage numbers?\b", re.I)
PAGE_RULE = ("The customer asks for a page. Each passage starts with its page in the PDF file. "
             "Name the page where the topic is explained, as a number, like: That is on page 12 of "
             "the PDF [3]. If a passage has no page, say under which heading it is.")
# "See [1], [2], and [3]": source numbers in place of the answer itself
ONLY_SOURCES = re.compile(r"\b(?:in|on|at|see|from|pages?)\s+\[\d+\],\s*(?:and\s+)?\[\d+\]", re.I)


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
    """All the models as one, for one question. Takes it from the allowance just before the first
    of them is asked, and only once, however often they are asked. A saved answer costs nothing, so
    it takes none."""
    name, timeout_s = "all models", FIRST_S

    def __init__(self, models: Sequence[Model], seconds: float, allowance: Allowance | None = None,
                 prepared: bool = False, saved: Mapping[str, Draft] | Store | None = None):
        self.models, self.allowance, self.prepared = models, allowance, prepared
        self.saved, self.end = saved or {}, time.monotonic() + seconds
        self.taken = self.answered = False

    def ask(self, system: str, user: str, timeout_s: float,
            models: Sequence[Model] | None = None) -> Draft:
        if draft := self.saved.get(fingerprint(system, user)):
            return draft
        if self.allowance and not self.taken:
            self.allowance.take(self.prepared)
            self.taken = True
        draft = ask_live(models or self.models, system, user,
                         min(timeout_s, self.end - time.monotonic()))
        self.answered = True
        return draft


class FirstOnly:
    """Only the best model of a Counted: the others are too slow or too small for a whole manual."""
    name, timeout_s = "first model", FIRST_S

    def __init__(self, models: Counted):
        self.all = models

    def ask(self, system: str, user: str, timeout_s: float) -> Draft:
        return self.all.ask(system, user, timeout_s, self.all.models[:1])


class Given:
    """Stands in for a model whose answer is already here."""
    name, timeout_s = "given", 1.0

    def __init__(self, draft: Draft):
        self.draft = draft

    def ask(self, system: str, user: str, timeout_s: float) -> Draft:
        return self.draft


class Chosen:
    """Stands in for the search when the passages are already picked."""

    def __init__(self, passages: Sequence[Passage]):
        self.passages = list(passages)

    def question(self, text: str) -> list[float]:
        return []

    def search(self, vector: list[float], n: int) -> list[Passage]:
        return self.passages[:n]


class WithPages:
    """A store whose passages start with their page. Only what the model reads changes."""

    def __init__(self, store):
        self.store = store

    def search(self, vector: list[float], n: int) -> list[Passage]:
        return [replace(p, content=f"(page {p.page})\n{p.content}") if p.page else p
                for p in self.store.search(vector, n)]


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
                 saved: Mapping[str, Draft] | Store | None = None, seconds: float = ALL_S):
        """`seconds` is for one question with its second look. Scripts that wait for a busy model
        give it more."""
        self.seconds = seconds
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
        """What the visitor would see if a model had written `draft`, after every check. There is no
        second look: the draft belongs to the passages of the first one."""
        return self._first(workspace_id, text, [Given(draft)])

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
            return self._answer(conv, text, Counted(self.models, self.seconds))
        models = Counted(self.models, self.seconds, allowance, bool(prepared), self.saved)
        try:
            # A prepared question whose answer isn't there is part of the demo, so once is enough
            r = self._answer(conv, text, models, again=not prepared)
        except UsedUp as e:
            return Reply("used_up", str(e))
        except Exception:
            allowance.give_back()
            raise
        if r.kind == "unavailable" or not models.answered:  # no fault of theirs
            allowance.give_back()
        return r

    def _answer(self, conv: dict, text: str, models: Counted, again: bool = True) -> Reply:
        first = self._first(conv["workspace_id"], text, [models])
        if first.kind != "not_sure" or not again:
            return first
        try:
            better = self._second(conv["workspace_id"], text, models)
        except (SearchDown, UsedUp, ModelsUnavailable, ModelNotAllowed) as e:
            log.warning("no second look: %s", e or type(e).__name__)
            better = None
        return better or first

    def _first(self, workspace_id: str, text: str, models: Sequence[Model]) -> Reply:
        return self._checked(self.engine(workspace_id, models), text)

    def _second(self, workspace_id: str, text: str, models: Counted) -> Reply | None:
        """Search in other words, then read the whole document that fits best. See second_look.py.
        Returns an answer that passed every check, or nothing."""
        store, question = WorkspaceStore(self.db, workspace_id), EMAIL.sub("(email address)", text)
        titles = [d["title"] for d in self.db.documents(workspace_id)]
        draft = models.ask(REWORD, reword_prompt(question, titles), FIRST_S)
        vectors = self.embedder.questions([question, *queries(draft.text, question)])
        found = [store.search(v, self.engine(workspace_id).n_passages) for v in vectors]
        best = max((p for some in found for p in some), key=lambda p: p.score, default=None)
        if not best or best.score < self.min_score:
            return None
        passages, document = merge(found, MORE_PASSAGES), store.whole(best.document_id)
        kept = None
        if {p.id for p in passages} - {p.id for p in found[0]}:
            r = self._checked(self._reading(passages, [models]), text)
            if r.kind == "answer" and not late_no(text, r.text):
                log.info("answered by searching in other words")
                kept = r
                # The search may find the Spanish parts list and miss the English one
                asked, cited = language(text), language(" ".join(c["text"] for c in r.citations))
                if (not asked or cited in (None, asked)
                        or asked not in {language(p.content) for p in document}):
                    return r
        if sum(len(p.content) for p in document) > MAX_DOCUMENT:
            return kept
        try:
            r = self._checked(self._reading(document, [FirstOnly(models)]), text)
        except (SearchDown, UsedUp, ModelsUnavailable, ModelNotAllowed):
            if kept:
                return kept
            raise
        if r.kind != "answer" or late_no(text, r.text):
            return kept
        log.info("answered by reading the whole document")
        return r

    def _reading(self, passages: Sequence[Passage], models: Sequence[Model]) -> Engine:
        chosen = Chosen(passages)
        prompt = replace(self.prompt, rules=(*self.prompt.rules, RULE))
        return Engine(chosen, chosen, prompt, models, min_score=-1,
                      n_passages=len(chosen.passages))

    def _checked(self, engine: Engine, text: str) -> Reply:
        """Ask, and let nothing through that doesn't pass every check."""
        if PAGE.search(text):
            engine.store = WithPages(engine.store)
            engine.prompt = replace(engine.prompt, rules=(*engine.prompt.rules, PAGE_RULE))
        # An email address typed into a question has no business at an AI provider
        try:
            a = engine.answer(EMAIL.sub("(email address)", text))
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
        if ONLY_SOURCES.search(a.text):
            notes |= {"reason": "bad_citation", "draft": a.text}
            return Reply("not_sure", self.prompt.refusal + NOT_SURE, offer_person=True, log=notes)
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
