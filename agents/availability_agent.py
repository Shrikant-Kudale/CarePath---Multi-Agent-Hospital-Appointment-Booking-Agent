"""AvailabilityAgent: Responsible for slot availability queries and calendar management."""
from typing import List, Dict, Any, Optional
import db


class AvailabilityAgent:
    name = "AvailabilityAgent"

    def get_available_slots(self, doctor_id: int, day: str, after: str = "00:00") -> List[Dict[str, Any]]:
        """Retrieve available unbooked slots for a doctor after a specified time."""
        return db.get_slots(doctor_id, day, after)

    def check_slot_open(self, slot_id: int) -> bool:
        """Check if a specific slot is currently unbooked in database."""
        db_inst = db.get_db()
        doc = db_inst["slots"].find_one({"id": int(slot_id), "booked": 0})
        return doc is not None
