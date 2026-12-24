"""Does Cloudflare's copy of the search model give the same vectors as ours from Colab?

    uv run --env-file ../.env python scripts/compare_vectors.py     about 6 small requests

What matters is the last line: does every demo question still find the same passages?
"""

import json
import os
import sys

import numpy as np

from bot.demo import MIN_SCORE
from bot.vectors import BATCH, SAVED, Cloudflare

N = 12


def main() -> None:
    texts, ours = json.loads((SAVED / "texts.json").read_text()), np.load(SAVED / "vectors.npz")
    cf = Cloudflare(os.environ["CLOUDFLARE_ACCOUNT_ID"], os.environ["CLOUDFLARE_AI_TOKEN"])
    theirs = {k: np.concatenate([cf.make(k, t[i:i + BATCH]) for i in range(0, len(t), BATCH)])
              for k, t in texts.items()}
    for kind in texts:
        same = (ours[kind] * theirs[kind]).sum(1)
        print(f"{kind}: {len(same)} texts, similarity lowest {same.min():.4f}, "
              f"average {same.mean():.4f}")
    # As the live bot would mix them: new questions from Cloudflare, the shop's passages from Colab
    a = ours["question"] @ ours["document"].T
    b = theirs["question"] @ ours["document"].T
    print(f"scores move by at most {abs(a - b).max():.4f}")
    first = list_changes = gate = 0
    for q, x, y in zip(texts["question"], a, b, strict=True):
        top_x, top_y = np.argsort(-x)[:N], np.argsort(-y)[:N]
        first += top_x[0] != top_y[0]
        list_changes += set(top_x) != set(top_y)
        if (x.max() >= MIN_SCORE) != (y.max() >= MIN_SCORE):
            gate += 1
            print(f"  crosses {MIN_SCORE}: {x.max():.3f} -> {y.max():.3f}  {q}")
    print(f"of {len(a)} questions: {first} have another best passage, {list_changes} another set "
          f"of {N}, {gate} cross the cut-off")
    sys.exit(bool(gate))


if __name__ == "__main__":
    main()
