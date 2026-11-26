"""DoctorAgent: Autonomous agent representing an individual doctor.

Owns its calendar and schedule. Evaluates Contract Net Protocol CFPs
and decides whether to propose a free slot or refuse the task.
"""
import time
from typing import Dict, Any, Optional
from agents.protocol import ACL
import db
try:
    import profiler
except ImportError:
    profiler = None


class DoctorAgent:
    def __init__(self, doc: Dict[str, Any], db_name: Optional[str] = None):
        self.id = int(doc["id"])
        self.name = doc["name"]
        self.specialty = doc["specialty"]
        self.label = "dr_" + doc["name"].split()[-1].lower()
        self.db_name = db_name

    def handle(self, msg: ACL) -> ACL:
        """Handle incoming FIPA-ACL messages (specifically cfp)."""
        if msg.performative == "cfp":
            day = msg.content.get("day")
            after = msg.content.get("after", "00:00")
            strict_after = msg.content.get("strict_after", False)
            # Query calendar slots for this doctor
            t0 = time.perf_counter()
            try:
                slots = db.get_slots(self.id, day, after, strict_after=strict_after, db_name=self.db_name)
            finally:
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                if profiler is not None:
                    try:
                        profiler.get_current_profiler().record_stage("availability_check", elapsed_ms)
                    except Exception:
                        pass
            if not slots:
                return ACL("refuse", self.label, msg.sender, {
                    "reason": "no free slot",
                    "doctor_id": self.id,
                    "doctor": self.name
                })
            s = slots[0]
            return ACL("propose", self.label, msg.sender, {
                "slot_id": s["id"],
                "doctor_id": self.id,
                "doctor": self.name,
                "time": s["time"],
                "day": s["day"]
            })

        return ACL("refuse", self.label, msg.sender, {"reason": "unsupported performative"})
