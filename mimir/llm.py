"""Thin client for NVIDIA NIM (OpenAI-compatible) chat and embedding endpoints."""
import json
import os
import re
import contextvars
import threading
import time

import httpx
import numpy as np

from .config import settings

_client = httpx.Client(timeout=120)
# Client-side pacing (seconds between requests): the free NVIDIA tier allows about 40 requests a minute.
MIN_INTERVAL = float(os.getenv("MIMIR_MIN_INTERVAL", "1.6"))
_pace_lock, _last_call = threading.Lock(), [0.0]


# Model calls and tokens of the current question. A context variable so concurrent requests stay apart.
_usage = contextvars.ContextVar("mimir_usage", default=None)


def start_usage() -> dict:
    usage = {"calls": 0, "tokens": 0}
    _usage.set(usage)
    return usage


def current_usage() -> dict:
    return _usage.get() or {"calls": 0, "tokens": 0}


def _count(data: dict) -> dict:
    if (usage := _usage.get()) is not None:
        usage["calls"] += 1
        usage["tokens"] += (data.get("usage") or {}).get("total_tokens", 0)
    return data


def _pace():
    if MIN_INTERVAL <= 0:
        return
    with _pace_lock:
        wait = _last_call[0] + MIN_INTERVAL - time.time()
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.time()


def _post(path: str, payload: dict) -> dict:
    if not settings.nvidia_api_key:
        raise RuntimeError("NVIDIA_API_KEY is not set")
    headers = {"Authorization": f"Bearer {settings.nvidia_api_key}"}
    last = 11  # up to about 4 minutes: the free tier answers 429 even to one call at a time
    for attempt in range(last + 1):
        _pace()
        try:
            r = _client.post(f"{settings.nvidia_base_url}{path}", json=payload, headers=headers)
        except httpx.TransportError:  # timeout or dropped connection: same backoff as a 5xx
            if attempt == last:
                raise
            time.sleep(min(2 ** attempt, 30))
            continue
        if r.status_code not in (429, 500, 502, 503, 504) or attempt == last:
            r.raise_for_status()
            return _count(r.json())
        retry_after = r.headers.get("retry-after", "")  # rate limit / transient: exponential backoff
        time.sleep(float(retry_after) if retry_after.isdigit() else min(2 ** attempt, 30))
    raise AssertionError("unreachable")


def chat(messages: list[dict], max_tokens: int = 1024, temperature: float = 0.2, model: str | None = None) -> str:
    data = _post("/chat/completions", {
        "model": model or settings.chat_model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        # Nemotron 3.5 is a reasoning model; we keep thinking off for latency and parse-able output.
        "chat_template_kwargs": {"enable_thinking": False},
    })
    return (data["choices"][0]["message"].get("content") or "").strip()


def _merge_duplicates(pairs):
    """Models sometimes repeat a key ({"claims": [...], "claims": []}); json keeps only the last value.
    Repeated lists are concatenated; for anything else the first value wins."""
    out = {}
    for k, v in pairs:
        if isinstance(out.get(k), list) and isinstance(v, list):
            out[k] = out[k] + v
        else:
            out.setdefault(k, v)
    return out


_MISSING_BRACE = re.compile(r'("quote":\s*"(?:[^"\\]|\\.)*")\s*\]')


def parse_json(text: str):
    """Extract the first JSON object/array from a model reply (tolerates ``` fences and prose)."""
    text = re.sub(r"```(?:json)?", "", text)
    start = min([i for i in (text.find("{"), text.find("[")) if i != -1], default=-1)
    if start == -1:
        raise ValueError(f"No JSON in model output: {text[:200]}")
    decoder = json.JSONDecoder(object_pairs_hook=_merge_duplicates)
    try:
        return decoder.raw_decode(text[start:])[0]
    except json.JSONDecodeError:  # one known slip: `"quote": "..."]` drops the brace, and with it every good claim
        return decoder.raw_decode(_MISSING_BRACE.sub(r"\1}]", text[start:]))[0]


def chat_json(system: str, user: str, max_tokens: int = 1500, model: str | None = None):
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    out = chat(msgs, max_tokens=max_tokens, temperature=0, model=model)
    try:
        return parse_json(out)
    except ValueError:
        msgs += [{"role": "assistant", "content": out},
                 {"role": "user", "content": "Return only valid JSON, nothing else."}]
        return parse_json(chat(msgs, max_tokens=max_tokens, temperature=0, model=model))


EMBED_BATCH = 64


def embed(texts: list[str], kind: str = "passage") -> np.ndarray:
    """Return L2-normalised float32 embeddings. kind is 'passage' for documents, 'query' for questions."""
    vecs = []
    for i in range(0, len(texts), EMBED_BATCH):
        batch = [t[:6000] or " " for t in texts[i:i + EMBED_BATCH]]
        data = _post("/embeddings", {"model": settings.embed_model, "input": batch,
                                     "input_type": kind, "truncate": "END"})
        vecs += [d["embedding"] for d in sorted(data["data"], key=lambda d: d["index"])]
    m = np.asarray(vecs, dtype=np.float32)
    return m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)
