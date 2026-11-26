"""RetryAgent: Responsible for conflict resolution, failover to subsequent bids, and waitlist fallback."""
from typing import List, Dict, Any, Optional
from agents.protocol import standardize_proposal
import db


class RetryAgent:
    name = "RetryAgent"
    max_attempts = 3

    def can_retry(self, attempts: int, remaining_bids: List[Dict[str, Any]]) -> bool:
        """Check if bounded retry loop can continue."""
        return attempts < self.max_attempts and len(remaining_bids) > 1

    def next_best_proposal(
        self,
        bids: List[Dict[str, Any]],
        rejected_doctor: Optional[str] = None,
        specialty: Optional[str] = None,
        failed_slot_id: Optional[int] = None,
        db_name: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Discard current failed or rejected bid and return remaining sorted, verified bids."""
        if not bids or len(bids) <= 1:
            return []

        # Determine the slot to exclude (from failed_slot_id or the top bid)
        exclude_slot = failed_slot_id if failed_slot_id is not None else bids[0].get("slot_id")

        # Exclude the failed or rejected proposal
        candidate_bids = [b for b in bids[1:] if b.get("slot_id") != exclude_slot]
        if rejected_doctor:
            candidate_bids = [
                b for b in candidate_bids
                if (b.get("doctor_name") or b.get("doctor")) != rejected_doctor
            ]

        # Verify remaining availability in MongoDB if db_name or default db is accessible
        db_inst = db.get_db(db_name)
        available_bids = []
        for b in candidate_bids:
            s_id = b.get("slot_id")
            if s_id is not None:
                slot_doc = db_inst["slots"].find_one({"id": int(s_id)})
                if slot_doc and slot_doc.get("booked", 0) == 0:
                    available_bids.append(b)
            else:
                available_bids.append(b)

        if not available_bids:
            return []

        # Choose the next earliest valid option among available bids
        available_bids.sort(key=lambda x: x.get("minutes", 999999))

        standardized = []
        for i, b in enumerate(available_bids):
            doc = b.get("doctor_name") or b.get("doctor", "Specialist")
            spec = b.get("specialty") or specialty or "appointment"
            time_str = b.get("time", "")

            # For the immediate next proposal, craft an explicit alternative explanation
            if i == 0:
                if rejected_doctor:
                    why_text = f"Next earliest available {spec} after rejected proposal from {rejected_doctor}."
                else:
                    why_text = f"Next earliest available {spec} slot with {doc} at {time_str}."
            else:
                why_text = f"Alternative {spec} slot with {doc} at {time_str}."

            b_copy = dict(b)
            b_copy["why"] = why_text
            standardized.append(standardize_proposal(b_copy, specialty=spec, default_why=why_text))

        return standardized

    def place_on_waitlist(self, patient_id: int, specialty: str, day: str, db_name: Optional[str] = None):
        """Add patient to the waitlist when all attempts or proposals are exhausted."""
        db.add_waitlist(patient_id, specialty, day, db_name=db_name)

