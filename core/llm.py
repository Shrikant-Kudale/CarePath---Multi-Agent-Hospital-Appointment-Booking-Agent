"""LLM layer for Vercel: free-tier routing Pollinations -> Groq -> deterministic rules.

Every function returns None on failure so callers fall back to the rules engine
(the app never breaks when a free tier is rate-limited).

Env:
  POLLINATIONS_API_KEY   optional (works anonymously, key gives better limits)
  POLLINATIONS_MODEL     default: openai-fast   (any model listed at gen.pollinations.ai)
  GROQ_API_KEY           optional free key from console.groq.com
  GROQ_MODEL             default: qwen/qwen3-32b
  LLM_PROVIDERS          comma order, default: pollinations,groq
"""
import json
import os
import re
import time
import urllib.request
from typing import Any, Dict, List, Optional

try:
    import profiler
except ImportError:  # pragma: no cover
    profiler = None

SUPPORTED_MODELS = ["qwen/qwen3-32b", "llama-3.3-70b-versatile", "llama-3.1-8b-instant", "openai-fast"]

CONFIG: Dict[str, Any] = {
    "use_llm": True,
    "llm_planner": False,
    "model": os.getenv("GROQ_MODEL", "qwen/qwen3-32b"),
    "pollinations_model": os.getenv("POLLINATIONS_MODEL", "openai-fast"),
    "timeout": float(os.getenv("LLM_TIMEOUT", "8")),
    "num_predict": int(os.getenv("LLM_MAX_TOKENS", "128")),
}

PROVIDERS = {
    "pollinations": {
        "url": "https://gen.pollinations.ai/v1/chat/completions",
        "key_env": "POLLINATIONS_API_KEY",
        "key_required": False,
        "model": lambda: CONFIG["pollinations_model"],
    },
    "groq": {
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "key_env": "GROQ_API_KEY",
        "key_required": True,
        "model": lambda: CONFIG["model"],
    },
}

_last_provider = "none"


def _key(name: str) -> str:
    """API key for a provider. Accepts GROK_API_KEY as an alias for Groq when it is a Groq key (gsk_...)."""
    p = PROVIDERS[name]
    k = (os.getenv(p["key_env"]) or "").strip().strip('"').strip("'")
    if not k and name == "groq":
        alt = (os.getenv("GROK_API_KEY") or "").strip().strip('"').strip("'")
        if alt.startswith("gsk_"):
            k = alt
    return k
_THINK = re.compile(r"<think>.*?</think>", re.S)


def set_model(model_name: str):
    CONFIG["model"] = str(model_name).strip()


def get_model() -> str:
    return CONFIG["model"]


def get_available_local_models() -> List[str]:
    return list(SUPPORTED_MODELS)


def _order() -> List[str]:
    names = [n.strip() for n in os.getenv("LLM_PROVIDERS", "pollinations,groq").split(",") if n.strip()]
    out = []
    for n in names:
        p = PROVIDERS.get(n)
        if p and (_key(n) or not p["key_required"]):
            out.append(n)
    return out


def backend() -> str:
    o = _order()
    return f"{' -> '.join(o)} -> rules" if o else "rules only"


def last_provider() -> str:
    return _last_provider


def _post(name: str, messages: list, json_mode: bool, max_tokens: int) -> Optional[str]:
    p = PROVIDERS[name]
    body: Dict[str, Any] = {"model": p["model"](), "messages": messages, "temperature": 0, "max_tokens": max_tokens}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    headers = {"Content-Type": "application/json", "User-Agent": "hospital-agent/1.0"}
    key = _key(name)
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(p["url"], data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=CONFIG["timeout"]) as r:
        data = json.loads(r.read().decode())
    text = data["choices"][0]["message"]["content"] or ""
    text = _THINK.sub("", text).strip()
    if json_mode:
        m = re.search(r"\{.*\}", text, re.S)
        text = m.group(0) if m else ""
    return text or None


def chat(system: str, user: str, json_mode: bool = False, num_predict: Optional[int] = None) -> Optional[str]:
    global _last_provider
    if not CONFIG["use_llm"]:
        return None
    msgs = [{"role": "system", "content": system + (" /no_think" if json_mode else "")},
            {"role": "user", "content": user}]
    t0 = time.perf_counter()
    res = None
    try:
        for name in _order():
            try:
                res = _post(name, msgs, json_mode, max(num_predict or 0, CONFIG["num_predict"]))
            except Exception:
                res = None  # rate limit / timeout -> next provider
            if res:
                _last_provider = name
                break
        if not res:
            _last_provider = "rules"
    finally:
        if profiler is not None:
            try:
                profiler.get_current_profiler().record_llm_call((time.perf_counter() - t0) * 1000.0)
            except Exception:
                pass
    return res


def tool_call(system: str, user: str, tools: list):
    """Native tool calling is not used on the free tiers; planner falls through to JSON mode / rules."""
    return None


def embedder():
    return None
