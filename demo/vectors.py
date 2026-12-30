"""Make the search vectors for the shop's documents and questions, and save them for the bot.

    cd api && uv run --env-file ../.env python ../demo/vectors.py

Run it after changing a document, a question or a suggested question. The vectors come from
Cloudflare, like the ones for a visitor's own text (a few small requests, inside the free
amount). `load` instead puts the saved ones in the bot's cache and asks nobody.
"""

import json
import os
import sys
from pathlib import Path

import httpx
import numpy as np
from cited_engine import CachedEmbedder, Document, to_passages

from bot.demo import FILES, SUGGESTIONS
from bot.parsing import read
from bot.vectors import BATCH, SAVED, Cloudflare, cache_path, load_saved


def texts() -> dict[str, list[str]]:
    docs = []
    for path in sorted(FILES.iterdir()):
        p = read(path.read_bytes(), path.name)
        docs += [x.content for x in to_passages(Document("x", p.title, 1, p.blocks))]
    questions = Path(__file__).parent / "questions/questions.json"
    asked = [q["question"] for q in json.loads(questions.read_text(encoding="utf-8"))]
    return {"question": list(dict.fromkeys([*asked, *SUGGESTIONS])),
            "document": list(dict.fromkeys(docs))}


def make() -> None:
    model = Cloudflare(os.environ["CLOUDFLARE_ACCOUNT_ID"].strip(),
                       os.environ["CLOUDFLARE_AI_TOKEN"].strip(), httpx.Client())
    data = texts()
    vectors = {kind: np.concatenate([model.make(kind, items[i:i + BATCH])
                                     for i in range(0, len(items), BATCH)]).astype("<f4")
               for kind, items in data.items()}
    np.savez_compressed(SAVED / "vectors.npz", **vectors)
    (SAVED / "texts.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:] != ["load"]:
        make()
    path = cache_path()
    path.parent.mkdir(exist_ok=True)
    print("saved", load_saved(CachedEmbedder(path)))
