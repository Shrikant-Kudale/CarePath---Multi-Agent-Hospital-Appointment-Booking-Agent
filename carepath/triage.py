"""Symptom triage: free text -> specialty + urgency.

Order of work (fastest first):
  1. red-flag rules          -> urgency level (emergency / urgent), never a diagnosis
  2. phrase dictionary       -> exact symptom phrase matches, weighted by phrase length
  3. TF-IDF similarity       -> partial / reordered wording ("pain in my knee" ~ "knee pain")
  4. fuzzy tokens            -> typos ("cardeologist", "headche")
  5. LLM (optional)          -> only when 2-4 are unsure; its answer is validated against the specialty list
"""
import difflib
import math
import re
from collections import Counter
from typing import Any, Dict, List, Optional

from . import data, llm

_STOP = set("i a an the my me have has had am is are was with and or of to for in on at it its this that very since from about get got "
            "feel feeling feels having been some bit little lot really also please need want book appointment doctor see consult "
            "tomorrow today tonight morning afternoon evening after before earliest soon next".split())

_SPEC_WORD = {}
for _spec, _w in data.SPECIALTY_WORDS.items():
    for _x in _w.split():
        _SPEC_WORD[_x.replace("-", " ")] = _spec
        _SPEC_WORD[_x] = _spec


def _norm(text: str) -> str:
    t = text.lower().replace("&", " and ")
    t = re.sub(r"[^a-z0-9' ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _tokens(text: str) -> List[str]:
    return [w for w in _norm(text).split() if w not in _STOP and len(w) > 1]


def _stem(w: str) -> str:
    for suf in ("ing", "es", "s", "ed"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


# ---------------------------------------------------------------- index (built once at import)
_PHRASES = [(spec, ph, _norm(ph)) for spec, phs in data.SYMPTOMS.items() for ph in phs]
_DOC_TOKENS = [[_stem(t) for t in _tokens(p[2])] or [p[2]] for p in _PHRASES]
_DF = Counter(t for toks in _DOC_TOKENS for t in set(toks))
_N = len(_PHRASES)
_IDF = {t: math.log((1 + _N) / (1 + c)) + 1 for t, c in _DF.items()}
_VOCAB = sorted({w for _, _, p in _PHRASES for w in p.split() if len(w) >= 5})


def _vec(tokens: List[str]) -> Dict[str, float]:
    tf = Counter(t for t in tokens if t in _IDF)
    v = {t: c * _IDF[t] for t, c in tf.items()}
    n = math.sqrt(sum(x * x for x in v.values())) or 1.0
    return {t: x / n for t, x in v.items()}


_DOC_VECS = [_vec(t) for t in _DOC_TOKENS]


def match_specialty_word(text: str) -> Optional[str]:
    """User named a doctor type ("cardiologist", "skin doctor"). Exact, then typo-tolerant."""
    t = _norm(text)
    for key, spec in _SPEC_WORD.items():
        if " " in key and re.search(rf"\b{re.escape(key)}s?\b", t):
            return spec
    for short in ("ent", "gp", "ob gyn"):
        if re.search(rf"\b{short}\b", t):
            return _SPEC_WORD.get(short) or _SPEC_WORD.get(short.replace(" ", "-"))
    toks = [w for w in t.split() if len(w) >= 4]
    for w in toks:
        if w in _SPEC_WORD:
            return _SPEC_WORD[w]
    for w in toks:
        close = difflib.get_close_matches(w, [k for k in _SPEC_WORD if " " not in k], n=1, cutoff=0.8)
        if close and w not in _STOP:
            return _SPEC_WORD[close[0]]
    return None


def red_flag(text: str) -> Optional[Dict[str, str]]:
    t = _norm(text).replace("can't", "cant")
    raw = text.lower()
    for pat, level, head, advice in data.RED_FLAGS:
        if re.search(pat, raw) or re.search(pat, t):
            return {"level": level, "headline": head, "advice": advice}
    return None


def score(text: str) -> List[Dict[str, Any]]:
    """Ranked specialties with the phrases that matched."""
    t = " " + _norm(text) + " "
    scores: Dict[str, float] = {}
    matched: Dict[str, List[str]] = {}
    # 2. exact phrase dictionary
    for spec, ph, nph in _PHRASES:
        pat = " " + nph + " "
        hit = pat in t or (" " + nph + "s ") in t or (" " + nph + "es ") in t
        if hit:
            words = len(nph.split())
            w = (1.0 + words * 1.2) * (data.GENERAL_FALLBACK_WEIGHT if spec == "general" else 1.0)
            scores[spec] = scores.get(spec, 0) + w
            matched.setdefault(spec, []).append(ph)
    # 3. TF-IDF similarity for wording that differs from the dictionary
    q = _vec([_stem(x) for x in _tokens(text)])
    if q:
        best: Dict[str, tuple] = {}
        for (spec, ph, _), dv in zip(_PHRASES, _DOC_VECS):
            sim = sum(wt * dv.get(tok, 0.0) for tok, wt in q.items())
            if sim >= 0.45 and (spec not in best or sim > best[spec][0]):
                best[spec] = (sim, ph)
        for spec, (sim, ph) in best.items():
            scores[spec] = scores.get(spec, 0) + sim * 2.0 * (data.GENERAL_FALLBACK_WEIGHT if spec == "general" else 1.0)
            if ph not in matched.get(spec, []):
                matched.setdefault(spec, []).append(ph)
    # 4. fuzzy single words (typos)
    if not scores:
        for w in _norm(text).split():
            if len(w) >= 5 and w not in _VOCAB:
                close = difflib.get_close_matches(w, _VOCAB, n=1, cutoff=0.82)
                if close:
                    for spec, ph, nph in _PHRASES:
                        if close[0] in nph.split():
                            scores[spec] = scores.get(spec, 0) + 1.2
                            matched.setdefault(spec, []).append(ph)
                            break
    # child cue pushes common complaints to pediatrics
    if re.search(r"\b(my (son|daughter|child|kid|baby|toddler|infant)|\d+ (month|year)s? old (boy|girl|baby|child)|newborn|infant)\b", t):
        scores["pediatrics"] = scores.get("pediatrics", 0) + 3.5
    out = [{"specialty": s, "label": data.SPECIALTIES[s][0], "score": round(v, 2), "matched": matched.get(s, [])[:4]}
           for s, v in sorted(scores.items(), key=lambda kv: -kv[1])]
    return out


def triage(text: str, use_llm: bool = True) -> Dict[str, Any]:
    """Full triage result. `method` tells the UI how the specialty was found."""
    flag = red_flag(text)
    named = match_specialty_word(text)
    cands = score(text)
    method, spec, conf = "none", None, 0.0
    if cands:
        top = cands[0]
        margin = top["score"] - (cands[1]["score"] if len(cands) > 1 else 0)
        conf = min(1.0, top["score"] / 4.0)
        spec, method = top["specialty"], "dictionary"
        if top["score"] < 2.2 or margin < 0.8:
            conf = min(conf, 0.5)
    if named:                          # an explicit doctor type beats symptom guessing
        spec, method, conf = named, "named", 1.0
    ai_note = None
    if (conf < 0.6) and use_llm and not named:
        raw = llm.chat(
            "You route hospital patients to a specialty. Reply ONLY with JSON: "
            '{"specialty": one of ' + ",".join(f'"{k}"' for k in data.SPECIALTIES) + ' or null, '
            '"symptoms": [short normalized symptom phrases], "urgency": "routine"|"urgent"|"emergency"}. '
            "Never diagnose. If unsure choose \"general\".",
            text, json_mode=True, max_tokens=120)
        j = llm.parse_json(raw)
        if j and j.get("specialty") in data.SPECIALTIES:
            spec, method, conf = j["specialty"], "ai", 0.8
            ai_note = ", ".join(str(x) for x in (j.get("symptoms") or [])[:4]) or None
            if j.get("urgency") == "emergency" and not flag:
                flag = {"level": "urgent", "headline": "Should be seen soon", "advice": "We will prioritise the earliest available slot."}
            if not any(c["specialty"] == spec for c in cands):
                cands.insert(0, {"specialty": spec, "label": data.SPECIALTIES[spec][0], "score": 3.0, "matched": [ai_note] if ai_note else []})
    if spec is None and cands:
        spec, method = cands[0]["specialty"], "dictionary"
    return {"specialty": spec, "label": data.SPECIALTIES[spec][0] if spec else None, "method": method, "confidence": round(conf, 2),
            "candidates": cands[:3], "urgency": flag, "ai_symptoms": ai_note}
