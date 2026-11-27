"""Streaming orchestrator for the agent team.

Replaces the LangGraph graph with a plain generator. Each agent yields a "running" event when it starts and a
"done" event when it finishes, so the browser can show the team working step by step. Finally a "result" event
carries the outcome (proposal, booking, waitlist, question or refusal).

Events are plain dicts, safe to send as JSON lines.
"""
import time
from typing import Any, Dict, Iterator, List, Optional

from . import agents as A
from . import data, triage
from .store import Store, mask_phone

intent_agent = A.IntentAgent()
search_agent = A.DoctorSearchAgent()
availability_agent = A.AvailabilityAgent()
booking_agent = A.BookingAgent()
retry_agent = A.RetryAgent()
notify_agent = A.NotificationAgent()

SUGGESTIONS = ["Earliest cardiologist tomorrow after 3 PM", "I have a headache and dizziness, any time this week",
               "Pediatrician for my 4 year old on Saturday morning", "Female dermatologist this evening"]


class Run:
    """Collects steps, trace lines and FIPA-ACL messages for one request."""

    def __init__(self):
        self.t0 = time.perf_counter()
        self.steps: List[dict] = []
        self.trace: List[str] = []
        self.acl: List[str] = []
        self._open: Dict[str, tuple] = {}

    def start(self, sid: str, agent: str, title: str) -> dict:
        self._open[sid] = (time.perf_counter(), agent, title)
        return {"type": "step", "id": sid, "agent": agent, "title": title, "state": "running"}

    def done(self, sid: str, detail: str, items: Optional[list] = None, state: str = "done") -> dict:
        t, agent, title = self._open.pop(sid)
        step = {"id": sid, "agent": agent, "title": title, "detail": detail, "items": items or [], "state": state,
                "ms": round((time.perf_counter() - t) * 1000, 1)}
        self.steps.append(step)
        self.trace.append(f"{agent}: {detail}")
        return {"type": "step", **step}

    def total_ms(self) -> float:
        return round((time.perf_counter() - self.t0) * 1000, 1)


def _result(store: Store, run: Run, pid: int, text: str, outcome: str, reply: str, **kw) -> dict:
    ev = {"type": "result", "outcome": outcome, "reply": reply, "steps": run.steps, "total_ms": run.total_ms(),
          "trace": run.trace, "acl": run.acl, **kw}
    runs = getattr(store, "runs", None)
    if runs is not None:
        runs.append({"at": store.now().isoformat(timespec="seconds"), "patient": store.get_patient(pid).get("name"), "text": text[:120],
                     "outcome": outcome, "total_ms": ev["total_ms"], "steps": run.steps, "trace": run.trace, "acl": run.acl})
        del runs[:-25]
    return ev


def _reason(tri: Dict[str, Any], label: str) -> str:
    for c in tri.get("candidates") or []:
        if c["specialty"] == tri.get("specialty") and c.get("matched"):
            return c["matched"][0].capitalize()
    return f"{label} consultation"


# ===================================================================== new request
def run_request(store: Store, pid: int, text: str, prior_text: Optional[str] = None, simulate_conflict: bool = False,
                window: int = 60, use_ai: bool = True) -> Iterator[dict]:
    run = Run()
    full = f"{prior_text} {text}" if prior_text else text

    # 1 ---- IntentAgent
    yield run.start("intent", "IntentAgent", "Understanding your request")
    if intent_agent.guardrail(text):
        yield run.done("intent", "This asks for medical advice, so it is handed over to a clinician", state="warn")
        yield _result(store, run, pid, text, "refused",
                      "I can't give medical advice or a diagnosis, but I can book you with the right doctor. "
                      "Tell me the symptoms or the type of doctor you need. For an emergency call 112.")
        return
    intent = intent_agent.parse(full, store)
    flag = triage.red_flag(full)
    if flag or intent["urgent"]:
        intent["urgent"] = True
    yield run.done("intent", ("Urgent wording noted. " if intent["urgent"] else "") + "Request: " + intent_agent.describe(intent, store),
                   state="warn" if flag and flag["level"] == "emergency" else "done")

    # 2 ---- DoctorSearchAgent
    yield run.start("search", "DoctorSearchAgent", "Finding the right specialist")
    tri = search_agent.resolve(intent, store, use_ai)
    spec = tri.get("specialty")
    flag = flag or tri.get("urgency")
    if not spec:
        yield run.done("search", "I could not tell which specialist you need", state="warn")
        yield _result(store, run, pid, text, "need_info",
                      "Which type of doctor do you need, or what symptoms are you having? For example: “knee pain since last week”.",
                      suggestions=SUGGESTIONS, asking="specialty", alert=flag)
        return
    label = data.SPECIALTIES[spec][0]
    docs = search_agent.doctors_for(spec, intent, store)
    m = tri.get("method")
    top_match = next((c["matched"][0] for c in tri.get("candidates", []) if c["specialty"] == spec and c["matched"]), None)
    detail = {"doctor": f"{docs[0]['name']} · {label}", "named": f"{label} · {len(docs)} doctors on duty",
              "ai": f"AI routed your symptoms to {label}" + (f" ({tri['ai_symptoms']})" if tri.get("ai_symptoms") else ""),
              }.get(m, f"“{top_match}” points to {label}" if top_match else f"{label} · {len(docs)} doctors")
    yield run.done("search", detail)
    intent["specialty"], intent["reason"] = spec, _reason(tri, label)

    # 3 ---- AvailabilityAgent
    yield run.start("avail", "AvailabilityAgent", "Checking doctor calendars")
    scan = availability_agent.scan(spec, intent, store, docs)
    if not scan["day"]:
        span = len(scan["tried"])
        yield run.done("avail", f"No open {label} slots in the next {span} days" + (" for that preference" if intent.get("gender") or intent.get("language") else ""),
                       state="warn")
        yield from _waitlist_flow(store, run, pid, text, spec, label, intent, alert=flag,
                                  why=f"No {label} slot matches that request in the next {span} days.")
        return
    yield run.done("avail", f"{scan['open_slots']} open slots with {scan['doctors']} doctor{'s' if scan['doctors'] != 1 else ''} {A.pretty_day(scan['day'], store.today())}")

    # 4 ---- DoctorAgents (Contract Net: call for proposals)
    yield run.start("bids", "DoctorAgents", "Asking each doctor for their earliest slot")
    mgr = A.ManagerAgent(store, window)
    bids, log, rows = mgr.contract_net(spec, scan["day"], intent, pid, docs)
    run.acl += log
    n_bid = sum(1 for r in rows if r["status"] == "propose")
    yield run.done("bids", f"{n_bid} of {len(rows)} doctors made an offer", items=rows)
    if not bids:
        yield from _waitlist_flow(store, run, pid, text, spec, label, intent, alert=flag, why=f"No {label} doctor could offer a slot.")
        return

    # 5 ---- ManagerAgent
    yield run.start("rank", "ManagerAgent", "Comparing offers and choosing the best")
    top = bids[0]
    yield run.done("rank", f"{top['doctor']} at {A.pretty_time(top['time'])}. {top['why']}")

    note = ""
    if scan["relaxed"]:
        note = (f"Nothing was free on {A.pretty_day(intent['day'], store.today())} for that request, so I looked at "
                f"{A.pretty_day(scan['day'], store.today())}. ")
    elif not intent["day_explicit"] and scan["day"] != store.today():
        note = "Nothing matched earlier, so this is the soonest day with an opening. "
    intent["day"] = scan["day"]
    reply = f"{note}{top['doctor']} has a {label} slot {A.pretty_day(top['day'], store.today())} at {A.pretty_time(top['time'])}."
    yield _result(store, run, pid, text, "awaiting_approval", reply, bids=bids, proposal=bids[0], intent=intent, alert=flag,
                  triage={"specialty": spec, "label": label, "method": m, "matched": top_match, "confidence": tri.get("confidence")},
                  scan={"day": scan["day"], "open_slots": scan["open_slots"], "relaxed": scan["relaxed"]})


def _waitlist_flow(store: Store, run: Run, pid: int, text: str, spec: str, label: str, intent: dict, alert=None, why: str = "") -> Iterator[dict]:
    yield run.start("retry", "RetryAgent", "Nothing available, joining the waitlist")
    w = retry_agent.waitlist(store, pid, spec, intent.get("day"))
    yield run.done("retry", f"You are number {sum(1 for x in store.waitlist if x['status'] == 'waiting' and x['specialty'] == spec)} on the {label} waitlist",
                   state="warn")
    yield run.start("notify", "NotificationAgent", "Sending waitlist message")
    n = notify_agent.waitlisted(store, pid, label)
    yield run.done("notify", f"{n['channel']} sent to {n['to']}")
    yield _result(store, run, pid, text, "waitlisted",
                  f"{why} You are on the waitlist and will be booked automatically if a slot opens.", waitlist=w, alert=alert,
                  intent=intent)


# ===================================================================== approve / reject
def run_decide(store: Store, pid: int, action: str, bids: List[dict], intent: dict, slot_id: Optional[str] = None,
               simulate_conflict: bool = False, window: int = 60) -> Iterator[dict]:
    run = Run()
    text = intent.get("text", "")
    if not bids:
        yield _result(store, run, pid, text, "error", "There is no pending proposal. Start a new request.")
        return
    cur = bids[0]
    spec, label = cur["specialty"], cur["specialty_label"]

    if action == "reject":
        yield run.start("retry", "RetryAgent", "Finding the next best option")
        store.record_feedback(pid, cur["doctor_id"], "rejected")
        nb = retry_agent.next_best(store, bids, pid, window, drop_doctor=cur["doctor_id"])
        if not nb:
            yield run.done("retry", "No other offers left", state="warn")
            yield from _waitlist_flow(store, run, pid, text, spec, label, intent, why="There are no other options for that day.")
            return
        yield run.done("retry", f"Next best: {nb[0]['doctor']} at {A.pretty_time(nb[0]['time'])}. Your feedback is saved for next time")
        yield _result(store, run, pid, text, "awaiting_approval",
                      f"No problem. {nb[0]['doctor']} has a slot {A.pretty_day(nb[0]['day'], store.today())} at {A.pretty_time(nb[0]['time'])}.",
                      bids=nb, proposal=nb[0], intent=intent)
        return

    sid = slot_id or cur["slot_id"]
    if sid not in {s["id"] for s in cur.get("slots", [])} | {cur["slot_id"]}:
        yield _result(store, run, pid, text, "error", "That time is not part of the current offer.")
        return

    yield run.start("book", "BookingAgent", "Reserving your slot")
    res = booking_agent.execute(store, cur, sid, pid, intent.get("reason", ""), simulate_conflict)
    if res["ok"]:
        yield run.done("book", f"{A.pretty_time(res['time'])} reserved and verified")
        store.record_feedback(pid, cur["doctor_id"], "accepted")
        if store.feedback_counts(pid, cur["doctor_id"])[0] >= 2:
            store.set_memory(pid, "preferred_doctor", cur["doctor"])
        yield run.start("notify", "NotificationAgent", "Sending your confirmation")
        n = notify_agent.confirmation(store, pid, cur, res)
        yield run.done("notify", f"{n['channel']} sent to {n['to']}")
        appt = store.appt_view(store.appts[res["appointment_id"]])
        yield _result(store, run, pid, text, "booked",
                      f"You are booked with {cur['doctor']} {A.pretty_day(res['day'], store.today())} at {A.pretty_time(res['time'])}.",
                      appointment=appt, intent=intent, message=n["message"])
        return

    reason = res.get("reason", "unknown error")
    yield run.done("book", f"Could not reserve: {reason}", state="warn")
    if reason in ("patient profile is deactivated", "unknown patient", "slot does not belong to this doctor"):
        yield _result(store, run, pid, text, "error", f"Booking was not possible: {reason}.")
        return
    yield run.start("retry", "RetryAgent", "Slot unavailable, finding the next best")
    nb = retry_agent.next_best(store, bids, pid, window, drop_slot=sid)
    if not nb:
        yield run.done("retry", "No other offers left", state="warn")
        yield from _waitlist_flow(store, run, pid, text, spec, label, intent, why="That slot was taken and nothing else is free.")
        return
    yield run.done("retry", f"Next best: {nb[0]['doctor']} at {A.pretty_time(nb[0]['time'])}")
    lead = "You already have an appointment at that time. " if "already has" in reason else "That slot was just taken by someone else. "
    yield _result(store, run, pid, text, "awaiting_approval",
                  f"{lead}{nb[0]['doctor']} has {A.pretty_time(nb[0]['time'])} {A.pretty_day(nb[0]['day'], store.today())}.",
                  bids=nb, proposal=nb[0], intent=intent, conflict=True)


# ===================================================================== direct booking (directory / schedule board)
def manual_book(store: Store, pid: int, slot_id: str, reason: str = "", source: str = "manual") -> Dict[str, Any]:
    s = store.slots.get(slot_id)
    if not s:
        return {"ok": False, "reason": "unknown slot"}
    res = store.book_slot(slot_id, pid, reason or "Consultation", source=source)
    if res["ok"]:
        d = store.doctors[s["doctor_id"]]
        a = store.appts[res["appointment_id"]]
        a["source"] = source
        label = data.SPECIALTIES[d["specialty"]][0]
        n = notify_agent.confirmation(store, pid, {"specialty_label": label, "doctor": d["name"]}, {**res, "room": d["room"]})
        res.update(appointment=store.appt_view(a), message=n["message"])
    return res
