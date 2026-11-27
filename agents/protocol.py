"""Agent communication protocols, proposal schemas, and FIPA-ACL messages."""
from dataclasses import dataclass, field
from typing import Dict, Any, Optional


@dataclass
class ACL:
    performative: str  # cfp, propose, refuse, accept-proposal, reject-proposal, inform, query
    sender: str
    receiver: str
    content: Dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        return f"({self.performative} :sender {self.sender} :receiver {self.receiver} :content {self.content})"


def to_min(t: str) -> int:
    h, m = t.split(":")
    return int(h) * 60 + int(m)


@dataclass
class Proposal:
    """Standardized schema for doctor appointment proposals across all agents."""
    doctor_id: int
    doctor_name: str
    specialty: str
    slot_id: int
    day: str
    time: str
    why: str
    score: int = 0
    doctor: str = ""
    mem: int = 0
    in_window: bool = True
    minutes: int = 0
    label: str = ""

    def __post_init__(self):
        if not self.doctor:
            self.doctor = self.doctor_name
        if self.mem == 0 and self.score != 0:
            self.mem = self.score
        elif self.score == 0 and self.mem != 0:
            self.score = self.mem
        if self.minutes == 0 and self.time and ":" in self.time:
            try:
                self.minutes = to_min(self.time)
            except Exception:
                pass

    def to_dict(self) -> Dict[str, Any]:
        return {
            "doctor_id": int(self.doctor_id),
            "doctor_name": str(self.doctor_name),
            "doctor": str(self.doctor or self.doctor_name),
            "specialty": str(self.specialty),
            "slot_id": int(self.slot_id),
            "day": str(self.day),
            "time": str(self.time),
            "why": str(self.why),
            "score": int(self.score),
            "mem": int(self.mem),
            "in_window": bool(self.in_window),
            "minutes": int(self.minutes),
            "label": str(self.label)
        }


def standardize_proposal(
    p: Dict[str, Any],
    specialty: str = "",
    default_why: Optional[str] = None
) -> Dict[str, Any]:
    """Ensures a proposal dictionary strictly contains all required standardized fields.

    Fields guaranteed:
    - doctor_id (int)
    - doctor_name (str)
    - doctor (str, backward-compatibility alias)
    - specialty (str)
    - slot_id (int)
    - day (str)
    - time (str)
    - why (str)
    - score (int)
    - mem (int, backward-compatibility alias)
    - in_window (bool)
    - minutes (int)
    - label (str)
    """
    doc_name = p.get("doctor_name") or p.get("doctor", "Specialist")
    time_str = str(p.get("time", "00:00"))
    
    mins = p.get("minutes")
    if mins is None:
        try:
            mins = to_min(time_str)
        except Exception:
            mins = 0
    else:
        mins = int(mins)

    score_val = p.get("score")
    if score_val is None:
        score_val = p.get("mem", 0)
    score_val = int(score_val)

    spec = str(p.get("specialty") or specialty or "general")
    
    why_text = p.get("why")
    if not why_text or not str(why_text).strip():
        if default_why:
            why_text = default_why
        else:
            why_text = f"Available {spec} appointment with {doc_name} at {time_str}."

    prop = Proposal(
        doctor_id=int(p.get("doctor_id", 0)),
        doctor_name=str(doc_name),
        doctor=str(doc_name),
        specialty=spec,
        slot_id=int(p.get("slot_id", 0)),
        day=str(p.get("day", "")),
        time=time_str,
        why=str(why_text),
        score=score_val,
        mem=score_val,
        in_window=bool(p.get("in_window", True)),
        minutes=mins,
        label=str(p.get("label", ""))
    )
    return prop.to_dict()

