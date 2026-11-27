"""IntentAgent: Responsible for understanding user requests, detecting medical advice guardrails,
parsing intent parameters, and performing gap analysis.
"""
import difflib
import json
import re
import time
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple

import db
import llm
try:
    import profiler
except ImportError:
    profiler = None

SPECIALTIES = ["cardiology", "neurology", "dermatology", "orthopedics", "pediatrics", "general"]
SYN = {}
for _spec, _words in {
    "cardiology": "cardiology cardiologist cardiologists cardiac heart",
    "neurology": "neurology neurologist neurologists brain",
    "dermatology": "dermatology dermatologist dermatologists skin",
    "orthopedics": "orthopedics orthopedic orthopaedic orthopedist bone bones",
    "pediatrics": "pediatrics pediatric paediatrics paediatric pediatrician paediatrician pediatrist child children kids",
    "general": "general physician",
}.items():
    for _w in _words.split():
        SYN[_w] = _spec

MEDICAL_ADVICE = re.compile(
    r"\b(do i have|diagnos\w*|what medicine|which medicine|prescri\w*|dosage|am i having|"
    r"is it a heart attack|treatment for)\b",
    re.I
)


class IntentAgent:
    name = "IntentAgent"

    def check_guardrails(self, user_text: str) -> bool:
        """Check if user text asks for medical advice/diagnosis, which is prohibited."""
        return bool(MEDICAL_ADVICE.search(user_text))

    def find_specialty(self, text: str) -> Optional[str]:
        """Exact keyword first, then fuzzy match so typos like 'cardeologist' still work."""
        t0 = time.perf_counter()
        res = None
        try:
            toks = [t for t in re.findall(r"[a-z]+", text.lower()) if len(t) >= 4]
            for t in toks:
                if t in SYN:
                    res = SYN[t]
                    return res
            for t in toks:
                close = difflib.get_close_matches(t, SYN.keys(), n=1, cutoff=0.78)
                if close:
                    res = SYN[close[0]]
                    return res
            return None
        finally:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if profiler is not None:
                try:
                    profiler.get_current_profiler().record_stage("specialty_id", elapsed_ms)
                except Exception:
                    pass

    def rule_parse(self, text: str) -> Dict[str, Any]:
        t = text.lower()
        spec = self.find_specialty(text)
        m = re.search(r"(?<![\d.:])(\d{1,2})(?:[:.](\d\d))?\s*(am|pm)\b", t)
        after = None
        if m:
            h = int(m.group(1)) % 12 + (12 if m.group(3) == "pm" else 0)
            after = f"{h:02d}:{m.group(2) or '00'}"
        off = 2 if "day after" in t else 0 if "today" in t else 1
        strict_after = bool(re.search(r"\bafter\b", t))
        return {
            "specialty": spec,
            "after": after,
            "strict_after": strict_after,
            "offset": off,
            "symptoms": None if spec else text
        }

    def parse_intent(self, text: str) -> Dict[str, Any]:
        """Extract intent with rules + LLM hybrid parsing.

        Uses fast deterministic parsing when parameters are clear; calls Ollama LLM
        when input is ambiguous or requires natural-language entity extraction.
        """
        intent = self.rule_parse(text)
        src = "rules (fast)"

        # Only invoke LLM if required information cannot be determined by rules/symptoms
        # If symptoms and time are already extracted, gap_node's RAG will resolve specialty instantly
        needs_llm = (not intent.get("specialty") and not intent.get("symptoms") and not self.check_guardrails(text)) or (not intent.get("after"))
        if needs_llm and llm.CONFIG["use_llm"]:
            t0 = time.perf_counter()
            raw = llm.chat(
                'Extract a hospital booking request. Reply ONLY JSON with keys: specialty (one of '
                '"cardiology","neurology","dermatology","orthopedics","pediatrics","general" or null), '
                'after_time ("HH:MM" 24h or null), symptoms (string or null).',
                text,
                json_mode=True,
                num_predict=64
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if profiler is not None:
                try:
                    profiler.get_current_profiler().record_stage("llm_parsing", elapsed_ms)
                except Exception:
                    pass

            if raw:
                try:
                    j = json.loads(raw)
                    if not intent["specialty"] and j.get("specialty") in SPECIALTIES:
                        intent["specialty"], intent["symptoms"] = j["specialty"], None
                    if not intent["after"] and re.fullmatch(r"\d\d:\d\d", str(j.get("after_time") or "")):
                        intent["after"] = j["after_time"]
                    if not intent["specialty"] and j.get("symptoms"):
                        intent["symptoms"] = j["symptoms"]
                    src = "LLM + rules"
                except (ValueError, AttributeError):
                    pass

        intent["after"] = intent["after"] or "09:00"
        intent["day"] = db.day_offset(intent["offset"])
        if intent["offset"] == 0:
            now = datetime.now().strftime("%H:%M")
            intent["after"] = max(intent["after"], now)
        intent["source"] = src
        return intent

    def check_gaps(self, intent: Dict[str, Any], patient_id: int, db_name: Optional[str] = None) -> List[str]:
        """Identify missing mandatory parameters (specialty, phone)."""
        missing = []
        if not intent.get("specialty"):
            missing.append("specialty")
        patient = db.get_patient(patient_id, db_name=db_name)
        if not patient or not patient.get("phone"):
            missing.append("phone")
        return missing
