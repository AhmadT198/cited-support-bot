"""After a document in Google Drive changed: ask the suggested questions again and save the
answers, so the demo's visitors still get an instant one. Until then those are asked live.

An answer is saved only if it passes the bot's usual checks and says what it should.
"""

import logging
import time
from collections.abc import Callable

from cited_engine.llm import ModelsUnavailable, ask_live

from bot import demo, library
from bot.chat import Bot
from bot.parsing import read
from bot.saved import fingerprint

log = logging.getLogger("bot")


def refresh(bot: Bot, more_time: Callable[[], bool] = lambda: True) -> dict:
    """Does nothing unless a sync changed something. Unfinished work is left for the next call."""
    db = bot.db
    if not db.answers_due():
        return {"saved": 0}
    ws, saved, failed = db.new_sandbox()["id"], 0, []
    try:
        for policy in (2, 3):
            if policy == 3:
                newer = demo.FILES / demo.NEWER_POLICY
                library.add(db, bot.embedder, ws, read(newer.read_bytes(), newer.name), newer.name)
            engine = bot.engine(ws)
            for q in demo.SUGGESTIONS:
                found = engine.find(q)
                if not found or found[0].score < bot.min_score:
                    continue  # no model is asked
                system, user = engine.messages(q, found)
                key = fingerprint(system, user)
                if bot.saved.get(key):
                    continue
                if not more_time():
                    return {"saved": saved, "failed": failed, "left": True}
                try:
                    r = ask_live(bot.models, system, user)
                except ModelsUnavailable:
                    return {"saved": saved, "failed": failed, "left": True}
                if demo.as_expected(policy, q, bot.with_draft(ws, q, r)):
                    db.save_answer(key, q, r.model_version, r.text)
                    saved += 1
                else:
                    log.error("not saved, v%s %s: %s", policy, q, r.text)
                    failed.append(q)
        db.answers_done()  # one that failed is asked live, and not again every hour
        return {"saved": saved, "failed": failed}
    finally:
        db.run("DELETE FROM cited.workspaces WHERE id = %s", ws)


def until(seconds: float) -> Callable[[], bool]:
    end = time.monotonic() + seconds
    return lambda: time.monotonic() < end
