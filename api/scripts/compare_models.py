"""Try Cloudflare's language models on the practice questions: answers, speed and units used.

    uv run python scripts/compare_models.py     about 5,000 of the 10,000 free units a day

Each model gets the bot's own prompt and one try per question, as in the live bot, and its answer
goes through the same citation checks. Questions run one at a time per model, so the times are
those of a single visitor. Saved in ../demo/results/cloudflare-models.json, to be read by a person:
the right source doesn't mean a right answer.
"""

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from cited_engine.citations import cited_numbers, cut_invented_passages, renumber
from dotenv import load_dotenv

from bot import demo, library
from bot.chat import Bot
from bot.db import Database, open_pool
from bot.parsing import read
from bot.vectors import make_embedder

HERE = Path(__file__).resolve().parents[2]
SPLITS = ("tune", "report", "apply-tune", "apply-report")  # never the unseen "final" ones
NO_THINKING = {"chat_template_kwargs": {"enable_thinking": False}}
MODELS = {  # name: extra settings, the least thinking each one allows
    "@cf/google/gemma-4-26b-a4b-it": NO_THINKING,
    "@cf/openai/gpt-oss-20b": {"reasoning_effort": "low"},
    "@cf/openai/gpt-oss-120b": {"reasoning_effort": "low"},
    "@cf/zai-org/glm-4.7-flash": NO_THINKING,
    "@cf/ibm-granite/granite-4.0-h-micro": {},
    "nvidia/nemotron-3.5-lightning-30b-a3b": NO_THINKING,  # today's backup, to compare
}


def prompts(db: Database) -> list[dict]:
    embedder = make_embedder()
    embedder.model = None  # saved vectors only
    library.seed(db, embedder)
    bot = Bot(db, embedder, demo.PROMPT, demo.MODELS, min_score=demo.MIN_SCORE)
    qs = json.loads((HERE / "demo/questions/questions.json").read_text())
    rows = []
    for newer in (False, True):
        ws = db.new_sandbox()["id"]
        if newer:
            f = demo.FILES / demo.NEWER_POLICY
            library.add(db, embedder, ws, read(f.read_bytes(), f.name), f.name)
        engine = bot.engine(ws)
        for q in qs:
            if q["split"] not in SPLITS or q["split"].startswith("apply") != newer:
                continue
            found = engine.find(q["question"])
            if found[0].score >= demo.MIN_SCORE:  # below it, no model is asked
                rows.append({**q, "messages": engine.messages(q["question"], found),
                             "headings": [f"{p.title} | {p.heading}" for p in found]})
        db.run("DELETE FROM cited.workspaces WHERE id = %s", ws)
    return rows


def ask(model: str, q: dict, trial: int) -> dict:
    if model.startswith("@cf/"):
        account, key = os.environ["CLOUDFLARE_ACCOUNT_ID"], os.environ["CLOUDFLARE_AI_TOKEN"]
        url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions"
    else:
        url, key = ("https://integrate.api.nvidia.com/v1/chat/completions",
                    os.environ["NVIDIA_API_KEY"])
    system, user = q["messages"]
    out = {"model": model, "trial": trial, **{k: q.get(k) for k in
                                              ("split", "question", "source", "expect")}}
    start = time.perf_counter()
    try:
        r = httpx.post(url, timeout=28, headers={"Authorization": f"Bearer {key}"}, json={
            "model": model, "temperature": 0, "seed": 42, "max_tokens": 1024, **MODELS[model],
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]})
        out["seconds"] = round(time.perf_counter() - start, 2)
        if r.status_code != 200:
            return out | {"kind": f"HTTP {r.status_code}", "answer": r.text[:200]}
        data = r.json()
        choice, usage = data["choices"][0], data["usage"]
        text = (choice["message"].get("content") or "").strip()
    except (httpx.HTTPError, KeyError, ValueError) as e:
        return out | {"seconds": round(time.perf_counter() - start, 2),
                      "kind": type(e).__name__, "answer": ""}
    out |= {"units": usage.get("neurons"), "tokens_in": usage["prompt_tokens"],
            "tokens_out": usage["completion_tokens"]}
    if not text or choice["finish_reason"] == "length":
        return out | {"kind": "empty or cut off", "answer": text}
    # The same steps as Engine.answer
    n = len(q["headings"])
    text = cut_invented_passages(text, n)
    numbers = cited_numbers(text)
    if not numbers or any(not 1 <= i <= n for i in numbers):
        return out | {"kind": "bad_citation" if numbers else "uncited", "answer": text}
    text, order = renumber(text)
    cited = [q["headings"][i - 1] for i in order]
    return out | {"kind": "answer", "answer": text, "cited": cited, "right_source": bool(
        q["source"]) and any(c.startswith(" | ".join(q["source"])) for c in cited)}


def main() -> None:
    load_dotenv(HERE / ".env")
    db = Database(open_pool(os.environ["DATABASE_URL"]))
    db.migrate()
    qs = prompts(db)
    db.pool.close()
    jobs = [(q, 1) for q in qs] + [(q, 2) for q in qs if q["split"].startswith("apply")]
    with ThreadPoolExecutor(len(MODELS)) as ex:
        rows = [r for some in ex.map(lambda m: [ask(m, *j) for j in jobs], MODELS) for r in some]
    out = HERE / "demo/results/cloudflare-models.json"
    out.write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
    for m in MODELS:
        mine = [r for r in rows if r["model"] == m]
        s = sorted(r["seconds"] for r in mine)
        print(f"{m}: {len(mine)} asked, middle {s[len(s) // 2]} s, slow 5% {s[int(len(s) * .95)]}"
              f" s, slowest {s[-1]} s, {sum(r.get('units') or 0 for r in mine):.0f} units")


if __name__ == "__main__":
    main()
