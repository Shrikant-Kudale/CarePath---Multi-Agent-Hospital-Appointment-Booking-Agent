"""Free-tier LLM routing: Groq -> Gemini -> OpenRouter -> Pollinations -> built-in rules.

The app never depends on a model. Every call returns None on failure and callers fall back to the rule engine.
A provider that fails is skipped for 60 seconds (circuit breaker) so one slow provider can never make requests lag.

Environment (all optional):
  GROQ_API_KEY         free key: console.groq.com            (alias GROK_API_KEY if it starts with gsk_)
  GEMINI_API_KEY       free key: aistudio.google.com/apikey   (alias GOOGLE_API_KEY)
  OPENROUTER_API_KEY   free key: openrouter.ai/keys           (use ':free' models)
  POLLINATIONS_API_KEY optional, Pollinations also works without a key
  GROQ_MODEL / GEMINI_MODEL / OPENROUTER_MODEL / POLLINATIONS_MODEL   override default models
  LLM_PROVIDERS        order, default "groq,gemini,openrouter,pollinations"
  LLM_TIMEOUT          seconds per call, default 3.5
"""
import json
import os
import re
import threading
import time
import urllib.request
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Tuple

CONFIG: Dict[str, Any] = {"enabled": True, "timeout": float(os.getenv("LLM_TIMEOUT", "3.5"))}

PROVIDERS: Dict[str, Dict[str, Any]] = {
    "groq": {"label": "Groq", "url": "https://api.groq.com/openai/v1/chat/completions", "key_env": ("GROQ_API_KEY",),
             "model_env": "GROQ_MODEL", "model": "llama-3.3-70b-versatile", "needs_key": True},
    "gemini": {"label": "Google Gemini", "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
               "key_env": ("GEMINI_API_KEY", "GOOGLE_API_KEY"), "model_env": "GEMINI_MODEL", "model": "gemini-2.5-flash", "needs_key": True},
    "openrouter": {"label": "OpenRouter", "url": "https://openrouter.ai/api/v1/chat/completions", "key_env": ("OPENROUTER_API_KEY",),
                   "model_env": "OPENROUTER_MODEL", "model": "meta-llama/llama-3.3-70b-instruct:free", "needs_key": True},
    "pollinations": {"label": "Pollinations", "url": "https://gen.pollinations.ai/v1/chat/completions", "key_env": ("POLLINATIONS_API_KEY",),
                     "model_env": "POLLINATIONS_MODEL", "model": "openai-fast", "needs_key": False},
}

_THINK = re.compile(r"<think>.*?</think>", re.S)
_state: Dict[str, Dict[str, Any]] = {n: {"fail_until": 0.0, "ok": 0, "fail": 0, "last_ms": None, "last_error": None} for n in PROVIDERS}
_cache: "OrderedDict[str, Optional[str]]" = OrderedDict()
_lock = threading.Lock()
last_provider = "rules"


def _key(name: str) -> str:
    p = PROVIDERS[name]
    for env in p["key_env"]:
        k = (os.getenv(env) or "").strip().strip("\"'")
        if k:
            return k
    if name == "groq":
        alt = (os.getenv("GROK_API_KEY") or "").strip().strip("\"'")
        if alt.startswith("gsk_"):
            return alt
    return ""


def _model(name: str) -> str:
    p = PROVIDERS[name]
    return (os.getenv(p["model_env"]) or p["model"]).strip()


def order() -> List[str]:
    names = [n.strip() for n in os.getenv("LLM_PROVIDERS", "groq,gemini,openrouter,pollinations").split(",") if n.strip()]
    return [n for n in names if n in PROVIDERS and (_key(n) or not PROVIDERS[n]["needs_key"])]


def _post(name: str, messages: list, json_mode: bool, max_tokens: int) -> Optional[str]:
    p = PROVIDERS[name]
    body: Dict[str, Any] = {"model": _model(name), "messages": messages, "temperature": 0, "max_tokens": max_tokens}
    if json_mode and name != "pollinations":
        body["response_format"] = {"type": "json_object"}
    headers = {"Content-Type": "application/json", "User-Agent": "carepath/2.0"}
    if _key(name):
        headers["Authorization"] = f"Bearer {_key(name)}"
    req = urllib.request.Request(p["url"], data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=CONFIG["timeout"]) as r:
        data = json.loads(r.read().decode())
    text = _THINK.sub("", data["choices"][0]["message"]["content"] or "").strip()
    if json_mode:
        m = re.search(r"\{.*\}", text, re.S)
        text = m.group(0) if m else ""
    return text or None


def chat(system: str, user: str, json_mode: bool = True, max_tokens: int = 160) -> Optional[str]:
    """Ask the first healthy provider. Returns None when disabled, nothing is configured or every provider fails."""
    global last_provider
    if not CONFIG["enabled"]:
        return None
    ck = f"{json_mode}|{system}|{user}"
    with _lock:
        if ck in _cache:
            _cache.move_to_end(ck)
            return _cache[ck]
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    res = None
    for name in order():
        st = _state[name]
        if time.time() < st["fail_until"]:
            continue
        t0 = time.perf_counter()
        try:
            res = _post(name, msgs, json_mode, max_tokens)
            st.update(ok=st["ok"] + 1, last_ms=round((time.perf_counter() - t0) * 1000), last_error=None)
            if res:
                last_provider = name
                break
        except Exception as e:  # noqa: BLE001  (timeouts, rate limits, bad keys: all handled the same way)
            st.update(fail=st["fail"] + 1, fail_until=time.time() + 60, last_error=f"{type(e).__name__}: {str(e)[:80]}")
    if not res:
        last_provider = "rules"
    with _lock:
        _cache[ck] = res
        while len(_cache) > 200:
            _cache.popitem(last=False)
    return res


def status() -> Dict[str, Any]:
    rows = []
    for n, p in PROVIDERS.items():
        st = _state[n]
        rows.append({"id": n, "label": p["label"], "model": _model(n), "configured": bool(_key(n)) or not p["needs_key"],
                     "needs_key": p["needs_key"], "has_key": bool(_key(n)), "ok": st["ok"], "fail": st["fail"], "last_ms": st["last_ms"],
                     "last_error": st["last_error"], "cooling_down": time.time() < st["fail_until"],
                     "active": n in order()})
    return {"enabled": CONFIG["enabled"], "order": order(), "providers": rows, "last_provider": last_provider}


def test(name: str) -> Dict[str, Any]:
    """Live check of one provider (used by the Settings page)."""
    if name not in PROVIDERS:
        return {"ok": False, "error": "unknown provider"}
    if PROVIDERS[name]["needs_key"] and not _key(name):
        return {"ok": False, "error": "no API key set"}
    t0 = time.perf_counter()
    try:
        out = _post(name, [{"role": "user", "content": 'Reply with the JSON {"ok": true}'}], True, 20)
        _state[name]["fail_until"] = 0.0
        return {"ok": bool(out), "ms": round((time.perf_counter() - t0) * 1000), "reply": (out or "")[:80]}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}


def parse_json(raw: Optional[str]) -> Optional[dict]:
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None
