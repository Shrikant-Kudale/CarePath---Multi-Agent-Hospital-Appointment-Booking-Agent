"""The eight CarePath agents.

  IntentAgent        understands the request, applies the medical-advice guardrail
  DoctorSearchAgent  symptoms -> specialty (dictionary, similarity, optional AI) and doctor lookup
  AvailabilityAgent  scans calendars and picks the day to negotiate on
  DoctorAgent        one per doctor; owns that calendar and bids (Contract Net Protocol, FIPA-ACL)
  ManagerAgent       auctioneer: calls for proposals, ranks bids with patient memory, awards the contract
  BookingAgent       atomic slot reservation with read-back verification
  RetryAgent         conflict recovery, next-best proposal, waitlist
  NotificationAgent  confirmation / waitlist messages (phone masked)

Dates, filtering, ranking and booking are deterministic Python. A language model is only a fallback for language.
"""
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from . import data, triage
from .store import Store, to_min, fmt_min

ENGLISH_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
LANGS = ["hindi", "english", "marathi", "tamil", "telugu", "kannada", "malayalam", "bengali", "gujarati", "urdu", "punjabi", "konkani"]


def pretty_time(t: str) -> str:
    h, m = int(t[:2]), int(t[3:])
    return f"{(h + 11) % 12 + 1}:{m:02d} {'PM' if h >= 12 else 'AM'}"


def pretty_day(day: str, today: str) -> str:
    d = date.fromisoformat(day)
    diff = (d - date.fromisoformat(today)).days
    base = d.strftime("%a, %d %b")
    return "today" if diff == 0 else "tomorrow" if diff == 1 else base


@dataclass
class ACL:
    """FIPA-ACL style message used in the Contract Net Protocol."""
    performative: str  # cfp, propose, refuse, accept-proposal, reject-proposal
    sender: str
    receiver: str
    content: Dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        return f"({self.performative} :sender {self.sender} :receiver {self.receiver} :content {self.content})"


# ===================================================================== 1. IntentAgent
class IntentAgent:
    name = "IntentAgent"
    _advice = re.compile(data.MEDICAL_ADVICE_PATTERN, re.I)

    def guardrail(self, text: str) -> bool:
        """True when the user asks for a diagnosis or prescription (not allowed: we book doctors, we do not give medical advice)."""
        return bool(self._advice.search(text))

    def _parse_day(self, t: str, store: Store) -> Optional[str]:
        today = store.now().date()
        if re.search(r"\bday after( tomorrow)?\b|\bovermorrow\b", t):
            return (today + timedelta(days=2)).isoformat()
        if re.search(r"\btomorrow\b|\btmrw\b|\btmr\b", t):
            return (today + timedelta(days=1)).isoformat()
        if re.search(r"\btoday\b|\btonight\b|\bthis (morning|afternoon|evening)\b|\bright now\b|\basap\b|\bnow\b", t):
            return today.isoformat()
        m = re.search(r"\b(20\d\d)-(\d\d)-(\d\d)\b", t)
        if m:
            try:
                return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
            except ValueError:
                pass
        m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", t) or \
            re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?\b", t)
        if m:
            a, b = m.groups()
            day, mon = (int(a), MONTHS[b]) if a.isdigit() else (int(b), MONTHS[a])
            try:
                d = date(today.year, mon, day)
                if d < today:
                    d = date(today.year + 1, mon, day)
                return d.isoformat()
            except ValueError:
                pass
        m = re.search(r"\b(?:next\s+|on\s+|this\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tues?|wed|thu(?:rs?)?|fri|sat|sun)\b", t)
        if m:
            idx = next(i for i, d in enumerate(ENGLISH_DAYS) if d.startswith(m[1][:3]))
            delta = (idx - today.weekday()) % 7 or 7          # the next such weekday, never today
            return (today + timedelta(days=delta)).isoformat()
        if re.search(r"\bnext week\b", t):
            return (today + timedelta(days=7 - today.weekday())).isoformat()
        return None

    def _parse_times(self, t: str) -> Tuple[str, str, bool, Optional[str]]:
        after, before, strict, part = "00:00", "23:59", False, None

        def hhmm(h, mi, ap):
            h = int(h)
            if ap:
                h = h % 12 + (12 if ap == "pm" else 0)
            elif h < 8:                       # "after 3" almost always means 3 PM at a hospital
                h += 12
            return f"{h:02d}:{mi or '00'}"
        tm = r"(\d{1,2})(?:[:.](\d\d))?\s*(am|pm)?"
        m = re.search(rf"\bafter\s+{tm}", t)
        if m:
            after, strict = hhmm(*m.groups()), True
        m = re.search(rf"\b(?:before|by|until)\s+{tm}", t)
        if m:
            before = hhmm(*m.groups())
        m = re.search(rf"\b(?:at|around|about)\s+{tm}(?!\s*(?:years?|yrs|months?|days?))", t)
        if m and (m[3] or m[2] or int(m[1]) >= 5) and after == "00:00":
            after = hhmm(*m.groups())
        for word, (a, b) in {"morning": ("09:00", "12:00"), "afternoon": ("12:00", "17:00"), "evening": ("16:00", "20:00"),
                             "tonight": ("17:00", "20:00"), "lunch": ("12:00", "14:00")}.items():
            if re.search(rf"\b{word}\b", t):
                part = word
                after = max(after, a) if after != "00:00" else a
                before = min(before, b) if before != "23:59" else b
                break
        return after, before, strict, part

    def parse(self, text: str, store: Store) -> Dict[str, Any]:
        t = " " + text.lower().replace("’", "'") + " "
        day = self._parse_day(t, store)
        after, before, strict, part = self._parse_times(t)
        # doctor named in the request ("with Dr. Rao", "Dr Mehta")
        named_docs = []
        for m in re.finditer(r"\bdr\.?\s+([a-z]+)", t):
            tok = m[1]
            named_docs += [d["id"] for d in store.doctors.values() if tok in d["name"].lower().replace("dr. ", "").split()]
        who = r"(doctor|dr|physician|specialist|surgeon|dentist|\w+ologist|\w+ician|\w+ist)"
        gender = "F" if re.search(rf"\b(female|woman|lady)\s+{who}\b", t) else \
                 "M" if re.search(rf"\b(male|man)\s+{who}\b", t) else None
        lang = next((l for l in LANGS if re.search(rf"\b{l}[- ](speaking|speaker)|\bspeaks? {l}\b|\bin {l}\b|\b{l} speaking\b", t)), None)
        spec = triage.match_specialty_word(text)
        urgent = bool(re.search(r"\b(urgent|urgently|emergency|asap|immediately|as soon as possible|right away)\b", t))
        return {
            "specialty": spec, "text": text.strip(), "day": day, "day_explicit": day is not None, "after": after, "before": before,
            "strict_after": strict, "part": part, "doctor_ids": sorted(set(named_docs)) or None, "gender": gender,
            "language": lang.title() if lang else None, "urgent": urgent,
            "earliest": bool(re.search(r"\bearliest|soonest|first available|asap\b", t)),
        }

    def describe(self, it: Dict[str, Any], store: Store) -> str:
        bits = []
        if it.get("day"):
            bits.append(pretty_day(it["day"], store.today()))
        if it.get("part"):
            bits.append(it["part"])
        if it["after"] != "00:00" and not it.get("part"):
            bits.append(("after " if it["strict_after"] else "from ") + pretty_time(it["after"]))
        if it["before"] != "23:59" and not it.get("part"):
            bits.append("before " + pretty_time(it["before"]))
        if it.get("gender"):
            bits.append("female doctor" if it["gender"] == "F" else "male doctor")
        if it.get("language"):
            bits.append(it["language"] + " speaking")
        return " · ".join(bits) or "earliest available"


# ===================================================================== 2. DoctorSearchAgent
class DoctorSearchAgent:
    name = "DoctorSearchAgent"

    def resolve(self, intent: Dict[str, Any], store: Store, use_ai: bool = True) -> Dict[str, Any]:
        """Decide the specialty. Named doctor > named doctor type > symptoms (dictionary / similarity / AI)."""
        if intent.get("doctor_ids"):
            d = store.doctors[intent["doctor_ids"][0]]
            return {"specialty": d["specialty"], "method": "doctor", "urgency": triage.red_flag(intent["text"]), "candidates": []}
        t = triage.triage(intent["text"], use_llm=use_ai)
        if intent.get("specialty"):
            t["specialty"], t["method"] = intent["specialty"], "named"
            t["label"] = data.SPECIALTIES[t["specialty"]][0]
        return t

    def doctors_for(self, spec: str, intent: Dict[str, Any], store: Store) -> List[dict]:
        docs = store.doctors_by_specialty(spec)
        if intent.get("doctor_ids"):
            docs = [d for d in docs if d["id"] in intent["doctor_ids"]] or docs
        return docs


# ===================================================================== 3. AvailabilityAgent
class AvailabilityAgent:
    name = "AvailabilityAgent"
    MAX_DAYS_AFTER = 2     # when the patient asked for a specific day we may look at most two days later (and say so)
    SEARCH_AHEAD = 7       # when no day was asked for, look a week ahead

    @staticmethod
    def eligible(d: dict, intent: Dict[str, Any]) -> bool:
        if intent.get("gender") and d["gender"] != intent["gender"]:
            return False
        if intent.get("language") and intent["language"] not in d["languages"]:
            return False
        return True

    def scan(self, spec: str, intent: Dict[str, Any], store: Store, doctors: List[dict]) -> Dict[str, Any]:
        docs = [d for d in doctors if self.eligible(d, intent)]
        start = intent.get("day") or store.today()
        span = self.MAX_DAYS_AFTER if intent.get("day_explicit") else self.SEARCH_AHEAD
        tried = []
        for n in range(span + 1):
            day = store.day_offset(n, start)
            slots = [(d, s) for d in docs for s in store.open_slots(d["id"], day, intent["after"], intent["before"], intent["strict_after"])]
            tried.append({"day": day, "open": len(slots)})
            if slots:
                return {"day": day, "open_slots": len(slots), "doctors": len({d["id"] for d, _ in slots}), "tried": tried,
                        "relaxed": bool(intent.get("day_explicit") and day != start), "eligible": len(docs)}
        return {"day": None, "open_slots": 0, "doctors": 0, "tried": tried, "relaxed": False, "eligible": len(docs)}


# ===================================================================== 4. DoctorAgent
class DoctorAgent:
    """Autonomous agent for one doctor. Owns that calendar and answers a call for proposals."""

    def __init__(self, doc: dict, store: Store):
        self.doc, self.store = doc, store
        self.id, self.name = doc["id"], doc["name"]
        self.label = "dr_" + doc["name"].split()[-1].lower()

    def handle(self, msg: ACL) -> ACL:
        if msg.performative != "cfp":
            return ACL("refuse", self.label, msg.sender, {"reason": "unsupported performative"})
        c = msg.content
        if not AvailabilityAgent.eligible(self.doc, c):
            return ACL("refuse", self.label, msg.sender, {"reason": "does not match preference", "doctor": self.name})
        slots = self.store.open_slots(self.id, c["day"], c["after"], c["before"], c.get("strict_after", False))
        if not slots:
            return ACL("refuse", self.label, msg.sender, {"reason": "no free slot", "doctor": self.name})
        s = slots[0]
        return ACL("propose", self.label, msg.sender, {
            "slot_id": s["id"], "time": s["time"], "day": s["day"], "doctor": self.name, "doctor_id": self.id,
            "slots": [{"id": x["id"], "time": x["time"]} for x in slots[:6]]})


# ===================================================================== 5. ManagerAgent
def memory_score(store: Store, pid: int, doc: dict) -> int:
    """+2 preferred doctor, +1 per past acceptance (max 3), -2 per past rejection."""
    acc, rej = store.feedback_counts(pid, doc["id"])
    score = min(acc, 3) - 2 * rej
    if store.memory(pid).get("preferred_doctor") == doc["name"]:
        score += 2
    return score


def rank_bids(bids: List[Dict[str, Any]], window: int, label: str) -> List[Dict[str, Any]]:
    """Inside the tolerance window patient memory decides; outside it, strictly earliest wins."""
    if not bids:
        return []
    earliest = min(b["minutes"] for b in bids)
    for b in bids:
        b["in_window"] = b["minutes"] - earliest <= window
    bids.sort(key=lambda b: (0, -b["mem"], b["minutes"], -b["rating"]) if b["in_window"] else (1, 0, b["minutes"], -b["rating"]))
    for i, b in enumerate(bids):
        diff = b["minutes"] - earliest
        if i == 0:
            if diff == 0:
                b["why"] = f"Earliest slot across {len(bids)} {label} doctors" + (" and you have seen this doctor before" if b["mem"] > 0 else "")
            else:
                b["why"] = f"{diff} min after the earliest slot, but preferred from your visit history"
        else:
            b["why"] = f"Alternative: {b['doctor']} at {pretty_time(b['time'])}" + (f" (+{diff} min)" if diff else "")
    return bids


class ManagerAgent:
    label = "manager"

    def __init__(self, store: Store, window: int = 60):
        self.store, self.window = store, window

    def contract_net(self, spec: str, day: str, intent: Dict[str, Any], pid: int, doctors: List[dict]) -> Tuple[List[dict], List[str], List[dict]]:
        """Returns (ranked bids, FIPA-ACL log, per-doctor outcome rows for the UI)."""
        log, bids, rows = [], [], []
        label = data.SPECIALTIES[spec][0]
        for d in doctors:
            ag = DoctorAgent(d, self.store)
            cfp = ACL("cfp", self.label, ag.label, {"task": "book", "day": day, "after": intent["after"], "before": intent["before"],
                                                    "strict_after": intent["strict_after"], "gender": intent.get("gender"),
                                                    "language": intent.get("language")})
            reply = ag.handle(cfp)
            log += [str(cfp), str(reply)]
            if reply.performative == "propose":
                c = reply.content
                bids.append({"doctor_id": d["id"], "doctor": d["name"], "specialty": spec, "specialty_label": label, "slot_id": c["slot_id"],
                             "time": c["time"], "day": day, "minutes": to_min(c["time"]), "slots": c["slots"], "mem": memory_score(self.store, pid, d),
                             "label": ag.label, "fee": d["fee"], "rating": d["rating"], "room": d["room"], "qualification": d["qualification"],
                             "experience": d["experience"], "languages": d["languages"], "gender": d["gender"]})
                rows.append({"doctor": d["name"], "status": "propose", "time": c["time"]})
            else:
                rows.append({"doctor": d["name"], "status": "refuse", "reason": reply.content.get("reason")})
        window = 0 if intent.get("urgent") else self.window
        ranked = rank_bids(bids, window, label)
        if ranked:
            log.append(str(ACL("accept-proposal", self.label, ranked[0]["label"], {"slot_id": ranked[0]["slot_id"]})))
            log += [str(ACL("reject-proposal", self.label, b["label"], {"reason": "not awarded"})) for b in ranked[1:]]
        return ranked, log, rows


# ===================================================================== 6. BookingAgent
class BookingAgent:
    name = "BookingAgent"

    def execute(self, store: Store, bid: Dict[str, Any], slot_id: str, pid: int, reason: str, simulate_conflict: bool = False) -> Dict[str, Any]:
        s = store.slots.get(slot_id)
        if not s or s["doctor_id"] != int(bid["doctor_id"]):
            return {"ok": False, "reason": "slot does not belong to this doctor"}
        if simulate_conflict:
            store.simulate_conflict(slot_id)       # demo: another patient grabs the slot first
        res = store.book_slot(slot_id, pid, reason, source="agent")
        if res["ok"]:
            res["fee"] = store.doctors[s["doctor_id"]]["fee"]
            res["room"] = store.doctors[s["doctor_id"]]["room"]
        return res


# ===================================================================== 7. RetryAgent
class RetryAgent:
    name = "RetryAgent"
    max_attempts = 3

    def next_best(self, store: Store, bids: List[Dict[str, Any]], pid: int, window: int, drop_doctor: Optional[int] = None,
                  drop_slot: Optional[str] = None) -> List[Dict[str, Any]]:
        """Drop the rejected doctor / taken slot, re-verify the remaining slots live, and re-rank."""
        out = []
        for b in bids:
            if drop_doctor is not None and b["doctor_id"] == drop_doctor:
                continue
            free = []
            for s in b.get("slots", []):
                sl = store.slots.get(s["id"])
                if sl and sl["booked"] == 0 and s["id"] != drop_slot:
                    free.append(s)
            if not free:
                continue
            nb = dict(b, slots=free, slot_id=free[0]["id"], time=free[0]["time"], minutes=to_min(free[0]["time"]))
            out.append(nb)
        return rank_bids(out, window, bids[0]["specialty_label"] if bids else "")

    def waitlist(self, store: Store, pid: int, spec: str, day: Optional[str]) -> dict:
        return store.add_waitlist(pid, spec, day or store.today())


# ===================================================================== 8. NotificationAgent
class NotificationAgent:
    name = "NotificationAgent"

    def confirmation(self, store: Store, pid: int, bid: Dict[str, Any], res: Dict[str, Any]) -> Dict[str, Any]:
        p = store.get_patient(pid)
        first = (p.get("name") or "there").split()[0]
        msg = (f"Hi {first}, your {bid['specialty_label']} appointment with {bid['doctor']} is confirmed for "
               f"{pretty_day(res['day'], store.today())}, {pretty_time(res['time'])} at room {res.get('room')}. "
               f"Ref CP-{res['appointment_id']:05d}. Please arrive 10 minutes early.")
        return store.notify(pid, msg, kind="confirmation")

    def waitlisted(self, store: Store, pid: int, label: str) -> Dict[str, Any]:
        p = store.get_patient(pid)
        first = (p.get("name") or "there").split()[0]
        return store.notify(pid, f"Hi {first}, no {label} slot is free right now. You are on the waitlist and we will message you "
                                 f"the moment one opens.", kind="waitlist")
