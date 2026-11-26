"""BookingAgent: Responsible for human approval execution, atomic database booking,
conflict simulation, and appointment creation.
"""
import time
from typing import Dict, Any, Optional
import db
try:
    import profiler
except ImportError:
    profiler = None


class BookingAgent:
    name = "BookingAgent"

    def execute_booking(
        self,
        bid: Dict[str, Any],
        patient_id: int,
        simulate_conflict: bool = False,
        conflict_used: bool = False,
        db_name: Optional[str] = None
    ) -> Dict[str, Any]:
        """Perform atomic booking of an awarded slot in MongoDB with read-back verification and profiling."""
        t0 = time.perf_counter()
        try:
            used = conflict_used
            slot_id = int(bid["slot_id"])

            if simulate_conflict and not used:
                db.simulate_conflict(slot_id, db_name=db_name)  # Another patient grabs slot first
                used = True

            res = db.book_slot(slot_id, patient_id, db_name=db_name)
            res["conflict_used"] = used
            return res
        finally:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if profiler is not None:
                try:
                    profiler.get_current_profiler().record_stage("booking", elapsed_ms)
                except Exception:
                    pass
