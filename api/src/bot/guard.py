"""What keeps a public demo safe: limits per visitor, a daily AI budget and the robot check.

Counters live in Postgres. If they can't be read, the request fails: no answer never means "yes".
"""

import hashlib
import hmac
import ipaddress
import os
from collections.abc import Sequence
from dataclasses import dataclass, fields

import httpx
from cited_engine.llm import Model, Reply

from bot.db import Database

SITEVERIFY = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


@dataclass(frozen=True)
class Limits:
    questions_minute: int = 10  # every message, per network
    questions_hour: int = 40
    custom_visitor: int = 3  # a day: questions of their own that need the AI
    custom_network: int = 10  # a day, so clearing the browser doesn't give endless questions
    prepared_network: int = 30  # a day: prepared questions never use up the ones above
    sandboxes_hour: int = 20
    uploads_hour: int = 15
    requests_hour: int = 6  # for a person
    all_requests_day: int = 60  # everyone together, so the support group can't be flooded
    live_sandboxes: int = 200  # each is a copy of the shop, and the free database is small
    gemini_day: int = 350  # of 500 free ones; ask-your-data uses the same key
    # About half of Cloudflare's free units, because search needs them too. Per UTC day.
    cloudflare_day: int = 600
    nvidia_day: int = 1000
    text_day: int = 8000  # passages of new text, everyone together: a quarter of the free units

    @classmethod
    def all(cls, n: int) -> "Limits":
        return cls(**{f.name: n for f in fields(cls)})


class LimitReached(Exception):
    """The message is shown to the visitor."""

    def __init__(self, message: str, seconds: int):
        super().__init__(message)
        self.seconds = seconds


class UsedUp(Exception):
    """No custom questions left. Not an error: the bot says it in the chat."""


class Refused(Exception):
    """The robot check wasn't passed. The message is shown to the visitor."""


class CheckDown(Exception):
    """The robot check couldn't be done, which says nothing about the visitor."""


class NoBudget(ValueError):
    """Today's requests for one model are used up. The engine then tries the next model."""


@dataclass(frozen=True)
class BudgetedModel(Model):
    db: Database | None = None
    per_day: int = 0
    period: str = "day"

    def ask(self, system: str, user: str, timeout_s: float) -> Reply:
        if self.db.spend(f"ai:{self.name}", self.period, self.per_day):
            raise NoBudget(self.name)
        return super().ask(system, user, timeout_s)

    def used_up(self) -> bool:
        return self.db.used(f"ai:{self.name}", self.period) >= self.per_day


def budgeted(models: Sequence[Model], db: Database, limits: Limits) -> tuple[BudgetedModel, ...]:
    # Each day must start when the provider's does, or two of ours could fall into one of theirs
    per_day = {"gemini": (limits.gemini_day, "day"),
               "cloudflare": (limits.cloudflare_day, "utc day"),
               "nvidia": (limits.nvidia_day, "day")}
    return tuple(BudgetedModel(**{f.name: getattr(m, f.name) for f in fields(m)}, db=db,
                               per_day=per_day[m.backend][0], period=per_day[m.backend][1])
                 for m in models)


class Allowance:
    """The few AI answers one visitor gets a day.

    One is taken just before an AI is first asked, so orders and small talk cost nothing. A question
    the search can't match does cost one: an AI then looks for it in other words.
    `give_back` returns it when no AI could answer.
    """

    def __init__(self, db: Database, limits: Limits, visitor: str, network: str | None):
        self.db, self.limits, self._taken = db, limits, None
        self._custom = [(f"custom:{scramble(visitor)}", limits.custom_visitor)]
        if network:
            self._custom.append((f"custom-net:{scramble(network)}", limits.custom_network))
        self._prepared = [(f"prepared:{scramble(network or visitor)}", limits.prepared_network)]

    def take(self, prepared: bool) -> None:
        wanted = self._prepared if prepared else self._custom
        full, day = self.db.take(wanted)
        if full is None:
            self._taken = [key for key, _ in wanted], day
        elif prepared:
            raise UsedUp("The prepared questions have been asked very often from your network "
                         "today. Please come back tomorrow.")
        else:
            n = wanted[full][1]
            raise UsedUp((f"You've used your {n} custom questions for today." if full == 0 else
                          f"Your network has used today's {n} custom questions.")
                         + " The suggested questions and order lookups still work.")

    def give_back(self) -> None:
        if self._taken:
            self.db.give_back(*self._taken)
            self._taken = None

    def left(self) -> int:
        return max(0, min(n - self.db.used(key, "day") for key, n in self._custom))


def wait(seconds: int) -> str:
    minutes = -(-seconds // 60)
    if minutes < 90:
        return f"{minutes} minute{'' if minutes == 1 else 's'}"
    return f"{round(minutes / 60)} hours"


def network(address: str) -> str:
    """An IPv6 visitor usually owns a whole /64 block, so that counts as one visitor."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address[:64]
    if ip.version == 6 and not ip.ipv4_mapped:
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(getattr(ip, "ipv4_mapped", None) or ip)


def scramble(who: str) -> str:
    """Counters don't need the real address, so it is never stored."""
    key = os.environ.get("SITE_SECRET", "local").encode()
    return hmac.new(key, who.encode(), hashlib.sha256).hexdigest()[:32]


class Guard:
    def __init__(self, db: Database, limits: Limits | None = None, turnstile_secret: str = "",
                 client: httpx.Client | None = None):
        self.db, self.limits, self.turnstile_secret = db, limits or Limits(), turnstile_secret
        self._client = client or httpx.Client(timeout=5)

    def _spend(self, key: str, period: str, limit: int, message: str,
               n: int = 1) -> None:
        if seconds := self.db.spend(key, period, limit, n):
            raise LimitReached(message.format(wait(seconds)), seconds)

    def question(self, visitor: str) -> None:
        """Every message counts here, prepared or not."""
        who, said = scramble(visitor), "That's a lot of questions. You can ask again in {}."
        self._spend(f"ask-minute:{who}", "minute", self.limits.questions_minute, said)
        self._spend(f"ask:{who}", "hour", self.limits.questions_hour, said)

    def allowance(self, visitor: str, network: str | None = None) -> Allowance:
        return Allowance(self.db, self.limits, visitor, network)

    def upload(self, visitor: str) -> None:
        self._spend(f"upload:{scramble(visitor)}", "hour", self.limits.uploads_hour,
                    "That's a lot of documents. You can add more in {}.")

    def new_text(self, passages: int) -> None:
        self._spend("text:all", "utc day", self.limits.text_day,
                    "This demo has read as much new text as it can today. The sample documents "
                    "still work. You can add your own in {}.", passages)

    def request_person(self, visitor: str) -> None:
        self._spend(f"person:{scramble(visitor)}", "hour", self.limits.requests_hour,
                    "You've sent several requests already. You can send another in {}.")
        self._spend("person:all", "day", self.limits.all_requests_day,
                    "This demo has passed on today's maximum number of requests. "
                    "It takes new ones in {}.")

    def new_sandbox(self, visitor: str, token: str | None) -> None:
        self._spend(f"space:{scramble(visitor)}", "hour", self.limits.sandboxes_hour,
                    "Too many new demo spaces from your network. You can open another in {}.")
        if self.db.live_sandboxes() >= self.limits.live_sandboxes:
            raise LimitReached("The demo is very busy right now. Please try again in "
                               "10 minutes.", 600)
        if self.turnstile_secret:
            self._robot_check(token)

    def _robot_check(self, token: str | None) -> None:
        if not token:
            raise Refused("Please complete the robot check first.")
        try:
            result = self._client.post(SITEVERIFY, data={
                "secret": self.turnstile_secret, "response": token}).json()
            passed, codes = result["success"], result.get("error-codes", [])
        except (httpx.HTTPError, ValueError, KeyError) as e:
            raise CheckDown(type(e).__name__) from None
        if passed is not True:
            if any("secret" in c or c == "internal-error" for c in codes):
                raise CheckDown(", ".join(codes))  # our setup or their outage
            raise Refused("The robot check didn't pass. Please try again.")


def check_settings() -> None:
    """On Vercel every protection must be on, so a missing setting stops the start."""
    if not os.environ.get("VERCEL"):
        return
    needed = ["SITE_SECRET", "TURNSTILE_SECRET_KEY", "CRON_SECRET", "CLOUDFLARE_ACCOUNT_ID",
              "CLOUDFLARE_AI_TOKEN"]
    if os.environ.get("TELEGRAM_BOT_TOKEN", "").strip():
        needed.append("TELEGRAM_WEBHOOK_SECRET")
    if missing := [n for n in needed if not os.environ.get(n, "").strip()]:
        raise RuntimeError("Missing settings: " + ", ".join(missing))
