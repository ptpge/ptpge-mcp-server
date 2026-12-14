"""The models this server asks for — one place for the names, and a check that they still answer.

A provider retires a model by name, and a retired model answers with an error: it does not fall back to a newer one.
The question endpoint asked for a model that had been retired for six months before anyone saw it (0.51.1). So the
names live here, and `GET /models.json` asks each of them one short question and says which ones answer. The weekly
register re-check on ptpge.org reads that address and puts a model that is gone in its e-mail.

The check costs one token per model and is kept for twenty hours, so the address can be open: asking it again does not
call the provider again.
"""
from __future__ import annotations

import os
import time

import httpx

# use → (environment variable, default). The variable on the server wins; the default is what the code ships with.
MODELS = {
    "chat": ("PTPGE_CHAT_MODEL", "claude-opus-4-8"),       # POST /chat — a question answered from the vocabulary
    "vision": ("PTPGE_VISION_MODEL", "claude-haiku-5-5"),  # POST /vision, and the one-line reading of an unresolved phrase
    "agent": ("PTPGE_AGENT_MODEL", "claude-sonnet-5"),     # the Playground's sponsored agent
}
TTL = 20 * 3600
_cache: dict = {"at": 0.0, "result": None}


def model(use: str) -> str:
    env, default = MODELS[use]
    return (os.environ.get(env, "") or default).strip()


def classify(http_status: int | None) -> str:
    """ok — it answered. gone — the provider does not know the name (retired or misspelled).
    unchecked — the key was refused, the provider was busy or could not be reached: nothing is known about the model."""
    if http_status == 200:
        return "ok"
    if http_status == 404:
        return "gone"
    return "unchecked"


async def _ask(name: str, key: str) -> int | None:
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post("https://api.anthropic.com/v1/messages",
                                  headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                                  json={"model": name, "max_tokens": 1, "messages": [{"role": "user", "content": "ping"}]})
        return r.status_code
    except Exception:
        return None


async def report(ask=_ask, now=time.time) -> dict:
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        return {"configured": False, "ok": True, "models": [{"use": u, "model": model(u), "status": "unchecked"} for u in MODELS],
                "note": "No provider key on this server; the models are not in use here."}
    t = now()
    if _cache["result"] is not None and t - _cache["at"] < TTL:
        return _cache["result"]
    rows, seen = [], {}
    for use in MODELS:
        name = model(use)
        if name not in seen:
            seen[name] = await ask(name, key)
        rows.append({"use": use, "model": name, "status": classify(seen[name]), "http": seen[name]})
    result = {"configured": True, "ok": not any(r["status"] == "gone" for r in rows),
              "checkedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t)), "models": rows}
    if all(r["status"] != "unchecked" for r in rows):      # a result with holes is asked for again next time
        _cache.update(at=t, result=result)
    return result
