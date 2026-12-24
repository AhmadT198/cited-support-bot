"""Ask the suggested questions for real and save the answers, for both returns policies.

    uv run python scripts/save_answers.py      up to 8 questions to the free AI tiers, 1 minute

Run it after changing the prompt, a suggested question or the shop's documents; a test fails until
then. The words are saved as the model wrote them. Read them before using them: they are what most
visitors see first.
"""

import json
import os
import time
from pathlib import Path

from cited_engine.llm import ask_live
from dotenv import load_dotenv

from bot import demo, library, saved
from bot.chat import Bot
from bot.db import Database, open_pool
from bot.gemma import GEMMA
from bot.numbers import Checked
from bot.parsing import read
from bot.vectors import make_embedder

# Gemini's answer here was right but clumsy, so Gemma's was picked by hand. (policy, question)
CHOSEN = {(3, demo.SUGGESTIONS[0]): GEMMA}


def main() -> None:
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    db = Database(open_pool(os.environ["DATABASE_URL"]))
    db.migrate()
    embedder = make_embedder()
    library.seed(db, embedder)
    bot = Bot(db, embedder, demo.PROMPT, demo.MODELS, min_score=demo.MIN_SCORE)
    ws, out = db.new_sandbox()["id"], {}
    try:
        for policy in (2, 3):
            if policy == 3:
                newer = demo.FILES / demo.NEWER_POLICY
                library.add(db, embedder, ws, read(newer.read_bytes(), newer.name), newer.name)
            engine = bot.engine(ws)
            for q in demo.SUGGESTIONS:
                found = engine.find(q)
                if not found or found[0].score < demo.MIN_SCORE:
                    print(f"\nv{policy} {q}\n   no model is asked")
                    continue
                messages = engine.messages(q, found)
                key = saved.fingerprint(*messages)
                if key in out:
                    print(f"\nv{policy} {q}\n   same passages as before")
                    continue
                time.sleep(4)  # the free tiers refuse faster questions
                first = CHOSEN.get((policy, q))
                r = ask_live([Checked(first)] if first else bot.models, *messages)
                out[key] = {"question": q, "policy": policy, "model": r.model_version,
                            "text": r.text, "fingerprint": key}
                print(f"\nv{policy} {q}\n   {r.model_version}: {r.text}")
    finally:
        db.run("DELETE FROM cited.workspaces WHERE id = %s", ws)
        db.pool.close()
    saved.FILE.write_text(json.dumps(list(out.values()), indent=1, ensure_ascii=False) + "\n",
                          encoding="utf-8")


if __name__ == "__main__":
    main()
