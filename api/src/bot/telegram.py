"""Telegram: customers ask in a private chat, requests for a person go to a support group.

An agent answers a customer by replying to the request in the group. `handle` gets every update,
from the webhook (app.py) or from the local test script (scripts/telegram.py).
"""

import logging
import re
from uuid import UUID

import httpx
from cited_engine import ModelNotAllowed

from bot import demo
from bot.chat import MAX_QUESTION, Bot
from bot.db import NotFound
from bot.guard import Guard, LimitReached

log = logging.getLogger("bot")
logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs addresses, which hold the token

MAX_TEXT = 4096
MAX_ATTEMPTS = 5
MAX_PASSAGE = 600
REQUEST = re.compile(r"Request #(\d+)\b")
START = (f"Hi! I'm the support bot of {demo.SHOP}, an invented home electronics shop. I answer "
         "from the shop's documents and show you where each answer comes from. Tap a question or "
         "type your own.\n\nThis is a demo: please don't send private information. To try an "
         f"order, use #{demo.ORDERS[0][0]} with {demo.ORDERS[0][1]}.")
OWN_COPY = "\n\nYou're using your own copy of the shop from the website, with your documents."
COPY_ENDED = "\n\nYour copy of the shop from the website has ended, so this is the normal shop."
TEXT_ONLY = "I can only read text for now. Please type your question."
TOO_LONG = f"That's a bit long for me. Please ask in under {MAX_QUESTION} characters."
NOT_PREPARED = ("This test copy only knows the prepared questions, because its search model is "
                "switched off. Send /start to see some of them.")
SENT = ("Done. The support team has this conversation, and a reply will arrive here. You can keep "
        "asking me questions.")
NOT_SENT = ("Your request is saved, but I couldn't reach the support team just now. Please press "
            "the button again in a minute.")
CHAT_ENDED = "This conversation has ended. Send /start to begin a new one."


class TelegramError(Exception):
    """Never carries the request's address, because the token is part of it."""

    def __init__(self, code: int, message: str, new_chat: int | None = None):
        super().__init__(f"Telegram {code}: {message}")
        self.code, self.new_chat = code, new_chat


class Busy(Exception):
    """Another worker is handling this update right now."""


class Api:
    def __init__(self, token: str, client: httpx.Client | None = None):
        self.bot_id = int(token.split(":")[0])
        self._base = f"https://api.telegram.org/bot{token}/"
        self._client = client or httpx.Client(timeout=10)

    def call(self, method: str, timeout: float = 10, **params):
        try:
            r = self._client.post(self._base + method, json=params, timeout=timeout)
            data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise TelegramError(0, type(e).__name__) from None
        if not data.get("ok"):
            raise TelegramError(data.get("error_code", r.status_code), data.get("description", ""),
                                data.get("parameters", {}).get("migrate_to_chat_id"))
        return data["result"]


def size(text: str) -> int:
    """Telegram counts UTF-16 units, so an emoji is two."""
    return len(text.encode("utf-16-le")) // 2


def clip(text: str, limit: int) -> str:
    if size(text) <= limit:
        return text
    return text.encode("utf-16-le")[:max(limit - 1, 0) * 2].decode("utf-16-le", "ignore") + "…"


def message(chat: int, text: str, **more) -> dict:
    return {"chat_id": chat, "text": clip(text, MAX_TEXT),
            "link_preview_options": {"is_disabled": True}, **more}


def person_button(conversation: str) -> dict:
    return {"inline_keyboard": [[{"text": "Talk to a person",
                                  "callback_data": f"person:{conversation}"}]]}


def answer_message(chat: int, conversation: str, r: dict) -> dict:
    """The answer, then each source with the exact passage in a quote that opens on tap."""
    text, entities, cites = clip(r["text"], 3000), [], r["citations"]
    if r.get("saved"):
        text += "\n\n(Saved answer: the AI wrote it earlier for this suggested question.)"
    heads = []
    for c in cites:
        page = f", page {c['page']}" if c["page"] else ""
        heads.append(f"\n\n[{c['number']}] {c['title']}, version {c['version']}{page}\n"
                     f"{c['heading']}\n")
    room = (MAX_TEXT - size(text) - sum(map(size, heads))) // max(len(cites), 1)
    for head, c in zip(heads, cites, strict=True):
        text += head
        quote = clip(" ".join(c["text"].split()), min(room, MAX_PASSAGE))
        entities.append({"type": "expandable_blockquote", "offset": size(text),
                         "length": size(quote)})
        text += quote
    more = {"entities": entities} if entities else {}
    if r["offer_person"]:
        more["reply_markup"] = person_button(conversation)
    return message(chat, text, **more)


class Telegram:
    def __init__(self, bot: Bot, api: Api, support_chat: int | None, guard: Guard):
        self.bot, self.db, self.api, self.support_chat = bot, bot.db, api, support_chat
        self.guard = guard

    def handle(self, update: dict) -> None:
        """Safe to call again with the same update: one question gets one answer."""
        uid = update.get("update_id")
        if not isinstance(uid, int):
            return
        job = self.db.claim_update(uid)
        if not job:
            if self.db.update_is_done(uid):
                return
            raise Busy
        try:
            if job["attempts"] > MAX_ATTEMPTS:
                log.error("Telegram update %s dropped after %s tries", uid, MAX_ATTEMPTS)
            else:
                outbox = job["outbox"]
                if outbox is None:
                    outbox = self._work(update)
                    self.db.save_outbox(uid, outbox)
                for i, m in enumerate(outbox[job["sent"]:], job["sent"] + 1):
                    self._send(m)
                    self.db.mark_sent(uid, i)
            self.db.finish_update(uid)
        except Exception:
            self.db.release_update(uid)
            raise

    def _send(self, m: dict) -> None:
        try:
            self.api.call("sendMessage", **m)
        except TelegramError as e:
            if e.code not in (400, 403):
                raise
            log.warning("message not accepted: %s", e)  # blocked or gone: trying again can't help

    def _work(self, update: dict) -> list[dict]:
        if press := update.get("callback_query"):
            return self._press(press)
        m = update.get("message") or {}
        chat = m.get("chat") or {}
        if chat.get("type") == "private":
            return [self._customer(chat["id"], m)]
        if chat.get("id") == self.support_chat and m.get("reply_to_message"):
            return self._agent(m)
        return []

    # ------------------------------------------------------------ the customer

    def _customer(self, chat: int, m: dict) -> dict:
        text = (m.get("text") or "").strip()
        if not text:
            return message(chat, TEXT_ONLY)
        if text.split()[0] in ("/start", "/help"):
            return self._start(chat, text)
        if len(text) > MAX_QUESTION:
            return message(chat, TOO_LONG)
        try:
            self.guard.question(f"telegram:{chat}")
        except LimitReached as e:
            return message(chat, str(e))
        try:
            self.api.call("sendChatAction", timeout=3, chat_id=chat, action="typing")
        except TelegramError:
            pass  # only decoration
        conversation = self.db.chat_conversation(chat)
        try:
            return answer_message(chat, conversation, self.bot.reply(
                conversation, text, self.guard.allowance(f"telegram:{chat}")))
        except ModelNotAllowed:
            return message(chat, NOT_PREPARED)

    def _start(self, chat: int, text: str) -> dict:
        """The website's link carries the visitor's space, so a policy uploaded there counts."""
        workspace, note = self.db.shop(), ""
        if len(parts := text.split()) == 2 and parts[0] == "/start":
            try:
                space = self.db.workspace(str(UUID(parts[1])))
                if space["kind"] == "sandbox":
                    workspace, note = space["id"], OWN_COPY
            except (ValueError, NotFound):
                note = COPY_ENDED
        self.db.new_chat(chat, workspace)
        questions = [*demo.SUGGESTIONS, f"Where's my order #{demo.ORDERS[0][0]}?"]
        own = (f"\n\nYou can ask {self.guard.limits.custom_visitor} questions of your own a day. "
               "The ones below and order lookups don't count.")
        return message(chat, START + own + note, reply_markup={
            "keyboard": [[{"text": q}] for q in questions], "resize_keyboard": True,
            "one_time_keyboard": True})

    def _press(self, press: dict) -> list[dict]:
        try:
            self.api.call("answerCallbackQuery", timeout=5, callback_query_id=press["id"])
        except TelegramError:
            pass  # it only stops the button's spinner, and fails for an old press
        chat = ((press.get("message") or {}).get("chat") or {}).get("id")
        kind, _, conversation = (press.get("data") or "").partition(":")
        if chat is None or kind != "person":
            return []
        try:
            conversation = self.db.conversation(str(UUID(conversation)))["id"]
        except (ValueError, NotFound):
            return [message(chat, CHAT_ENDED)]
        if self.db.chat_of(conversation) != chat:
            return []
        try:
            self.guard.request_person(f"telegram:{chat}")
        except LimitReached as e:
            return [message(chat, str(e))]
        name = (press.get("from") or {}).get("username")
        h = self.db.hand_off(conversation, f"@{name}" if name else None)
        if self.deliver(h["id"]):
            return [message(chat, SENT)]
        return [message(chat, NOT_SENT, reply_markup=person_button(conversation))]

    # ------------------------------------------------------------ the support group

    def deliver(self, handoff_id: int) -> bool:
        """Send a request to the group. False means it is saved but nobody has seen it yet."""
        if self.support_chat is None:
            return False
        try:
            text = self._request(handoff_id)
            self.db.deliver(handoff_id, lambda: self._to_group(text))
            return True
        except TelegramError as e:
            log.error("request %s not delivered: %s", handoff_id, e)
            return False

    def _to_group(self, text: str) -> None:
        try:
            self.api.call("sendMessage", **message(self.support_chat, text))
        except TelegramError as e:
            if not e.new_chat:
                raise
            # Telegram gives a group a new number when it grows into a "supergroup"
            log.error("The support group's number changed. Set TELEGRAM_SUPPORT_CHAT_ID=%s",
                      e.new_chat)
            self.support_chat = e.new_chat
            self.api.call("sendMessage", **message(self.support_chat, text))

    def _request(self, handoff_id: int) -> str:
        h = self.db.handoff(handoff_id)
        telegram = h["channel"] == "telegram"
        head = (f"Request #{handoff_id} from {'Telegram' if telegram else 'the website'}\n"
                f"Contact: {' '.join((h['contact'] or 'none left').split())}\n\n")
        foot = "\n\nReply to this message to answer the customer." if telegram else ""
        lines, room = [], MAX_TEXT - size(head + foot) - 30
        for m in reversed(self.db.transcript(h["conversation_id"])):  # the newest matter most
            line = f"{'Customer' if m['role'] == 'customer' else 'Bot'}: {clip(m['text'], 1000)}"
            if size(line) + 1 > room:
                lines.append("(earlier messages left out)")
                break
            lines.append(line)
            room -= size(line) + 1
        return head + "\n".join(reversed(lines)) + foot

    def _agent(self, m: dict) -> list[dict]:
        """An agent replied in the group. Only a reply to one of this bot's requests counts."""
        to = m["reply_to_message"]
        found = REQUEST.match(to.get("text") or "")
        if (to.get("from") or {}).get("id") != self.api.bot_id or not found:
            return []

        def tell(text: str) -> list[dict]:
            return [message(self.support_chat, text, reply_parameters={
                "message_id": m["message_id"], "allow_sending_without_reply": True})]
        text, h = (m.get("text") or "").strip(), self.db.handoff(int(found[1]))
        if not h:
            return tell("Not sent: that conversation has ended.")
        if not h["chat_id"]:
            return tell("Not sent: this customer used the website. "
                        + (f"Contact: {h['contact']}" if h["contact"] else "They left no contact."))
        if not text:
            return tell("Not sent: I can only pass on text.")
        try:
            self.api.call("sendMessage", **message(h["chat_id"], f"Support team: {text}"))
        except TelegramError as e:
            if e.code not in (400, 403):
                raise
            return tell("Not sent: the customer has blocked the bot or left.")
        return tell("Sent to the customer.")
