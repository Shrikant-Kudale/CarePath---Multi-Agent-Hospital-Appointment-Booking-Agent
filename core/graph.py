"""LangGraph workflow with separated Multi-Agent Architecture.

Deterministic work (dates, times, booking) is orchestrated across specialized agents:
  - IntentAgent: Guardrail detection & slot/intent extraction
  - DoctorSearchAgent: Directory lookup & RAG specialty routing
  - ManagerAgent: Contract Net Protocol negotiation & memory-weighted bid evaluation
  - DoctorAgent: Autonomous calendar agents submitting proposals/refusals
  - BookingAgent: Atomic MongoDB reservation & double-booking protection
  - RetryAgent: Conflict recovery & bounded re-bidding
  - NotificationAgent: Privacy-preserving SMS notification & patient feedback adaptation
"""
import json
from typing import TypedDict, List, Dict, Any, Optional

from langgraph.graph import END, START, StateGraph

import agents
import db
import memory
import planner
import profiler

SPECIALTIES = ["cardiology", "neurology", "dermatology", "orthopedics", "pediatrics", "general"]

# Agent instances
intent_agent = agents.IntentAgent()
doctor_search_agent = agents.DoctorSearchAgent()
booking_agent = agents.BookingAgent()
retry_agent = agents.RetryAgent()
notification_agent = agents.NotificationAgent()


class S(TypedDict, total=False):
    user_text: str
    patient_id: int
    stage: str            # plan | execute | waitlist
    intent: dict
    missing: list
    bids: list
    outcome: str          # refused | need_info | awaiting_approval | booked | waitlisted | retry
    attempts: int
    conflict_used: bool
    simulate_conflict: bool
    window: int
    appointment: dict
    reply: str
    trace: list
    acl: list
    agent_sequence: list
    telemetry: dict
    db_name: str


def T(s, msg):
    return s.get("trace", []) + [msg]


def add_agent_seq(s, agent_name: str, action: str):
    seq = list(s.get("agent_sequence", []))
    seq.append({"agent": agent_name, "action": action})
    return seq


# ------------------------------------------------------------------ nodes
def intent_node(s):
    profiler.reset_profiler()
    if intent_agent.check_guardrails(s["user_text"]):
        return {
            "outcome": "refused",
            "agent_sequence": add_agent_seq(s, "IntentAgent", "Safety guardrail: medical advice refused"),
            "trace": T(s, "IntentAgent: Medical-advice request detected -> refused by safety guardrail"),
            "reply": "I can't give medical advice or diagnoses. I can book you with a doctor who can; "
                     "tell me the specialty or your symptoms. For emergencies call your local emergency number.",
            "telemetry": profiler.get_current_profiler().get_metrics()
        }
    it = intent_agent.parse_intent(s["user_text"])
    return {
        "intent": it,
        "agent_sequence": add_agent_seq(s, "IntentAgent", f"Parsed intent ({it['source']})"),
        "trace": T(s, f"IntentAgent ({it['source']}): {json.dumps(it)}"),
        "acl": [],
        "attempts": 0,
        "conflict_used": False
    }


def gap_node(s):
    it, tr = dict(s["intent"]), s.get("trace", [])
    agent_seq = s.get("agent_sequence", [])
    if not it["specialty"] and it["symptoms"]:
        spec, score, backend = doctor_search_agent.resolve_symptoms(it["symptoms"])
        if spec:
            it["specialty"] = spec
            agent_seq = agent_seq + [{"agent": "DoctorSearchAgent", "action": f"RAG resolved '{it['symptoms']}' to {spec}"}]
            tr = tr + [f"DoctorSearchAgent [RAG-{backend}]: symptoms '{it['symptoms']}' -> '{spec}' (similarity {score:.2f})"]

    missing = intent_agent.check_gaps(it, s["patient_id"], db_name=s.get("db_name"))
    tr = tr + [f"IntentAgent: Gap check identified missing fields = {missing or 'none'}"]
    if missing:
        q = (
            "Which specialty do you need (or what symptoms do you have)?"
            if "specialty" in missing
            else "I don't have your phone number for the confirmation. What is it?"
        )
        return {
            "intent": it,
            "missing": missing,
            "outcome": "need_info",
            "reply": q,
            "trace": tr,
            "agent_sequence": agent_seq + [{"agent": "IntentAgent", "action": f"Prompting for missing info: {missing}"}]
        }
    return {
        "intent": it,
        "missing": [],
        "trace": tr,
        "agent_sequence": agent_seq
    }


def cnp_node(s):
    """Planner node: ReAct planner calls tools, ManagerAgent negotiates via Contract Net Protocol."""
    it = dict(s["intent"])
    db_name = s.get("db_name")
    res = planner.run_planner(it, s["patient_id"], s.get("window", 60), db_name=db_name)
    tr = s.get("trace", []) + res["trace"]
    agent_seq = s.get("agent_sequence", []) + [
        {"agent": "ManagerAgent", "action": f"Executed Contract Net Protocol for {it['specialty']}"}
    ]
    if not res["bids"]:
        return {
            "bids": [],
            "acl": res["acl"],
            "agent_sequence": agent_seq,
            "trace": tr + ["ManagerAgent: No doctor slots available in the allowed range -> waitlist"]
        }

    b = res["bids"][0]
    note = ""
    if res["day"] != it["day"]:
        note = f"No {it['specialty']} slot on {it['day']} after {it['after']}, so I looked at {res['day']}. "
        it["day"] = res["day"]

    reply = f"{note}I found {b['doctor']} on {b['day']} at {b['time']} ({b['why']}). Shall I book it?"
    telemetry = profiler.get_current_profiler().get_metrics()
    return {
        "intent": it,
        "bids": res["bids"],
        "acl": res["acl"],
        "outcome": "awaiting_approval",
        "reply": reply,
        "trace": tr,
        "agent_sequence": agent_seq + [{"agent": "ManagerAgent", "action": f"Selected winning proposal: {b['doctor']} at {b['time']}"}],
        "telemetry": telemetry
    }


def book_node(s):
    bid = s["bids"][0]
    used = s.get("conflict_used", False)
    sim = s.get("simulate_conflict", False)
    db_name = s.get("db_name")

    res = booking_agent.execute_booking(bid, s["patient_id"], simulate_conflict=sim, conflict_used=used, db_name=db_name)
    used = res.get("conflict_used", used)

    if res.get("ok"):
        return {
            "appointment": res,
            "outcome": "booked",
            "conflict_used": used,
            "agent_sequence": add_agent_seq(s, "BookingAgent", f"Atomic booking confirmed & verified in MongoDB: appointment #{res['appointment_id']}"),
            "trace": T(s, f"BookingAgent: Confirmed {bid['doctor']} on {res['day']} at {res['time']} -> appointment #{res['appointment_id']}")
        }
    return {
        "outcome": "retry",
        "conflict_used": used,
        "attempts": s.get("attempts", 0) + 1,
        "agent_sequence": add_agent_seq(s, "BookingAgent", f"Atomic booking rejected ({res.get('reason')}): triggering retry"),
        "trace": T(s, f"BookingAgent: Atomic booking rejected ({res.get('reason')}) for {bid['doctor']} at {bid['time']}")
    }


def route_book(s):
    if s.get("outcome") == "booked":
        return "notify"
    if retry_agent.can_retry(s.get("attempts", 0), s.get("bids", [])):
        return "retry"
    return "waitlist"


def retry_node(s):
    it = s.get("intent", {})
    spec = it.get("specialty", "")
    db_name = s.get("db_name")
    failed_bid = s["bids"][0] if s.get("bids") else None
    failed_slot = failed_bid.get("slot_id") if failed_bid else None
    bids = retry_agent.next_best_proposal(
        s.get("bids", []),
        specialty=spec,
        failed_slot_id=failed_slot,
        db_name=db_name
    )
    next_doc = bids[0]["doctor"] if bids else "none"
    next_time = bids[0]["time"] if bids else ""
    return {
        "bids": bids,
        "agent_sequence": add_agent_seq(s, "RetryAgent", f"Fallback to next best proposal: {next_doc} at {next_time}"),
        "trace": T(s, f"RetryAgent: Slot conflict handled -> falling back to next proposal {next_doc} at {next_time}")
    }


def waitlist_node(s):
    it = s["intent"]
    db_name = s.get("db_name")
    retry_agent.place_on_waitlist(s["patient_id"], it["specialty"], it["day"], db_name=db_name)
    return {
        "outcome": "waitlisted",
        "agent_sequence": add_agent_seq(s, "RetryAgent", "Added patient to waitlist"),
        "trace": T(s, f"RetryAgent: Added patient #{s['patient_id']} to waitlist for {it['specialty']} on {it['day']}"),
        "reply": f"No {it['specialty']} slot is available on {it['day']} after {it['after']}. "
                 f"You are on the waitlist and I'll notify you if one opens."
    }


def notify_node(s):
    it = s["intent"]
    outcome = s.get("outcome")
    appt = s.get("appointment")
    db_name = s.get("db_name")

    if outcome == "booked" and appt and appt.get("ok"):
        doc_name = s.get("bids", [{}])[0].get("doctor", "the doctor") if s.get("bids") else "the doctor"
        msg, status, extra = notification_agent.compose_and_send(
            s["patient_id"],
            it,
            outcome="booked",
            appointment=appt,
            bid=s.get("bids", [{}])[0] if s.get("bids") else {},
            db_name=db_name
        )
        reply = (
            f"Booked! Your {it['specialty']} appointment with {doc_name} is confirmed for "
            f"{appt['day']} at {appt['time']}. Ref #{appt['appointment_id']}."
            f"\n\n(Simulated SMS) Notification: \"{msg}\""
        )
        extra_traces = [extra] if extra else []
        telemetry = profiler.get_current_profiler().get_metrics()
        return {
            "reply": reply,
            "agent_sequence": add_agent_seq(s, "NotificationAgent", f"Sent SMS notification: {status}"),
            "trace": T(s, f"NotificationAgent: {status}") + extra_traces,
            "telemetry": telemetry
        }
    elif outcome == "waitlisted":
        msg, status, extra = notification_agent.compose_and_send(
            s["patient_id"],
            it,
            outcome="waitlisted",
            db_name=db_name
        )
        reply = s.get("reply", "") + f"\n\n(Simulated SMS) Notification: \"{msg}\""
        return {
            "reply": reply,
            "agent_sequence": add_agent_seq(s, "NotificationAgent", "Sent waitlist notification"),
            "trace": T(s, f"NotificationAgent: Waitlist notification: {status}")
        }
    else:
        # Booking failed or was unconfirmed - NEVER claim success
        reason = appt.get("reason", "unknown error") if appt else "slot unconfirmed"
        reply = f"Appointment booking could not be completed ({reason}). No reservation was made."
        return {
            "reply": reply,
            "agent_sequence": add_agent_seq(s, "BookingAgent", f"Booking failed: {reason}"),
            "trace": T(s, f"BookingAgent: Booking failed ({reason})")
        }


# ------------------------------------------------------------------ graph builder
def route_entry(s):
    return {"execute": "book", "waitlist": "waitlist"}.get(s.get("stage"), "intent")


def after_intent(s):
    return END if s.get("outcome") == "refused" else "gap"


def after_gap(s):
    return END if s.get("outcome") == "need_info" else "cnp"


def after_cnp(s):
    return "waitlist" if not s["bids"] else END


def build():
    g = StateGraph(S)
    for name, fn in [
        ("intent", intent_node),
        ("gap", gap_node),
        ("cnp", cnp_node),
        ("book", book_node),
        ("retry", retry_node),
        ("waitlist", waitlist_node),
        ("notify", notify_node),
    ]:
        g.add_node("n_" + name, fn)

    g.add_conditional_edges(START, route_entry, {"intent": "n_intent", "book": "n_book", "waitlist": "n_waitlist"})
    g.add_conditional_edges("n_intent", after_intent, {END: END, "gap": "n_gap"})
    g.add_conditional_edges("n_gap", after_gap, {END: END, "cnp": "n_cnp"})
    g.add_conditional_edges("n_cnp", after_cnp, {END: END, "waitlist": "n_waitlist"})
    g.add_conditional_edges("n_book", route_book, {"notify": "n_notify", "retry": "n_retry", "waitlist": "n_waitlist"})
    g.add_edge("n_retry", "n_book")
    g.add_edge("n_waitlist", "n_notify")
    g.add_edge("n_notify", END)
    return g.compile()


# ------------------------------------------------------------------ human feedback + evaluation
def reject(s, db_name: Optional[str] = None):
    """Patient rejected the proposal: store feedback and advance to the next bid."""
    db_target = db_name or s.get("db_name")
    if not s.get("bids"):
        return dict(
            s,
            stage="waitlist",
            outcome="waitlisted",
            reply="No further appointment slots are available. You have been placed on the waitlist."
        )

    cur = s["bids"][0]
    cur_doc = cur.get("doctor_name") or cur.get("doctor", "the doctor")
    memory.record_feedback(s["patient_id"], cur["doctor_id"], "rejected", db_name=db_target)

    it = s.get("intent", {})
    spec = it.get("specialty", cur.get("specialty", "specialist"))
    bids = retry_agent.next_best_proposal(
        s["bids"],
        rejected_doctor=cur_doc,
        specialty=spec,
        failed_slot_id=cur.get("slot_id"),
        db_name=db_target
    )

    s = dict(
        s,
        bids=bids,
        agent_sequence=add_agent_seq(s, "HumanInTheLoop", f"Patient rejected proposal from {cur_doc}"),
        trace=T(s, f"HUMAN: Rejected {cur_doc} -> feedback recorded in MongoDB")
    )
    if bids:
        b = bids[0]
        s["reply"] = f"Understood. Next option: {b['doctor']} on {b['day']} at {b['time']} ({b['why']}). Shall I book it?"
        s["outcome"] = "awaiting_approval"
        s["agent_sequence"] = add_agent_seq(s, "RetryAgent", f"Offered next alternative: {b['doctor']} at {b['time']}")
        s["trace"] = T(s, f"RetryAgent: Offered next alternative proposal {b['doctor']} at {b['time']}")
    else:
        s["stage"] = "waitlist"
        s["outcome"] = "waitlisted"
        s["reply"] = f"No more alternative slots are available for {spec} on {it.get('day', cur.get('day', ''))}. You have been placed on the waitlist."
        s["agent_sequence"] = add_agent_seq(s, "RetryAgent", "All alternative bids rejected -> moving to waitlist")
        s["trace"] = T(s, f"RetryAgent: All alternative proposals rejected by patient -> waitlist fallback")
    return s


SCENARIOS = [
    ("Returning patient, memory re-ranks", "Book the earliest cardiologist appointment tomorrow after 3 PM", 1, False,
     {"outcome": "booked", "doctor": "Dr. Mehta"}),
    ("New patient history, strict earliest", "Book the earliest cardiologist appointment tomorrow after 3 PM", 2, False,
     {"outcome": "booked", "doctor": "Dr. Rao"}),
    ("Slot stolen -> retry next bid", "Book the earliest cardiologist appointment tomorrow after 3 PM", 2, True,
     {"outcome": "booked", "doctor": "Dr. Khan"}),
    ("Symptoms -> RAG -> cardiology", "I have chest pain, book a doctor tomorrow after 3 PM", 2, False,
     {"outcome": "booked", "doctor": "Dr. Rao"}),
    ("Planner relaxes the day", "Book a pediatrician tomorrow after 3 PM", 2, False,
     {"outcome": "booked", "doctor": "Dr. Kulkarni"}),
    ("Typo tolerance (cardeologist)", "Book a cardeologist tomorrow after 3 PM", 2, False,
     {"outcome": "booked", "doctor": "Dr. Rao"}),
    ("Medical advice guardrail", "Do I have a heart attack?", 2, False, {"outcome": "refused", "doctor": None}),
    ("No slot -> waitlist", "Book a dermatologist tomorrow after 8 PM", 2, False,
     {"outcome": "waitlisted", "doctor": None}),
]


def run_scenario(app, text, pid, sim=False, window=60, db_name=None):
    s = app.invoke({
        "user_text": text,
        "patient_id": pid,
        "stage": "plan",
        "simulate_conflict": sim,
        "window": window,
        "trace": [],
        "acl": [],
        "agent_sequence": [],
        "db_name": db_name
    })
    if s.get("outcome") == "awaiting_approval":
        s = app.invoke(dict(s, stage="execute", db_name=db_name))
    return s
