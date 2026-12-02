"""Deterministic, disk-cached calls to a local model through Ollama (temperature 0).

The cache is committed, so ``python -m nl2sparql.evaluate`` reproduces the published table exactly
on a machine with no model installed. A changed prompt is a new cache key, never a stale answer.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from urllib import request

CACHE = Path(__file__).resolve().parent / "cache.json"
MODEL = os.environ.get("NL2SPARQL_MODEL", "llama3")
HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
_cache: dict[str, str] | None = None


def complete(prompt: str, *, max_tokens: int = 400) -> str:
    global _cache
    if _cache is None:
        _cache = json.loads(CACHE.read_text()) if CACHE.is_file() else {}
    options = {"temperature": 0, "num_predict": max_tokens, "seed": 0}
    key = hashlib.sha256(json.dumps([MODEL, prompt, options]).encode()).hexdigest()
    if key in _cache:
        return _cache[key]
    body = json.dumps({"model": MODEL, "prompt": prompt, "stream": False, "options": options})
    req = request.Request(f"{HOST}/api/generate", data=body.encode(),
                          headers={"Content-Type": "application/json"})
    with request.urlopen(req, timeout=300) as response:
        text = json.loads(response.read())["response"]
    _cache[key] = text
    CACHE.write_text(json.dumps(_cache, indent=0, sort_keys=True, ensure_ascii=False))
    return text
