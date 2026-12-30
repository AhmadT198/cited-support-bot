"""Answers a model wrote earlier for the suggested questions, so they cost no AI budget.

Each one is stored under a fingerprint of everything the model read: the rules, the passages and
the question. If any of it changes, such as after a visitor's upload, nothing matches and a model is
asked. The words are the model's own, and the same checks run on them as on a live answer.
`make answers` writes the file. After a change in Google Drive, refresh.py adds more to the
database.
"""

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path

from cited_engine.llm import Reply

from bot.db import Database
from bot.numbers import wrong_comparison

FILE = Path(__file__).parent / "saved-answers.json"
MARK = "saved: "  # in front of the model's name


def fingerprint(system: str, user: str) -> str:
    return hashlib.sha256(json.dumps([system, user]).encode()).hexdigest()


def load() -> dict[str, Reply]:
    return {a["fingerprint"]: Reply(a["text"], 0, 0, False, MARK + a["model"])
            for a in json.loads(FILE.read_text(encoding="utf-8"))
            if not wrong_comparison(a["text"])}


class Store:
    """The answers in the file, then the ones in the database."""

    def __init__(self, file: Mapping[str, Reply], db: Database):
        self._file, self._db = file, db

    def get(self, key: str) -> Reply | None:
        if r := self._file.get(key):
            return r
        row = self._db.saved_answer(key)
        return Reply(row["text"], 0, 0, False, MARK + row["model"]) if row else None
