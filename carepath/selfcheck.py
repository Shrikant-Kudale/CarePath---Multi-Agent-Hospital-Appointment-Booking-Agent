"""System check: deterministic scenarios that run on an isolated store with a fixed clock.

Used by the admin "System check" page and by the pytest suite. Live data is never touched.
"""
import threading
from datetime import datetime
from typing import Callable, List, Tuple

from . import agents as A
from . import data, pipeline as P, triage
from .store import Store

FIXED_NOW = datetime(2026, 11, 23, 8, 30)    # a Monday morning


def _run(gen):
    out = {}
    for ev in gen:
        if ev["type"] == "result":
            out = ev
    return out


def _fresh() -> Store:
    return Store(tz="Asia/Kolkata", clock=lambda: FIXED_NOW)


def _fill(s: Store, spec: str, days: int):
    for d in s.doctors_by_specialty(spec):
        for n in range(days):
            for sl in s.open_slots(d["id"], s.day_offset(n)):
                s.simulate_conflict(sl["id"])


def _booked_doctor(r):
    return r.get("appointment", {}).get("doctor")


def scenarios() -> List[Tuple[str, str, Callable[[], Tuple[bool, str]]]]:
    def natural():
        s = _fresh()
        r = _run(P.run_request(s, 2, "Book the earliest cardiologist tomorrow after 3 PM", use_ai=False))
        b = _run(P.run_decide(s, 2, "approve", r["bids"], r["intent"]))
        a = b.get("appointment", {})
        good = b["outcome"] == "booked" and a.get("specialty") == "cardiology" and a.get("time", "00:00") > "15:00" and a.get("day") == s.day_offset(1)
        return good, f"{b['outcome']} · {a.get('doctor')} · {a.get('day')} {a.get('time')}"

    def memory():
        s = _fresh()
        mk = lambda did, t, mem: {"doctor_id": did, "doctor": s.doctors[did]["name"], "time": t, "minutes": int(t[:2]) * 60 + int(t[3:]), "mem": mem,
                                  "rating": 4.5, "specialty_label": "Cardiology"}
        ranked = A.rank_bids([mk(2, "15:30", 0), mk(1, "16:00", 4)], 60, "Cardiology")
        strict = A.rank_bids([mk(2, "15:30", 0), mk(1, "16:00", 4)], 0, "Cardiology")
        return ranked[0]["doctor_id"] == 1 and strict[0]["doctor_id"] == 2, f"window 60 → {ranked[0]['doctor']}, window 0 → {strict[0]['doctor']}"

    def conflict():
        s = _fresh()
        r = _run(P.run_request(s, 2, "Book a cardiologist tomorrow after 3 PM", use_ai=False))
        first = r["proposal"]["slot_id"]
        c = _run(P.run_decide(s, 2, "approve", r["bids"], r["intent"], simulate_conflict=True))
        nxt = c.get("proposal", {}).get("slot_id")
        b = _run(P.run_decide(s, 2, "approve", c["bids"], c["intent"]))
        return c["outcome"] == "awaiting_approval" and nxt != first and b["outcome"] == "booked", \
            f"slot taken → {c['outcome']} → {b['outcome']} ({_booked_doctor(b)})"

    def symptoms():
        r = _run(P.run_request(_fresh(), 2, "I have chest pain, book a doctor tomorrow after 3 PM", use_ai=False))
        return r.get("triage", {}).get("specialty") == "cardiology" and bool(r.get("alert")), f"{r.get('triage', {}).get('label')} · alert {r.get('alert', {}).get('level')}"

    def relax():
        s = _fresh()
        for d in s.doctors_by_specialty("dentistry"):
            for sl in s.open_slots(d["id"], s.day_offset(1)):
                s.simulate_conflict(sl["id"])
        r = _run(P.run_request(s, 2, "Dentist tomorrow", use_ai=False))
        return r["outcome"] == "awaiting_approval" and r["scan"]["relaxed"] and r["proposal"]["day"] == s.day_offset(2), \
            f"{r['outcome']} · moved to {r.get('proposal', {}).get('day')}"

    def typo():
        r = _run(P.run_request(_fresh(), 2, "Book a cardeologist tomorrow after 3 PM", use_ai=False))
        return r.get("triage", {}).get("specialty") == "cardiology", f"routed to {r.get('triage', {}).get('label')}"

    def guardrail():
        r = _run(P.run_request(_fresh(), 2, "Do I have a heart attack?", use_ai=False))
        return r["outcome"] == "refused", r["outcome"]

    def waitlist():
        s = _fresh()
        _fill(s, "dermatology", 4)
        r = _run(P.run_request(s, 2, "Dermatologist tomorrow", use_ai=False))
        return r["outcome"] == "waitlisted" and len(s.waitlist_view(2)) == 1, f"{r['outcome']} · {len(s.waitlist_view(2))} on waitlist"

    def autofill():
        s = _fresh()
        _fill(s, "dermatology", 14)
        # patient 1 holds a slot a few days out, patient 2 is waitlisted, patient 1 cancels -> patient 2 is booked
        d = s.doctors_by_specialty("dermatology")[0]
        sid = f"{d['id']}:{s.day_offset(2)}:10:00"
        s.slots[sid].update(booked=0, appt_id=None)
        m = s.book_slot(sid, 1, "Rash")
        _run(P.run_request(s, 2, "Dermatologist", use_ai=False))
        c = s.cancel_appointment(m["appointment_id"], "test")
        got = [a for a in s.appointments_for(2) if a["source"] == "waitlist"]
        return bool(c["waitlist_filled"]) and len(got) == 1, f"waitlist filled: {bool(c['waitlist_filled'])}"

    def atomic():
        s = _fresh()
        sid = next(x for x in s.slots if not s.slots[x]["booked"] and x.split(":")[1] == s.day_offset(1))
        results, pids = [], list(range(3, 23))
        ts = [threading.Thread(target=lambda p=p: results.append(s.book_slot(sid, p, "x")["ok"])) for p in pids]
        [t.start() for t in ts]
        [t.join() for t in ts]
        return sum(results) == 1, f"{sum(results)} of {len(pids)} concurrent requests succeeded"

    def clash():
        s = _fresh()
        a = next(x for x in s.slots if not s.slots[x]["booked"] and x.split(":")[1] == s.day_offset(1))
        t = a.split(":", 2)[2]                    # same clock time, different doctor
        b = next(x for x in s.slots if x != a and x.split(":", 2)[2] == t and x.split(":")[1] == s.day_offset(1) and not s.slots[x]["booked"])
        first, second = s.book_slot(a, 2, "x"), s.book_slot(b, 2, "x")
        return first["ok"] and not second["ok"], f"second booking at the same time → {second.get('reason')}"

    def prefs():
        r = _run(P.run_request(_fresh(), 2, "Female cardiologist this week", use_ai=False))
        ok_ = r["outcome"] == "awaiting_approval" and all(b["gender"] == "F" for b in r["bids"])
        return ok_, f"{r['outcome']} · {r.get('proposal', {}).get('doctor')}"

    def emergency():
        r = _run(P.run_request(_fresh(), 2, "chest pain with sweating and pain in my left arm", use_ai=False))
        return (r.get("alert") or {}).get("level") == "emergency", (r.get("alert") or {}).get("headline", "no alert")

    def lifecycle():
        s = _fresh()
        sid = next(x for x in s.slots if not s.slots[x]["booked"] and x.split(":")[1] == s.day_offset(1))
        a = s.book_slot(sid, 2, "x")["appointment_id"]
        steps = [s.set_status(a, st)["ok"] for st in ("checked_in", "in_consult", "completed")]
        bad = s.set_status(a, "confirmed")["ok"]
        return all(steps) and not bad, "confirmed → checked in → in consultation → completed; backwards move refused"

    def weekday():
        it = A.IntentAgent().parse("orthopedic on friday after 4pm", _fresh())
        return it["day"] == "2026-11-27" and it["after"] == "16:00" and it["specialty"] == "orthopedics", f"{it['specialty']} · {it['day']} · after {it['after']}"

    return [
        ("Natural-language booking", "Booked with a cardiologist tomorrow after 3 PM", natural),
        ("Memory re-ranks inside the window", "Preferred doctor wins inside the window; earliest wins at 0", memory),
        ("Slot taken, next best offered", "Conflict recovered through RetryAgent, then booked", conflict),
        ("Symptoms routed to a specialty", "Chest pain → Cardiology with an urgent alert", symptoms),
        ("Day relaxed and disclosed", "Fully booked day → next day offered", relax),
        ("Typo tolerance", "“cardeologist” → Cardiology", typo),
        ("Medical-advice guardrail", "Refused and redirected", guardrail),
        ("Emergency red flag", "Emergency advice shown", emergency),
        ("Gender preference", "Only female doctors bid", prefs),
        ("Weekday and time parsing", "Friday after 4 PM → Orthopedics", weekday),
        ("No slot, join waitlist", "Waitlisted and notified", waitlist),
        ("Cancellation auto-fills waitlist", "Freed slot goes to the waitlisted patient", autofill),
        ("Atomic booking", "20 simultaneous requests, exactly 1 wins", atomic),
        ("No overlapping appointments", "Same patient cannot hold two slots at once", clash),
        ("Front-desk status flow", "Check-in → consultation → completed", lifecycle),
    ]


def run() -> dict:
    rows, passed = [], 0
    for name, expect, fn in scenarios():
        try:
            good, actual = fn()
        except Exception as e:  # noqa: BLE001
            good, actual = False, f"error: {type(e).__name__}: {e}"
        passed += bool(good)
        rows.append({"scenario": name, "expected": expect, "actual": actual, "pass": bool(good)})
    return {"rows": rows, "passed": passed, "total": len(rows)}
