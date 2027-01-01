"""The real service with a stand-in for the AI, for browser tests. No quota is used.

Everything else is real: Postgres, file reading, search and the citation checks.
"""

import re
import time
from dataclasses import replace
from urllib.parse import parse_qs

import httpx
import psycopg
import uvicorn
from cited_engine import llm
from cited_engine.llm import Model, Reply

from bot import demo, library
from bot.app import app
from bot.chat import Bot
from bot.db import Database, open_pool
from bot.guard import Guard, Limits
from bot.second_look import REWORD
from bot.vectors import make_embedder

SERVER, NAME = "postgresql://bot:bot_local_dev@127.0.0.1:5472", "bot_e2e"


def stand_in(system: str, user: str, cfg: dict) -> Reply:
    if system == REWORD:
        return Reply("something the documents don't have", 1, 1, False, cfg["model"])
    context, question = user.rsplit("\n\nQuestion: ", 1)
    passages = dict(re.findall(r"^\[(\d+)\] (.*?)(?=\n\n\[\d+\] |\Z)", context, re.M | re.S))

    def n(words: str) -> str:
        return next(i for i, p in passages.items() if words in " ".join(p.split()))
    time.sleep(0.4)
    if "opened headphones" in question:
        i = n("return an opened item")
        days = re.search(r"opened item\s+within\s+(\d+)", passages[i])[1]
        text = (f"Yes, 20 days is within the 30-day limit [{i}].\n\n"
                f"1. They must still work [{i}].\n"
                f"2. Everything from the box must be included [{i}]." if days == "30" else
                f"No, 20 days is past the {days}-day limit [{i}].")
    elif "Germany" in question:
        text = f"Yes. It takes 5 to 8 working days and costs £14.95 [{n('Germany')}]."
    elif "blinking red" in question:
        raise httpx.ConnectError("the AI is down for this one")
    else:
        text = "Our documents don't cover this."
    return Reply(text, 1, 1, False, cfg["model"])


if __name__ == "__main__":
    with psycopg.connect(SERVER + "/bot", autocommit=True) as c:
        c.execute(f"DROP DATABASE IF EXISTS {NAME} WITH (FORCE)")
        c.execute(f"CREATE DATABASE {NAME}")
    llm.BACKENDS["stand-in"] = stand_in
    db, embedder = Database(open_pool(f"{SERVER}/{NAME}")), make_embedder()
    db.migrate()
    library.seed(db, embedder)
    app.state.bot = Bot(db, embedder, demo.PROMPT, (Model("stand-in", "stand-in", 5),),
                        demo.MIN_SCORE, demo.SUGGESTIONS)
    used = set()

    def robot_check(request: httpx.Request) -> httpx.Response:  # like Cloudflare: works once
        token = parse_qs(request.content.decode()).get("response", [""])[0]
        ok = token.startswith("pass-") and token not in used
        used.add(token)
        return httpx.Response(200, json={"success": ok, "error-codes": []})
    app.state.guard = Guard(db, replace(Limits.all(10_000), custom_visitor=3), "stand-in",
                            httpx.Client(transport=httpx.MockTransport(robot_check)))
    uvicorn.run(app, port=8020, log_level="warning")
