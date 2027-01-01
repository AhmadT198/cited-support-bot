"""The public test: 210 questions about six real manuals, answered by plain Gemini and by this bot.

    uv run python scripts/manuals_test.py read              reads the manuals once (Dyson: minutes)
    uv run python scripts/manuals_test.py ask --max 280     asks both, saves every answer, resumes
    uv run python scripts/manuals_test.py ask --pilot       ten questions about a manual that is
                                                            not in the test, to try this script

    ... --second                                        the second test, on manuals nobody had
                                                        looked at when the PDF reader was fixed

The rules were written before the first run: demo/manuals/RULES.md. The manuals and their text stay
in ~/.cache/cited-bot/manuals, because they are not ours to publish.
"""

import argparse
import json
import os
import subprocess
import time
from dataclasses import asdict, replace
from pathlib import Path

from cited_engine import Block
from cited_engine.llm import call_with_retries
from dotenv import load_dotenv

from bot import demo, library, parsing
from bot.chat import Bot
from bot.db import Database, open_pool
from bot.vectors import make_embedder

REPO = Path(__file__).resolve().parents[2]
PRIVATE = Path.home() / ".cache/cited-bot/manuals"
MANUALS = ("bosch_oven", "dyson_v12", "electrolux_oven", "lg_home_theater", "nintendo_2ds_xl",
           "omron_monitor")
SECOND = ("dewalt_saw", "dji_mavic_pro", "prusa_3d-printer")
PRACTICE = "makita_drill"
GEMINI = replace(demo.MODELS[0], timeout_s=60)
PLAIN = ("You are a helpful customer support assistant. Answer the customer's question using the "
         "product manual below. Keep it short. If the manual doesn't contain the answer, say so.")
TOKENS_A_MINUTE = 200_000  # Gemini's free tier allows 250,000
PAUSE_S = 5


class Patient:
    """Gemini, asked again after an outage. No other model ever answers, so scores never mix. If
    Gemini stays away the run stops: an outage is never recorded as an answer."""
    name, timeout_s = GEMINI.name, 60.0

    def __init__(self):
        self.last, self.calls = None, 0

    def ask(self, system: str, user: str, timeout_s: float):
        def call():
            self.calls += 1
            return GEMINI.ask(system, user, 60)
        self.last = call_with_retries(call)[0]
        return self.last


def questions(manual: str) -> list[dict]:
    rows = [json.loads(line) for line in (PRIVATE / "TechManualQA_700.jsonl").open()]
    return [r for r in rows if r["doc_id"] == f"{manual}.pdf"]


def read_manuals(names: tuple[str, ...]) -> None:
    """With the bot's own reader, but without the public demo's limits on pages and time."""
    parsing.MAX_PAGES = 500
    for name in names:
        t = time.monotonic()
        p = parsing.read_pdf((PRIVATE / f"{name}.pdf").read_bytes(), name)
        (PRIVATE / f"{name}.parsed.json").write_text(json.dumps(asdict(p)))
        print(f"{name}: {p.pages} pages in {time.monotonic() - t:.0f} s", flush=True)


def plain_text(name: str) -> str:
    return subprocess.run(["pdftotext", PRIVATE / f"{name}.pdf", "-"], check=True,
                          capture_output=True, text=True).stdout


def ask(names: tuple[str, ...], out: Path, most: int, per_manual: int | None) -> None:
    load_dotenv(REPO / ".env")
    done = json.loads(out.read_text()) if out.exists() else []
    seen, gemini = {r["id"] for r in done}, Patient()
    db = Database(open_pool(os.environ["DATABASE_URL"]))
    db.migrate()
    embedder = make_embedder()
    bot = Bot(db, embedder, demo.PROMPT, [gemini], min_score=demo.MIN_SCORE)
    try:
        for name in names:
            todo = [q for q in questions(name)[:per_manual] if q["question_id"] not in seen]
            if not todo or gemini.calls >= most:
                continue
            d = json.loads((PRIVATE / f"{name}.parsed.json").read_text())
            manual = parsing.Parsed(d["title"], d["pages"], [Block(**b) for b in d["blocks"]])
            text = plain_text(name)
            # A space of its own for each manual: the questions often don't name the product
            ws = db.one("INSERT INTO cited.workspaces (kind, expires_at) VALUES ('sandbox', now() "
                        "+ interval '1 day') RETURNING id::text")["id"]
            try:
                library.add(db, embedder, ws, manual, f"{name}.pdf")
                for q in todo:
                    if gemini.calls + 2 > most:
                        break
                    done.append(one(db, bot, gemini, ws, text, name, q))
                    out.write_text(json.dumps(done, indent=1, ensure_ascii=False) + "\n")
            finally:
                db.run("DELETE FROM cited.workspaces WHERE id = %s", ws)
    finally:
        db.pool.close()
    print(f"{len(done)} questions saved, {gemini.calls} requests this time")


def one(db: Database, bot: Bot, gemini: Patient, ws: str, text: str, name: str, q: dict) -> dict:
    began, asked = time.monotonic(), q["question_text"]
    gemini.last = None
    r = bot.reply(db.new_conversation(ws, "web"), asked)
    log = db.one("SELECT reason, draft FROM cited.messages WHERE id = %s", r["id"])
    if r["kind"] == "unavailable" and not gemini.last:
        raise SystemExit(f"{q['question_id']}: the search or the model is down")
    ours, version = gemini.last, gemini.last and gemini.last.model_version
    plain = gemini.ask(PLAIN, f"Product manual:\n{text}\n\nCustomer's question: {asked}", 60)
    row = {"id": q["question_id"], "manual": name, "category": q["category"], "question": asked,
           "reference": q["gt_answer_snippet"],
           "bot": {"kind": r["kind"], "answer": r["text"], "model": version,
                   "sources": [{"heading": c["heading"], "page": c["page"]}
                               for c in r["citations"]],
                   # Refused by the bot's own check of numbers, or cut off: no answer, not an outage
                   "reason": log["reason"], "draft": log["draft"] or (
                       ours.text if ours and r["kind"] == "unavailable" else None)},
           "plain": {"answer": plain.text, "model": plain.model_version,
                     "cut_off": plain.hit_length_cap}}
    print(f"{q['question_id']} {r['kind']:<11} {plain.prompt_tokens} tokens", flush=True)
    used = plain.prompt_tokens + (ours.prompt_tokens if ours else 0)
    time.sleep(max(PAUSE_S, used / TOKENS_A_MINUTE * 60 - (time.monotonic() - began)))
    return row


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("what", choices=["read", "ask"])
    p.add_argument("--max", type=int, default=280, help="most requests to Gemini in this run")
    p.add_argument("--pilot", action="store_true")
    p.add_argument("--second", action="store_true")
    a = p.parse_args()
    names = (PRACTICE,) if a.pilot else SECOND if a.second else MANUALS
    if a.what == "read":
        read_manuals(names)
    elif a.pilot:
        ask(names, PRIVATE / "pilot.json", a.max, 10)
    else:
        ask(names, REPO / f"demo/results/manuals{'-2' if a.second else ''}.json", a.max, None)


if __name__ == "__main__":
    main()
