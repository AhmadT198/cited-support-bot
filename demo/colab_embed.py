"""Runs on a Colab GPU: turn the demo's texts into vectors. Only invented text is uploaded.

Input  /content/texts.json     {"question": [...], "document": [...]}
Output /content/vectors.npz    one array per kind, in the same order
"""

import json

import numpy as np
import torch
from sentence_transformers import SentenceTransformer

data = json.load(open("/content/texts.json"))
model = SentenceTransformer(
    "Qwen/Qwen3-Embedding-0.6B", revision="97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3",
    device="cuda", truncate_dim=768, model_kwargs={"torch_dtype": torch.float32},
    tokenizer_kwargs={"padding_side": "left"})
out = {}
for kind, texts in data.items():
    extra = {"prompt_name": "query"} if kind == "question" else {}
    vec = model.encode(texts, batch_size=32, normalize_embeddings=True, **extra)
    assert vec.shape == (len(texts), 768) and np.isfinite(vec).all()
    out[kind] = vec.astype("float32")
np.savez("/content/vectors.npz", **out)
print("DONE", {k: v.shape for k, v in out.items()})
