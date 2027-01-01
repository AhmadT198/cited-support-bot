"""Search vectors: saved ones first, then the same model at Cloudflare. No model runs here."""

import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path

import httpx
import numpy as np
from cited_engine import CachedEmbedder, ModelNotAllowed
from cited_engine.embedding import DIMENSIONS

SAVED = Path(__file__).parent / "saved-vectors"  # inside the package, so Vercel gets it too
URL = "https://api.cloudflare.com/client/v4/accounts/{}/ai/run/@cf/qwen/qwen3-embedding-0.6b"
BATCH = 32  # the most Cloudflare takes at once
QUESTION_S, DOCUMENTS_S = 8, 20
# What Qwen was trained with, and what the saved vectors were made with
INSTRUCTION = "Given a web search query, retrieve relevant passages that answer the query"


class SearchDown(Exception):
    """No vector could be made. Says nothing about the question or the file."""


class SearchUsedUp(SearchDown):
    """Cloudflare's free amount for today is gone. It starts again at midnight UTC."""


class Cloudflare:
    def __init__(self, account: str, token: str, client: httpx.Client | None = None):
        self._url, self._token = URL.format(account), token
        self._client = client or httpx.Client()

    def make(self, kind: str, texts: list[str]) -> np.ndarray:
        question = kind == "question"
        body = ({"queries": texts, "instruction": INSTRUCTION} if question
                else {"documents": texts})
        try:
            r = self._client.post(self._url, json=body, timeout=QUESTION_S if question
                                  else DOCUMENTS_S, headers={"Authorization":
                                                             f"Bearer {self._token}"})
            data = r.json()
            if r.status_code == 429 and any(e.get("code") == 3036 for e in data["errors"]):
                raise SearchUsedUp
            if r.status_code != 200:
                raise SearchDown(f"Cloudflare: HTTP {r.status_code}")
            v = np.asarray(data["result"]["data"], "<f4")
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as e:
            raise SearchDown(f"Cloudflare: {type(e).__name__}") from None
        if v.ndim != 2 or len(v) != len(texts) or v.shape[1] < DIMENSIONS:
            raise SearchDown(f"Cloudflare: unexpected shape {v.shape}")
        v = v[:, :DIMENSIONS]  # Qwen's vectors may be cut short, if their length is fixed after
        size = np.linalg.norm(v, axis=1, keepdims=True)
        if not (np.isfinite(size).all() and (size > 0).all()):
            raise SearchDown("Cloudflare: broken numbers")
        return v / size


class Embedder:
    """Without a `model` it only knows the saved texts, and says so with ModelNotAllowed."""

    def __init__(self, saved: CachedEmbedder, model: Cloudflare | None = None,
                 allow: Callable[[int], None] = lambda n: None):
        """`allow` is told how many new passages the model would get, and may refuse."""
        self.saved, self.model, self.allow = saved, model, allow

    def question(self, text: str) -> list[float]:
        return self._get("question", [text])[0]

    def questions(self, texts: list[str]) -> list[list[float]]:
        return self._get("question", texts)

    def documents(self, texts: list[str]) -> list[list[float]]:
        return self._get("document", texts)

    def _get(self, kind: str, texts: list[str]) -> list[list[float]]:
        found = {}
        for t in dict.fromkeys(texts):
            try:
                found[t] = (self.saved.question(t) if kind == "question"
                            else self.saved.documents([t])[0])
            except ModelNotAllowed:
                if not self.model:
                    raise
        missing = [t for t in dict.fromkeys(texts) if t not in found]
        if missing and kind == "document":
            self.allow(len(missing))
        for i in range(0, len(missing), BATCH):
            some = missing[i:i + BATCH]
            for t, v in zip(some, self.model.make(kind, some), strict=True):
                self.saved.put(kind, t, v)
                found[t] = [float(x) for x in v]
        return [found[t] for t in texts]


def load_saved(cache: CachedEmbedder) -> dict[str, int]:
    """The demo's own texts, made by demo/vectors.py."""
    texts = json.loads((SAVED / "texts.json").read_text(encoding="utf-8"))
    vectors = np.load(SAVED / "vectors.npz")
    for kind, items in texts.items():
        for t, v in zip(items, vectors[kind], strict=True):
            cache.put(kind, t, v)
    return {kind: len(items) for kind, items in texts.items()}


def cache_path() -> Path:
    if path := os.environ.get("VECTOR_CACHE"):
        return Path(path)
    if os.environ.get("VERCEL"):  # the only folder that can be written there
        return Path(tempfile.gettempdir()) / "vectors.db"
    return Path(__file__).parents[2] / "data" / "vectors.db"


def make_embedder() -> Embedder:
    path = cache_path()
    fresh = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    cache = CachedEmbedder(path)
    if fresh:
        load_saved(cache)
    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_AI_TOKEN", "").strip()
    return Embedder(cache, Cloudflare(account, token) if account and token else None)
