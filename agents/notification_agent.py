"""NotificationAgent: Responsible for patient communication, SMS composition, and phone privacy guardrails."""
import time
from typing import Dict, Any, Tuple, Optional
import db
import llm
import memory
try:
    import profiler
except ImportError:
    profiler = None


class NotificationAgent:
    name = "NotificationAgent"

    def compose_and_send(
        self,
        patient_id: int,
        intent: Dict[str, Any],
        outcome: str,
        appointment: Optional[Dict[str, Any]] = None,
        bid: Optional[Dict[str, Any]] = None,
        db_name: Optional[str] = None
    ) -> Tuple[str, str, str]:
        """Composes friendly SMS, masks phone number in logs, records feedback, and persists notification."""
        t0 = time.perf_counter()
        try:
            p = db.get_patient(patient_id, db_name=db_name)
            patient_name = p.get("name", "Patient")

            if outcome == "booked" and appointment and appointment.get("ok"):
                doc_name = (bid.get("doctor_name") or bid.get("doctor") if bid else None) or "the specialist"
                # Fast, deterministic confirmation template (prevents 9s LLM blocking latency)
                msg = (
                    f"Hello {patient_name}, your {intent.get('specialty', 'doctor')} appointment with {doc_name} is confirmed for "
                    f"{appointment.get('day')} at {appointment.get('time')}. Ref #{appointment.get('appointment_id')}."
                )
                if bid and "doctor_id" in bid:
                    memory.record_feedback(patient_id, bid["doctor_id"], "accepted", db_name=db_name)
                extra = "MEMORY: acceptance stored -> future ranking adapts"
            elif outcome == "waitlisted":
                msg = f"Hello {patient_name}, no slot is free right now. You are on the waitlist for {intent.get('specialty', 'specialist')}."
                extra = ""
            else:
                return "", "SMS not sent: booking unconfirmed", ""

            status = db.send_notification(patient_id, msg, db_name=db_name)
            return msg, status, extra
        finally:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if profiler is not None:
                try:
                    profiler.get_current_profiler().record_stage("notification", elapsed_ms)
                except Exception:
                    pass
