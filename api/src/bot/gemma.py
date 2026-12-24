"""Gemma at Cloudflare, the first backup. The engine only knows Gemini, NVIDIA and Ollama."""

import os

import httpx
from cited_engine.llm import BACKENDS, Model, Reply

URL = "https://api.cloudflare.com/client/v4/accounts/{}/ai/v1/chat/completions"


def chat(system: str, user: str, cfg: dict) -> Reply:
    r = httpx.post(
        URL.format(os.environ["CLOUDFLARE_ACCOUNT_ID"].strip()), timeout=cfg["timeout_s"],
        headers={"Authorization": f"Bearer {os.environ['CLOUDFLARE_AI_TOKEN'].strip()}"},
        json={"model": cfg["model"], "temperature": 0, "seed": cfg["seed"],
              "max_tokens": cfg["max_output_tokens"],
              "messages": [{"role": "system", "content": system},
                           {"role": "user", "content": user}],
              # As in scripts/compare_models.py, which is where it was chosen
              "chat_template_kwargs": {"enable_thinking": False}})
    r.raise_for_status()
    data = r.json()
    choice, usage = data["choices"][0], data["usage"]
    return Reply((choice["message"].get("content") or "").strip(), usage["prompt_tokens"],
                 usage["completion_tokens"], choice["finish_reason"] == "length", data["model"])


BACKENDS["cloudflare"] = chat
# Usually 1.5 s, but 3 of 125 answers took over 10 s. Stopping there leaves Nemotron time.
GEMMA = Model("cloudflare", "@cf/google/gemma-4-26b-a4b-it", timeout_s=10)
