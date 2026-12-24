"""Catches answers that compare two numbers wrongly, like "40 days is over the 60-day limit".

A cited passage can be the right one while the sum is wrong, and then a customer is told no for
something they are allowed to do. A prompt rule didn't stop it, so code checks the sentence and
the next model is asked instead. Only plain "A is over B" sentences are checked: anything unclear
is let through.
"""

import re

from cited_engine.llm import Model, Reply

UNITS = {"day": 24, "week": 168, "hour": 1, "minute": 1 / 60, "year": 365.25 * 24,
         "month": 365.25 * 2, "mm": .1, "cm": 1, "m": 100, "metre": 100, "g": .001, "kg": 1,
         "litre": 1, "am": 1, "pm": 1}
KIND = {"mm": "length", "cm": "length", "m": "length", "metre": "length", "g": "weight",
        "kg": "weight", "litre": "volume", "am": "clock", "pm": "clock"}
NUM = (r"(£?)(\d[\d,]*(?:\.\d+)?)( and a half)?[\s-]*"
       r"(days?|weeks?|hours?|minutes?|years?|months?|mm|cm|metres?|m|kg|g|litres?|am|pm)?\b")
OVER = r"over|above|past|after|later than|more than|longer than|larger than|exceeds"
UNDER = r"under|below|within|before|earlier than|less than|shorter than|smaller than"
FIRST = re.compile(rf"{NUM}(?: on \w+day)? (?:(?:is|are) )?({OVER}|{UNDER}) "
                   rf"(?:the |our |a )?{NUM}", re.I)
# "40 days is over the 30-day limit for opened items and over the 60-day limit"
ALSO = re.compile(rf"[^.!?\n\d£]*? and ({OVER}|{UNDER}) (?:the |our |a )?{NUM}", re.I)
# "... over the 30-day limit for opened items and the 60-day limit for unopened items"
SAME = re.compile(rf"[^.!?\n\d£]*? and (?:the|our) {NUM}[ -]limit(?: for [\w ]+? items?)?"
                  r"\s*(?:[.,;]|$)", re.I)
IS = re.compile(r" (?:is|are) | exceeds ", re.I)


class WrongNumbers(ValueError):
    """ask_live treats a ValueError as a failed model and asks the next one."""


def _size(pound: str, number: str, half: str | None, unit: str | None) -> tuple[str | None, float]:
    """What is measured (None if not said) and how much."""
    n = float(number.replace(",", "")) + (0.5 if half else 0)
    if pound:
        return "money", n
    if not unit:
        return None, n
    u = unit.lower()
    u = u if u in UNITS else u.removesuffix("s")
    if u in ("am", "pm"):
        n = n % 12 + (12 if u == "pm" else 0)
    return KIND.get(u, "time"), n * UNITS[u]


def _wrong(a: tuple, relation: str, b: tuple) -> bool:
    if a[0] != b[0]:
        return False  # different things, or a unit left out
    if re.fullmatch(OVER, relation, re.I):
        return a[1] <= b[1]
    return a[1] > b[1]


def wrong_comparison(text: str) -> bool:
    text = re.sub(r"\s*(?:\[\d+\]|【\d+】)", "", text)
    text = re.sub(r"[\u2010-\u2015]", "-", text)
    text = re.sub(r"[\u00a0\u202f\u2009]", " ", text)
    for m in FIRST.finditer(text):
        if not IS.search(m[0]):
            continue
        a = _size(*m.group(1, 2, 3, 4))
        if _wrong(a, m[5], _size(*m.group(6, 7, 8, 9))):
            return True
        also = ALSO.match(text, m.end())
        if also and _wrong(a, also[1], _size(*also.group(2, 3, 4, 5))):
            return True
        same = SAME.match(text, m.end())
        if same and _wrong(a, m[5], _size(*same.group(1, 2, 3, 4))):
            return True
    return False


class Checked:
    """A model whose answer is refused when it gets a comparison wrong."""

    def __init__(self, model: Model):
        self.model = model

    def __getattr__(self, name: str):
        return getattr(self.model, name)

    def ask(self, system: str, user: str, timeout_s: float) -> Reply:
        reply = self.model.ask(system, user, timeout_s)
        if wrong_comparison(reply.text):
            raise WrongNumbers
        return reply
