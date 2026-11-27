"""In-memory hospital store.

Replaces the MongoDB layer. Nothing here touches the network, so sign-in and every booking step are instant.
All mutations go through one lock, so a slot can never be double-booked.

Slot ids are readable strings ("12:2026-11-28:15:30") derived from doctor/day/time, which makes the seed data
deterministic: every server instance builds the same calendar.
"""
import random
import threading
import zlib
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

from . import data

HORIZON_DAYS = 14
ACTIVE = ("confirmed", "checked_in", "in_consult")          # appointment holds its slot
STATUSES = ("confirmed", "checked_in", "in_consult", "completed", "no_show", "cancelled")


def to_min(t: str) -> int:
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def fmt_min(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def mask_phone(p: Optional[str]) -> str:
    return "******" + p[-4:] if p and len(p) >= 4 else "not on file"


def patient_id_for(name: str) -> int:
    """Stable id for a new patient so any server instance maps the same name to the same record."""
    return 1000 + zlib.crc32(name.strip().lower().encode()) % 9000


class Store:
    def __init__(self, tz: str = "Asia/Kolkata", clock: Optional[Callable[[], datetime]] = None, seed: bool = True):
        self.tz = ZoneInfo(tz)
        self._clock = clock
        self.lock = threading.RLock()
        self.simulate_conflict_next = False
        self.reset(seed)

    # ------------------------------------------------------------ time
    def now(self) -> datetime:
        return self._clock() if self._clock else datetime.now(self.tz).replace(tzinfo=None)

    def today(self) -> str:
        return self.now().date().isoformat()

    def day_offset(self, n: int, base: Optional[str] = None) -> str:
        b = date.fromisoformat(base) if base else self.now().date()
        return (b + timedelta(days=n)).isoformat()

    def now_min(self) -> int:
        n = self.now()
        return n.hour * 60 + n.minute

    # ------------------------------------------------------------ reset + seed
    def reset(self, seed: bool = True):
        with self.lock:
            self.doctors: Dict[int, dict] = {d["id"]: dict(d) for d in data.DOCTORS}
            self.slots: Dict[str, dict] = {}
            self.by_doc_day: Dict[tuple, List[str]] = {}
            self.patients: Dict[int, dict] = {}
            self.appts: Dict[int, dict] = {}
            self.waitlist: List[dict] = []
            self.notifications: List[dict] = []
            self.prefs: Dict[int, dict] = {}
            self.feedback: Dict[tuple, dict] = {}
            self.seq = {"appt": 1000, "wait": 0, "note": 0}
            self.generated_days: set = set()
            self.runs: List[dict] = []
            self._seed = seed
            if seed:
                self._seed_patients()
            self.ensure_horizon()
            if seed:
                self._seed_history()

    def _seed_patients(self):
        for pid, p in data.DEMO_PATIENTS.items():
            self.patients[pid] = {"id": pid, **p, "status": "active", "notes": "", "created": self.today()}
        rnd = random.Random(7)
        for i, name in enumerate(data.SEED_NAMES):
            pid = 3 + i
            self.patients[pid] = {"id": pid, "name": name, "phone": "9" + "".join(str(rnd.randint(0, 9)) for _ in range(9)),
                                  "age": rnd.randint(4, 78), "gender": rnd.choice(["Female", "Male"]), "status": "active",
                                  "notes": "", "created": self.today()}

    def _seed_history(self):
        """Past visits + preferences for the two demo profiles so memory-based ranking is visible."""
        def past(pid, did, days_ago, reason):
            d = self.doctors[did]
            aid = self._next("appt")
            self.appts[aid] = {"id": aid, "patient_id": pid, "doctor_id": did, "slot_id": None,
                               "day": self.day_offset(-days_ago), "time": "11:00", "status": "completed", "reason": reason,
                               "source": "agent", "created": self.day_offset(-days_ago - 3), "cancellation_reason": None}
        past(1, 1, 34, "ECG review"); past(1, 1, 96, "Chest discomfort"); past(1, 7, 60, "Skin rash")
        past(2, 11, 21, "Fever for 2 days"); past(2, 9, 70, "Knee pain")
        self.prefs[1] = {"preferred_doctor": "Dr. Anil Mehta"}
        self.feedback[(1, 1)] = {"accepted": 2, "rejected": 0}
        self.feedback[(2, 11)] = {"accepted": 1, "rejected": 0}
        # one upcoming visit for Anita so her dashboard is not empty
        for n in range(2, 8):                      # first working day for Dr. Patil
            sl = self.open_slots(7, self.day_offset(n), "10:00")
            if sl:
                self.book_slot(sl[0]["id"], 1, "Skin rash follow-up", source="agent")
                break

    def _next(self, k: str) -> int:
        self.seq[k] += 1
        return self.seq[k]

    # ------------------------------------------------------------ calendar generation
    def ensure_horizon(self):
        """Generate slots for today .. today+HORIZON (cheap no-op once generated; rolls forward each day)."""
        today = self.now().date()
        with self.lock:
            for n in range(HORIZON_DAYS):
                day = today + timedelta(days=n)
                if day.isoformat() in self.generated_days:
                    continue
                self._generate_day(day)
                self.generated_days.add(day.isoformat())

    def _generate_day(self, day: date):
        ds = day.isoformat()
        for d in self.doctors.values():
            ids: List[str] = []
            if day.weekday() not in d["days_off"]:
                step = d["slot_minutes"]
                for (a, b) in data.SHIFTS[d["shift"]]:
                    t, end = to_min(a), to_min(b)
                    while t + step <= end:
                        sid = f"{d['id']}:{ds}:{fmt_min(t)}"
                        self.slots[sid] = {"id": sid, "doctor_id": d["id"], "day": ds, "time": fmt_min(t), "booked": 0, "appt_id": None}
                        ids.append(sid)
                        t += step
            self.by_doc_day[(d["id"], ds)] = ids
        if self._seed:
            self._seed_day_bookings(day)

    def _seed_day_bookings(self, day: date):
        ds = day.isoformat()
        pids = [p for p in self.patients if p > 2]
        for d in self.doctors.values():
            rnd = random.Random(f"{d['id']}:{ds}")
            busy = 0.30 + (d["rating"] - 4.5) * 0.9 + (0.12 if day.weekday() in (0, 1) else 0)   # popular doctors fill up faster
            for sid in self.by_doc_day[(d["id"], ds)]:
                if rnd.random() < busy:
                    pid = rnd.choice(pids)
                    reason = rnd.choice(data.VISIT_REASONS[d["specialty"]])
                    r = self._book(sid, pid, reason, "agent", seeded=True)
                    if r.get("ok"):
                        a = self.appts[r["appointment_id"]]
                        a["status"] = self._seed_status(a, rnd)
                        if a["status"] == "cancelled":
                            self.slots[sid].update(booked=0, appt_id=None)
                            a["cancellation_reason"] = "Patient request"

    def _seed_status(self, a: dict, rnd: random.Random) -> str:
        if a["day"] != self.today():
            return "cancelled" if rnd.random() < 0.04 else "confirmed"
        d = self.doctors[a["doctor_id"]]
        t, n = to_min(a["time"]), self.now_min()
        if t + d["slot_minutes"] <= n:
            return "no_show" if rnd.random() < 0.1 else "completed"
        if t <= n:
            return "in_consult"
        if t <= n + 45:
            return "checked_in" if rnd.random() < 0.75 else "confirmed"
        return "cancelled" if rnd.random() < 0.03 else "confirmed"

    # ------------------------------------------------------------ doctors + slots
    def doctors_by_specialty(self, spec: str) -> List[dict]:
        return [d for d in self.doctors.values() if d["specialty"] == spec]

    def get_doctor(self, did: int) -> Optional[dict]:
        return self.doctors.get(int(did))

    def open_slots(self, doctor_id: int, day: str, after: str = "00:00", before: str = "23:59", strict_after: bool = False) -> List[dict]:
        """Free, bookable slots for a doctor on a day. Past slots (and the next 10 minutes) are never offered."""
        self.ensure_horizon()
        lo, hi = to_min(after) + (1 if strict_after else 0), to_min(before)     # "after 3 PM" means later than 15:00
        if day == self.today():
            lo = max(lo, self.now_min() + 10)
        elif day < self.today():
            return []
        out = []
        for sid in self.by_doc_day.get((int(doctor_id), day), []):
            s = self.slots[sid]
            if s["booked"] == 0 and lo <= to_min(s["time"]) <= hi:
                out.append(s)
        return out

    def slot_view(self, s: dict) -> dict:
        return {"id": s["id"], "time": s["time"], "day": s["day"], "doctor_id": s["doctor_id"]}

    def day_grid(self, day: str, specialty: Optional[str] = None) -> List[dict]:
        """Schedule board data: every doctor with their slots for the day."""
        self.ensure_horizon()
        rows = []
        for d in self.doctors.values():
            if specialty and d["specialty"] != specialty:
                continue
            slots = []
            for sid in self.by_doc_day.get((d["id"], day), []):
                s = self.slots[sid]
                past = day == self.today() and to_min(s["time"]) + 0 < self.now_min()
                item = {"id": sid, "time": s["time"], "booked": s["booked"], "past": past}
                if s["booked"] and s["appt_id"] in self.appts:
                    a = self.appts[s["appt_id"]]
                    item.update(appt_id=a["id"], patient=self.patients.get(a["patient_id"], {}).get("name", "Patient"), status=a["status"])
                slots.append(item)
            rows.append({"doctor": self.public_doctor(d), "slots": slots})
        return rows

    def public_doctor(self, d: dict) -> dict:
        return {k: d[k] for k in ("id", "name", "specialty", "qualification", "experience", "languages", "fee", "rating", "room", "gender", "slot_minutes")} | {
            "specialty_label": data.SPECIALTIES[d["specialty"]][0],
            "hours": " · ".join(f"{a}–{b}" for a, b in data.SHIFTS[d["shift"]]),
        }

    def next_free(self, doctor_id: int, limit: int = 3, from_day: Optional[str] = None) -> List[dict]:
        out = []
        base = from_day or self.today()
        for n in range(HORIZON_DAYS):
            day = self.day_offset(n, base)
            for s in self.open_slots(doctor_id, day):
                out.append(self.slot_view(s))
                if len(out) >= limit:
                    return out
        return out

    # ------------------------------------------------------------ booking
    def _book(self, slot_id: str, patient_id: int, reason: str, source: str, seeded: bool = False) -> Dict[str, Any]:
        s = self.slots.get(slot_id)
        if not s:
            return {"ok": False, "reason": "unknown slot"}
        if s["booked"]:
            return {"ok": False, "reason": "slot already taken"}
        if not seeded and s["day"] == self.today() and to_min(s["time"]) < self.now_min():
            return {"ok": False, "reason": "slot time has passed"}
        aid = self._next("appt")
        s["booked"], s["appt_id"] = 1, aid
        d = self.doctors[s["doctor_id"]]
        self.appts[aid] = {"id": aid, "patient_id": int(patient_id), "doctor_id": d["id"], "slot_id": slot_id, "day": s["day"],
                           "time": s["time"], "status": "confirmed", "reason": reason or "", "source": source,
                           "created": self.now().isoformat(timespec="minutes"), "cancellation_reason": None}
        return {"ok": True, "appointment_id": aid, "day": s["day"], "time": s["time"], "doctor": d["name"], "doctor_id": d["id"]}

    def book_slot(self, slot_id: str, patient_id: int, reason: str = "", source: str = "agent") -> Dict[str, Any]:
        """Atomic reservation: check-and-set under one lock, then read back to verify before reporting success."""
        with self.lock:
            p = self.patients.get(int(patient_id))
            if not p:
                return {"ok": False, "reason": "unknown patient"}
            if p.get("status") == "deactivated":
                return {"ok": False, "reason": "patient profile is deactivated"}
            clash = self._patient_clash(int(patient_id), slot_id)
            if clash:
                return {"ok": False, "reason": clash}
            res = self._book(slot_id, patient_id, reason, source)
            if not res["ok"]:
                return res
            s, a = self.slots[slot_id], self.appts[res["appointment_id"]]
            if not (s["booked"] == 1 and s["appt_id"] == a["id"] and a["patient_id"] == int(patient_id)):   # read-back
                return {"ok": False, "reason": "verification failed"}
            return res

    def _patient_clash(self, pid: int, slot_id: str) -> Optional[str]:
        s = self.slots.get(slot_id)
        if not s:
            return None
        for a in self.appts.values():
            if a["patient_id"] == pid and a["status"] in ACTIVE and a["day"] == s["day"] and a["time"] == s["time"]:
                return "patient already has an appointment at this time"
        return None

    def simulate_conflict(self, slot_id: str):
        """Demo helper: another patient grabs the slot just before ours."""
        with self.lock:
            if slot_id in self.slots and not self.slots[slot_id]["booked"]:
                other = next((p for p in self.patients if p > 2), 3)
                self._book(slot_id, other, "Booked by another patient", "agent", seeded=True)

    def _release(self, a: dict):
        s = self.slots.get(a.get("slot_id") or "")
        if s and s.get("appt_id") == a["id"]:
            s["booked"], s["appt_id"] = 0, None

    def cancel_appointment(self, aid: int, reason: Optional[str] = None) -> Dict[str, Any]:
        with self.lock:
            a = self.appts.get(int(aid))
            if not a:
                return {"ok": False, "reason": "appointment not found"}
            if a["status"] not in ("confirmed",):
                return {"ok": False, "reason": f"cannot cancel an appointment that is {a['status'].replace('_', ' ')}"}
            a["status"], a["cancellation_reason"] = "cancelled", reason or "No reason given"
            freed = a.get("slot_id")
            self._release(a)
            res = {"ok": True, "appointment_id": a["id"], "waitlist_filled": None}
            if freed:
                res["waitlist_filled"] = self._promote_waitlist(freed)
            return res

    def reschedule(self, aid: int, new_slot_id: str) -> Dict[str, Any]:
        with self.lock:
            a = self.appts.get(int(aid))
            if not a or a["status"] != "confirmed":
                return {"ok": False, "reason": "only confirmed appointments can be rescheduled"}
            old_slot = a.get("slot_id")
            clash = self._patient_clash(a["patient_id"], new_slot_id)
            if clash and new_slot_id != old_slot:
                return {"ok": False, "reason": clash}
            res = self._book(new_slot_id, a["patient_id"], a["reason"], "reschedule")
            if not res["ok"]:
                return res
            new = self.appts[res["appointment_id"]]
            new["rescheduled_from"] = a["id"]
            a["status"], a["cancellation_reason"] = "cancelled", "Rescheduled"
            self._release(a)
            if old_slot:
                res["waitlist_filled"] = self._promote_waitlist(old_slot)
            return res

    def set_status(self, aid: int, status: str) -> Dict[str, Any]:
        flow = {"confirmed": ("checked_in", "no_show"), "checked_in": ("in_consult", "no_show", "confirmed"),
                "in_consult": ("completed", "checked_in"), "no_show": ("confirmed",), "completed": ()}
        with self.lock:
            a = self.appts.get(int(aid))
            if not a:
                return {"ok": False, "reason": "appointment not found"}
            if status not in flow.get(a["status"], ()):
                return {"ok": False, "reason": f"cannot move from {a['status']} to {status}"}
            a["status"] = status
            stamp = {"checked_in": "checkin_at", "in_consult": "start_at", "completed": "end_at"}.get(status)
            if stamp:
                a[stamp] = self.now().strftime("%H:%M")
            return {"ok": True}

    # ------------------------------------------------------------ queries
    def appt_view(self, a: dict) -> dict:
        d = self.doctors.get(a["doctor_id"], {})
        p = self.patients.get(a["patient_id"], {})
        return {**a, "doctor": d.get("name"), "specialty": d.get("specialty"), "specialty_label": data.SPECIALTIES.get(d.get("specialty"), ("", ""))[0],
                "room": d.get("room"), "fee": d.get("fee"), "duration": d.get("slot_minutes"),
                "patient_name": p.get("name", "Unknown"), "patient_phone": mask_phone(p.get("phone")), "ref": f"CP-{a['id']:05d}"}

    def appointments_for(self, pid: int) -> List[dict]:
        rows = [self.appt_view(a) for a in self.appts.values() if a["patient_id"] == int(pid)]
        return sorted(rows, key=lambda a: (a["day"], a["time"]))

    def list_appointments(self, day: Optional[str] = None, status: Optional[str] = None, doctor_id: Optional[int] = None,
                          q: Optional[str] = None, specialty: Optional[str] = None, upcoming: bool = False) -> List[dict]:
        rows = []
        ql = (q or "").strip().lower()
        for a in self.appts.values():
            if day and a["day"] != day:
                continue
            if upcoming and a["day"] < self.today():
                continue
            if status and status != "all" and a["status"] != status:
                continue
            if doctor_id and a["doctor_id"] != int(doctor_id):
                continue
            v = self.appt_view(a)
            if specialty and v["specialty"] != specialty:
                continue
            if ql and ql not in f"{v['patient_name']} {v['doctor']} {v['ref']} {v['reason']}".lower():
                continue
            rows.append(v)
        return sorted(rows, key=lambda a: (a["day"], a["time"], a["id"]))

    # ------------------------------------------------------------ patients
    def get_patient(self, pid: int) -> dict:
        return self.patients.get(int(pid), {})

    def ensure_patient(self, pid: int, name: str, phone: Optional[str] = None) -> dict:
        """Sign-in tokens carry the patient's name, so a fresh server instance can recreate the record on the fly."""
        with self.lock:
            p = self.patients.get(int(pid))
            if not p:
                p = {"id": int(pid), "name": name, "phone": phone, "age": None, "gender": None, "status": "active", "notes": "",
                     "created": self.today()}
                self.patients[int(pid)] = p
            return p

    def create_patient(self, name: str, phone: Optional[str] = None, age: Optional[int] = None, gender: Optional[str] = None,
                       notes: str = "") -> int:
        with self.lock:
            pid = patient_id_for(name)
            while pid in self.patients and self.patients[pid]["name"].lower() != name.strip().lower():
                pid += 1
            if pid in self.patients:
                p = self.patients[pid]
                p.update({k: v for k, v in (("phone", phone), ("age", age), ("gender", gender)) if v})
                return pid
            self.patients[pid] = {"id": pid, "name": name.strip(), "phone": phone, "age": age, "gender": gender, "status": "active",
                                  "notes": notes or "", "created": self.today()}
            return pid

    def update_patient(self, pid: int, **fields) -> dict:
        with self.lock:
            p = self.patients.get(int(pid))
            if p:
                p.update({k: v for k, v in fields.items() if k in ("name", "phone", "age", "gender", "notes") and v is not None})
            return p or {}

    def search_patients(self, q: str = "", status: str = "all", limit: int = 200) -> List[dict]:
        ql = q.strip().lower()
        out = []
        for p in sorted(self.patients.values(), key=lambda x: x["name"].lower()):
            if status != "all" and p["status"] != status:
                continue
            if ql and ql not in f"{p['name']} {p['id']} {p.get('phone') or ''}".lower():
                continue
            out.append(self.patient_view(p))
            if len(out) >= limit:
                break
        return out

    def patient_view(self, p: dict) -> dict:
        mine = [a for a in self.appts.values() if a["patient_id"] == p["id"]]
        upcoming = [a for a in mine if a["status"] in ACTIVE and a["day"] >= self.today()]
        last = max((a["day"] for a in mine if a["status"] == "completed"), default=None)
        return {**p, "phone_masked": mask_phone(p.get("phone")), "visits": sum(a["status"] == "completed" for a in mine),
                "upcoming": len(upcoming), "last_visit": last}

    def set_patient_status(self, pid: int, status: str) -> Dict[str, Any]:
        with self.lock:
            p = self.patients.get(int(pid))
            if not p:
                return {"ok": False, "reason": "patient not found"}
            p["status"] = status
            n = 0
            if status == "deactivated":
                for a in list(self.appts.values()):
                    if a["patient_id"] == p["id"] and a["status"] == "confirmed" and a["day"] >= self.today():
                        self.cancel_appointment(a["id"], "Patient profile deactivated")
                        n += 1
            return {"ok": True, "cancelled": n}

    # ------------------------------------------------------------ memory + feedback
    def memory(self, pid: int) -> dict:
        return dict(self.prefs.get(int(pid), {}))

    def set_memory(self, pid: int, key: str, value: str):
        self.prefs.setdefault(int(pid), {})[key] = value

    def feedback_counts(self, pid: int, did: int) -> tuple:
        f = self.feedback.get((int(pid), int(did)), {})
        return f.get("accepted", 0), f.get("rejected", 0)

    def record_feedback(self, pid: int, did: int, event: str):
        with self.lock:
            f = self.feedback.setdefault((int(pid), int(did)), {"accepted": 0, "rejected": 0})
            f[event] = f.get(event, 0) + 1

    def feedback_summary(self, pid: int) -> List[dict]:
        out = []
        for (p, did), f in self.feedback.items():
            if p == int(pid):
                for ev in ("accepted", "rejected"):
                    if f.get(ev):
                        out.append({"doctor": self.doctors[did]["name"], "event": ev, "count": f[ev]})
        return out

    # ------------------------------------------------------------ waitlist
    def add_waitlist(self, pid: int, specialty: str, day: str, note: str = "") -> dict:
        with self.lock:
            for w in self.waitlist:
                if w["patient_id"] == int(pid) and w["specialty"] == specialty and w["status"] == "waiting":
                    return w
            w = {"id": self._next("wait"), "patient_id": int(pid), "specialty": specialty, "day": day, "note": note,
                 "status": "waiting", "created": self.now().isoformat(timespec="minutes")}
            self.waitlist.append(w)
            return w

    def waitlist_view(self, pid: Optional[int] = None) -> List[dict]:
        rows = []
        for w in self.waitlist:
            if pid is not None and w["patient_id"] != int(pid):
                continue
            rows.append({**w, "patient_name": self.patients.get(w["patient_id"], {}).get("name", "Unknown"),
                         "specialty_label": data.SPECIALTIES[w["specialty"]][0]})
        return rows

    def remove_waitlist(self, wid: int) -> bool:
        with self.lock:
            for w in self.waitlist:
                if w["id"] == int(wid) and w["status"] == "waiting":
                    w["status"] = "removed"
                    return True
        return False

    def _promote_waitlist(self, slot_id: str) -> Optional[dict]:
        """A slot was freed: offer it to the first matching waitlisted patient automatically."""
        s = self.slots.get(slot_id)
        if not s or s["booked"] or (s["day"] == self.today() and to_min(s["time"]) < self.now_min() + 10):
            return None
        spec = self.doctors[s["doctor_id"]]["specialty"]
        for w in self.waitlist:
            if w["status"] != "waiting" or w["specialty"] != spec:
                continue
            if w["day"] and s["day"] < w["day"]:      # never move a patient earlier than the day they asked for
                continue
            res = self.book_slot(slot_id, w["patient_id"], "Booked from waitlist", source="waitlist")
            if res["ok"]:
                w["status"] = "filled"
                w["filled_appt"] = res["appointment_id"]
                d = self.doctors[s["doctor_id"]]
                self.notify(w["patient_id"], f"Good news: a {data.SPECIALTIES[spec][0]} slot opened up. We booked you with {d['name']} "
                            f"on {s['day']} at {s['time']}. Ref CP-{res['appointment_id']:05d}.", kind="waitlist")
                return {"waitlist_id": w["id"], "patient": self.patients[w["patient_id"]]["name"], "appointment_id": res["appointment_id"]}
        return None

    # ------------------------------------------------------------ notifications
    def notify(self, pid: int, message: str, kind: str = "info") -> dict:
        with self.lock:
            p = self.patients.get(int(pid), {})
            n = {"id": self._next("note"), "patient_id": int(pid), "message": message, "kind": kind,
                 "channel": "SMS" if p.get("phone") else "In-app", "to": mask_phone(p.get("phone")),
                 "at": self.now().isoformat(timespec="seconds")}
            self.notifications.append(n)
            self.notifications = self.notifications[-300:]
            return n

    def notifications_for(self, pid: Optional[int], limit: int = 30) -> List[dict]:
        rows = [n for n in self.notifications if pid is None or n["patient_id"] == int(pid)]
        return list(reversed(rows))[:limit]

    # ------------------------------------------------------------ analytics
    def stats(self) -> Dict[str, Any]:
        self.ensure_horizon()
        today = self.today()
        days = [self.day_offset(n) for n in range(7)]
        a_all = list(self.appts.values())
        today_a = [a for a in a_all if a["day"] == today]
        by_status = {s: sum(1 for a in today_a if a["status"] == s) for s in STATUSES}
        per_day = [{"day": d, "booked": sum(1 for a in a_all if a["day"] == d and a["status"] in ACTIVE + ("completed", "no_show"))}
                   for d in days]
        spec_load, doc_load = {}, []
        for d in self.doctors.values():
            tot = book = 0
            for dd in days:
                ids = self.by_doc_day.get((d["id"], dd), [])
                tot += len(ids)
                book += sum(self.slots[i]["booked"] for i in ids)
            spec_load.setdefault(d["specialty"], [0, 0])
            spec_load[d["specialty"]][0] += book
            spec_load[d["specialty"]][1] += tot
            doc_load.append({"doctor": d["name"], "specialty": d["specialty"], "booked": book, "total": tot,
                             "pct": round(100 * book / tot) if tot else 0})
        hourly = {}
        for a in today_a:
            if a["status"] != "cancelled":
                h = int(a["time"][:2])
                hourly[h] = hourly.get(h, 0) + 1
        waiting = [a for a in today_a if a["status"] == "checked_in"]
        done = [a for a in today_a if a["status"] in ("completed", "no_show")]
        fee = sum(self.doctors[a["doctor_id"]]["fee"] for a in today_a if a["status"] == "completed")
        return {
            "today": today, "total_today": len([a for a in today_a if a["status"] != "cancelled"]), "by_status": by_status,
            "waiting": len(waiting), "in_consult": by_status["in_consult"], "completed": by_status["completed"],
            "no_show_rate": round(100 * by_status["no_show"] / len(done)) if done else 0,
            "waitlist": sum(1 for w in self.waitlist if w["status"] == "waiting"),
            "open_slots_today": sum(len(self.open_slots(d["id"], today)) for d in self.doctors.values()),
            "revenue_today": fee, "per_day": per_day,
            "by_specialty": sorted([{"specialty": k, "label": data.SPECIALTIES[k][0], "booked": v[0], "total": v[1],
                                     "pct": round(100 * v[0] / v[1]) if v[1] else 0} for k, v in spec_load.items()], key=lambda x: -x["booked"]),
            "doctors": sorted(doc_load, key=lambda x: -x["pct"])[:10],
            "hourly": [{"hour": h, "count": hourly.get(h, 0)} for h in range(9, 20)],
            "counts": {"doctors": len(self.doctors), "patients": len(self.patients), "appointments": len(self.appts),
                       "specialties": len(data.SPECIALTIES)},
        }
