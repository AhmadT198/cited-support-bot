"""Check the bot on the shop's documents.

    uv run python scripts/check_answers.py covered --search   scores only, no model calls
    uv run python scripts/check_answers.py covered         real answers, saved in ../demo/results
    ... covered --gemma                                       the first backup on its own
    ... covered --backup                                      Nemotron, the second, on its own
"""

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv

from bot import demo, library
from bot.chat import Bot
from bot.db import Database, open_pool
from bot.parsing import read
from bot.vectors import make_embedder

HERE = Path(__file__).resolve().parents[2]


def main() -> None:
    load_dotenv(HERE / ".env")
    split, search_only = sys.argv[1], "--search" in sys.argv
    qs = [q for q in json.loads((HERE / "demo/questions/questions.json").read_text())
          if q["split"] == split]
    db = Database(open_pool(os.environ["DATABASE_URL"]))
    db.migrate()
    embedder = make_embedder()
    library.seed(db, embedder)
    gemini, gemma, nemotron = demo.MODELS
    alone = {"--gemma": (gemma, "-gemma"), "--backup": (nemotron, "-backup")}
    model, suffix = next((v for k, v in alone.items() if k in sys.argv), (None, ""))
    models = (model,) if model else demo.MODELS
    bot = Bot(db, embedder, demo.PROMPT, models, min_score=demo.MIN_SCORE)
    ws = db.new_sandbox()["id"]
    if split == "limits-v3":
        newer = demo.FILES / demo.NEWER_POLICY
        library.add(db, embedder, ws, read(newer.read_bytes(), newer.name), newer.name)

    def check(q: dict) -> dict:
        found = bot.engine(ws).find(q["question"])
        src = q["source"]
        rank = next((i for i, p in enumerate(found, 1) if src and p.title == src[0]
                     and p.heading.startswith(src[1])), None)
        out = {**q, "score": round(found[0].score, 3), "rank": rank}
        if not search_only:
            if model is not gemma:
                time.sleep(4)  # Gemini's and NVIDIA's free tiers refuse faster questions
            r = bot.reply(db.new_conversation(ws, "web"), q["question"])
            wrote = db.one("SELECT model FROM cited.messages WHERE id = %s", r["id"])["model"]
            cited = [f"{c['title']} | {c['heading']}" for c in r["citations"]]
            out |= {"kind": r["kind"], "model": wrote, "answer": r["text"], "cited": cited,
                    "offer_person": r["offer_person"],
                    "right_source": bool(src) and any(c.startswith(" | ".join(src))
                                                      for c in cited)}
        return out

    with ThreadPoolExecutor(1) as ex:
        rows = list(ex.map(check, qs))
    for r in sorted(rows, key=lambda r: (r["source"] is None, r["score"])):
        print(f"{'IN ' if r['source'] else 'OUT'} {r['score']:.2f} rank={r['rank']} "
              f"{r['question'][:90]}" + (f"  EXPECT {r['expect']}" if "expect" in r else ""))
        if not search_only:
            print(f"      {r['kind']} by {r['model']}, right source: {r['right_source']}, "
                  f"offers a person: {r['offer_person']}\n      {r['cited']}\n"
                  f"      {r['answer'][:330]!r}")
    if not search_only:
        out = HERE / "demo/results"
        out.mkdir(exist_ok=True)
        (out / f"{split}{suffix}.json").write_text(
            json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
    db.run("DELETE FROM cited.workspaces WHERE id = %s", ws)
    db.pool.close()


if __name__ == "__main__":
    main()
