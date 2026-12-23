"""export: collect the texts. import: put the finished vectors in the bot's cache."""

import json
import sys
from pathlib import Path

import numpy as np
from cited_engine import CachedEmbedder, Document, to_passages

from bot.demo import FILES, SUGGESTIONS
from bot.parsing import read

HERE = Path(__file__).parent
TEXTS, VECTORS = HERE / "saved-vectors/texts.json", HERE / "saved-vectors/vectors.npz"


def texts() -> dict[str, list[str]]:
    docs = []
    for path in sorted(FILES.iterdir()):
        p = read(path.read_bytes(), path.name)
        docs += [x.content for x in to_passages(Document("x", p.title, 1, p.blocks))]
    asked = [q["question"] for q in json.loads((HERE / "questions/questions.json").read_text())]
    return {"question": list(dict.fromkeys(asked + list(SUGGESTIONS))),
            "document": list(dict.fromkeys(docs))}


if __name__ == "__main__":
    if sys.argv[1] == "export":
        data = texts()
        TEXTS.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        print({k: len(v) for k, v in data.items()})
    else:
        data, vectors = json.loads(TEXTS.read_text()), np.load(VECTORS)
        (HERE.parent / "api/data").mkdir(exist_ok=True)
        cache = CachedEmbedder(HERE.parent / "api/data/vectors.db")
        for kind, items in data.items():
            for text, vec in zip(items, vectors[kind], strict=True):
                cache.put(kind, text, vec)
        print("saved", {k: len(v) for k, v in data.items()})
