"""One LLM call, three interchangeable backends. Stages only ever call `complete_json()`.

Pick the backend in the config (`llm:`):

| backend    | what it talks to                                   | needs                     | cost        |
|------------|----------------------------------------------------|---------------------------|-------------|
| ollama     | a local model via Ollama (http://localhost:11434)  | Ollama running + a model  | free, local |
| openai     | any OpenAI-compatible endpoint: OpenAI, vLLM,      | OPENAI_API_KEY (+ base_url| per token   |
|            | LM Studio, Together, Groq... (`base_url`)          | for non-OpenAI hosts)     |             |
| anthropic  | Claude via the Anthropic Messages API              | ANTHROPIC_API_KEY         | per token   |

Every backend is asked for JSON only, and the reply is parsed defensively (the first {...}
block), because small local models sometimes wrap JSON in prose.
"""
from __future__ import annotations

import json
import re

import requests

from .common import demo_mode, env, need

DEFAULT_MODELS = {"anthropic": "claude-haiku-5-5", "ollama": "qwen2.5:7b", "openai": "gpt-4o-mini"}
LOCAL = {"ollama"}


def is_paid(cfg: dict) -> bool:
    return not demo_mode() and (cfg.get("backend") or "ollama") not in LOCAL


def model_of(cfg: dict) -> str:
    return cfg.get("model") or DEFAULT_MODELS.get(cfg.get("backend") or "ollama", "")


def parse_json(text: str) -> dict:
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        m = re.search(r"\{.*\}", text or "", re.S)
        if not m:
            raise ValueError(f"model did not return JSON: {str(text)[:120]!r}")
        return json.loads(m.group(0))


def complete_json(prompt: str, cfg: dict, max_tokens: int = 1024) -> dict:
    backend = cfg.get("backend") or "ollama"
    if demo_mode():
        from .demo_llm import answer
        return answer(prompt)
    model = model_of(cfg)
    if backend == "anthropic":
        need("ANTHROPIC_API_KEY")
        r = requests.post("https://api.anthropic.com/v1/messages", timeout=120,
                          headers={"x-api-key": env("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01",
                                   "content-type": "application/json"},
                          json={"model": model, "max_tokens": max_tokens, "temperature": 0,
                                "system": "Reply with a single JSON object and nothing else.",
                                "messages": [{"role": "user", "content": prompt}]})
        r.raise_for_status()
        return parse_json("".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text"))
    if backend in ("openai", "ollama"):
        base = cfg.get("base_url") or (env("OLLAMA_URL", "http://localhost:11434") + "/v1" if backend == "ollama"
                                       else env("OPENAI_BASE_URL", "https://api.openai.com/v1"))
        headers = {"Content-Type": "application/json"}
        if backend == "openai":
            need("OPENAI_API_KEY")
            headers["Authorization"] = f"Bearer {env('OPENAI_API_KEY')}"
        r = requests.post(f"{base.rstrip('/')}/chat/completions", timeout=300, headers=headers,
                          json={"model": model, "temperature": 0, "max_tokens": max_tokens,
                                "response_format": {"type": "json_object"},
                                "messages": [{"role": "system", "content": "Reply with a single JSON object."},
                                             {"role": "user", "content": prompt}]})
        r.raise_for_status()
        return parse_json(r.json()["choices"][0]["message"]["content"])
    raise SystemExit(f"llm.backend {backend!r} unknown (use ollama, openai or anthropic)")
