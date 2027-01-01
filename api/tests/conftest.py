"""Tests use a real Postgres, in a database of their own that is rebuilt every time."""

import os
from functools import cache

import psycopg
import pytest
from cited_engine import llm
from cited_engine.llm import Model, Reply

from bot import demo, library
from bot.chat import Bot
from bot.db import Database, open_pool

NAME = os.environ.get("TEST_DB", "bot_test")
library.read = cache(library.read)  # the shop is set up again in many tests
SERVER = os.environ.get("TEST_SERVER", "postgresql://bot:bot_local_dev@127.0.0.1:5472")
WORDS = ("return", "opened", "headphones", "red light", "deliver", "germany", "filter", "wash",
         "refund", "batter", "warranty", "vinegar", "leaks", "address")


class WordEmbedder:
    """Similar means "shares words from the list". No model needed."""

    def _vector(self, text: str, own: int) -> list[float]:
        # `own` keeps a question with none of the words away from documents with none of them
        v = [float(w in text.lower()) for w in WORDS] + [0.0] * (768 - len(WORDS))
        v[own] = 0.05
        size = sum(x * x for x in v) ** 0.5
        return [x / size for x in v]

    def question(self, text: str) -> list[float]:
        return self._vector(text, 766)

    def questions(self, texts):
        return [self.question(t) for t in texts]

    def documents(self, texts):
        return [self._vector(t, 767) for t in texts]


@pytest.fixture(scope="session")
def db():
    with psycopg.connect(SERVER + "/bot", autocommit=True) as c:
        c.execute(f"DROP DATABASE IF EXISTS {NAME} WITH (FORCE)")
        c.execute(f"CREATE DATABASE {NAME}")
    d = Database(open_pool(f"{SERVER}/{NAME}", 10))
    d.migrate()
    library.seed(d, WordEmbedder())
    yield d
    d.pool.close()


@pytest.fixture
def ask_model(monkeypatch):
    """Set .answer to what the model should say, or to a function of (system, user). .seen lists
    what it was sent."""
    class Fake:
        answer, seen = "Yes [1].", []

        def __call__(self, system, user, cfg):
            self.seen.append(user)
            if isinstance(self.answer, Exception):
                raise self.answer
            text = self.answer(system, user) if callable(self.answer) else self.answer
            if isinstance(text, Exception):
                raise text
            return Reply(text, 1, 1, False, cfg["model"])
    fake = Fake()
    fake.seen = []
    monkeypatch.setitem(llm.BACKENDS, "fake", fake)
    return fake


@pytest.fixture
def bot(db, ask_model):
    return Bot(db, WordEmbedder(), demo.PROMPT, (Model("fake", "m", 5),), min_score=0.3)


@pytest.fixture
def sandbox(db):
    ws = db.new_sandbox()["id"]
    yield ws
    db.run("DELETE FROM cited.workspaces WHERE id = %s", ws)
