"""Answers a model wrote earlier for the suggested questions, so they cost no AI budget.

Each one is stored under a fingerprint of everything the model read: the rules, the passages and
the question. If any of it changes, such as after a visitor's upload, nothing matches and a model is
asked. The words are the model's own, and the same checks run on them as on a live answer.
`make answers` writes the file.
"""

import hashlib
import json
from pathlib import Path

from cited_engine.llm import Reply

from bot.numbers import wrong_comparison

FILE = Path(__file__).parent / "saved-answers.json"
MARK = "saved: "  # in front of the model's name


def fingerprint(system: str, user: str) -> str:
    return hashlib.sha256(json.dumps([system, user]).encode()).hexdigest()


def load() -> dict[str, Reply]:
    return {a["fingerprint"]: Reply(a["text"], 0, 0, False, MARK + a["model"])
            for a in json.loads(FILE.read_text(encoding="utf-8"))
            if not wrong_comparison(a["text"])}
