"""CarePath API (Starlette ASGI app). Entry point for Vercel (`app:app`) and for local runs (`python app.py`).

No database and no sign-in storage: sessions are stateless signed tokens and hospital data lives in memory
(see carepath/store.py), so sign-in and every request are instant.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta
from typing import Any, Dict, Iterator, Optional
from urllib.parse import parse_qs

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import Route

from carepath import data, llm, pipeline, selfcheck, triage
from carepath.store import Store, mask_phone, patient_id_for

START = time.time()
STORE = Store(tz=os.getenv("HOSPITAL_TZ", "Asia/Kolkata"))
PUBLIC = os.path.join(ROOT, "public")
TOKEN_TTL = int(os.getenv("SESSION_TTL_SECONDS", str(7 * 24 * 3600)))
ADMIN = {"user_id": 0, "name": "Front Desk", "role": "admin", "patient_id": None}


# ------------------------------------------------------------------ stateless sign-in (nothing is stored anywhere)
def _secret() -> bytes:
    return (os.getenv("SESSION_SECRET") or "carepath-demo-secret").encode()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def make_token(user: Dict[str, Any]) -> str:
    body = _b64(json.dumps(dict(user, exp=int(time.time()) + TOKEN_TTL), separators=(",", ":")).encode())
    return f"{body}.{_b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())}"


def read_token(tok: Optional[str]) -> Optional[Dict[str, Any]]:
    try:
        body, sig = (tok or "").split(".")
        if not hmac.compare_digest(sig, _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())):
            return None
        d = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return d if d.get("exp", 0) > time.time() else None
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ helpers
class Err(Exception):
    def __init__(self, status: int, msg: str):
        self.status, self.msg = status, msg


async def body_of(request: Request) -> Dict[str, Any]:
    try:
        b = await request.json()
        return b if isinstance(b, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def auth(request: Request) -> Dict[str, Any]:
    h = request.headers.get("authorization", "")
    u = read_token(h[7:].strip() if h.lower().startswith("bearer ") else None)
    if not u:
        raise Err(401, "Please sign in again.")
    if u["role"] == "patient":                      # a fresh server instance recreates the patient from the token
        STORE.ensure_patient(u["patient_id"], u["name"], u.get("phone"))
    STORE.ensure_horizon()
    return u


def admin(request: Request) -> Dict[str, Any]:
    u = auth(request)
    if u["role"] != "admin":
        raise Err(403, "Front desk access required.")
    return u


def pid_of(u: Dict[str, Any], requested: Any = None) -> int:
    """Patients are always pinned to their own record; the front desk may act for anyone."""
    if u["role"] == "patient":
        return int(u["patient_id"])
    try:
        pid = int(requested)
    except (TypeError, ValueError):
        raise Err(400, "Choose a patient first.")
    if pid not in STORE.patients:
        raise Err(404, "Patient not found.")
    return pid


def can_touch(u: Dict[str, Any], appt: Optional[dict]) -> bool:
    return bool(appt) and (u["role"] == "admin" or int(appt["patient_id"]) == int(u["patient_id"]))


def ok(payload: Any = None, status: int = 200) -> JSONResponse:
    return JSONResponse(payload if payload is not None else {"ok": True}, status_code=status)


def ndjson(gen: Iterator[dict]) -> StreamingResponse:
    def lines():
        try:
            for ev in gen:
                yield json.dumps(ev, default=str) + "\n"
        except Exception as e:  # noqa: BLE001
            yield json.dumps({"type": "result", "outcome": "error", "reply": f"Something went wrong ({type(e).__name__}). Please try again.",
                              "steps": []}) + "\n"
    return StreamingResponse(lines(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


def collect(gen: Iterator[dict]) -> dict:
    out = {}
    for ev in gen:
        if ev["type"] == "result":
            out = ev
    return out


def endpoint(fn):
    """Wraps a handler so Err becomes a clean JSON error and the route is a normal Starlette handler."""
    async def wrapper(request: Request):
        try:
            return await fn(request)
        except Err as e:
            return JSONResponse({"detail": e.msg}, status_code=e.status)
    wrapper.__name__ = fn.__name__
    return wrapper


def public_user(u: Dict[str, Any]) -> Dict[str, Any]:
    return {k: u.get(k) for k in ("user_id", "name", "role", "patient_id")}


# ------------------------------------------------------------------ auth + bootstrap
@endpoint
async def login(request: Request):
    b = await body_of(request)
    role = str(b.get("role") or "patient").lower()
    if role == "admin":
        user = dict(ADMIN)
    elif b.get("patient_id") in data.DEMO_PATIENTS:
        pid = int(b["patient_id"])
        user = {"user_id": pid, "name": data.DEMO_PATIENTS[pid]["name"], "role": "patient", "patient_id": pid, "phone": data.DEMO_PATIENTS[pid]["phone"]}
    else:
        name = re.sub(r"\s+", " ", str(b.get("name") or "")).strip()[:60]
        if len(name) < 2:
            raise Err(400, "Please enter your name (at least 2 characters).")
        phone = re.sub(r"\D", "", str(b.get("phone") or ""))[-10:] or None
        pid = STORE.create_patient(name, phone)
        user = {"user_id": pid, "name": STORE.patients[pid]["name"], "role": "patient", "patient_id": pid, "phone": STORE.patients[pid].get("phone")}
    return ok({"token": make_token(user), "user": public_user(user)})


def spec_cards() -> list:
    out = []
    for k, (label, desc) in data.SPECIALTIES.items():
        out.append({"key": k, "label": label, "desc": desc, "doctors": len(STORE.doctors_by_specialty(k))})
    return out


@endpoint
async def bootstrap(request: Request):
    u = auth(request)
    now = STORE.now()
    out = {"user": public_user(u), "specialties": spec_cards(), "doctors": [STORE.public_doctor(d) for d in STORE.doctors.values()],
           "today": STORE.today(), "now": now.strftime("%H:%M"), "tz": str(STORE.tz), "llm": llm.status(),
           "suggestions": pipeline.SUGGESTIONS}
    if u["role"] == "admin":
        out["patients"] = [{"id": p["id"], "name": p["name"], "phone": mask_phone(p.get("phone")), "status": p["status"]}
                           for p in sorted(STORE.patients.values(), key=lambda x: x["name"].lower())]
    else:
        p = STORE.get_patient(u["patient_id"])
        out["profile"] = {**STORE.patient_view(p), "memory": STORE.memory(p["id"]), "feedback": STORE.feedback_summary(p["id"])}
    return ok(out)


# ------------------------------------------------------------------ agents (streamed)
def _opts(b: Dict[str, Any], u: Dict[str, Any]):
    sim = bool(b.get("simulate_conflict")) and u["role"] == "admin"
    try:
        window = max(0, min(int(b.get("window", 60)), 180))
    except (TypeError, ValueError):
        window = 60
    return sim, window, llm.CONFIG["enabled"]


@endpoint
async def agent_request(request: Request):
    u, b = auth(request), await body_of(request)
    pid = pid_of(u, b.get("patient_id"))
    text = str(b.get("text") or "").strip()[:400]
    if not text:
        raise Err(400, "Type what you need first.")
    if STORE.get_patient(pid).get("status") == "deactivated":
        raise Err(403, "This patient profile is deactivated.")
    sim, window, ai = _opts(b, u)
    gen = pipeline.run_request(STORE, pid, text, (b.get("prior_text") or None), sim, window, ai)
    return ok(collect(gen)) if request.query_params.get("stream") == "0" else ndjson(gen)


@endpoint
async def agent_decide(request: Request):
    u, b = auth(request), await body_of(request)
    pid = pid_of(u, b.get("patient_id"))
    action = b.get("action")
    if action not in ("approve", "reject"):
        raise Err(400, "Unknown action.")
    sim, window, _ = _opts(b, u)
    gen = pipeline.run_decide(STORE, pid, action, b.get("bids") or [], b.get("intent") or {}, b.get("slot_id"), sim, window)
    return ok(collect(gen)) if request.query_params.get("stream") == "0" else ndjson(gen)


@endpoint
async def triage_api(request: Request):
    auth(request)
    b = await body_of(request)
    text = str(b.get("text") or "").strip()[:400]
    if len(text) < 3:
        raise Err(400, "Describe the symptoms first.")
    if pipeline.intent_agent.guardrail(text):
        return ok({"refused": True, "message": "I can't diagnose or prescribe, but I can point you to the right doctor. Describe the symptoms instead."})
    t = triage.triage(text, use_llm=llm.CONFIG["enabled"])
    out = []
    for c in t["candidates"][:3] or ([{"specialty": t["specialty"], "label": t["label"], "matched": [], "score": 0}] if t["specialty"] else []):
        docs = []
        for d in STORE.doctors_by_specialty(c["specialty"]):
            nf = STORE.next_free(d["id"], 1)
            docs.append({**STORE.public_doctor(d), "next": nf[0] if nf else None})
        docs.sort(key=lambda x: (x["next"] is None, (x["next"] or {}).get("day", ""), (x["next"] or {}).get("time", "")))
        out.append({**c, "doctors": docs[:3]})
    return ok({"refused": False, "specialty": t["specialty"], "label": t["label"], "method": t["method"], "urgency": t["urgency"],
               "results": out})


# ------------------------------------------------------------------ doctors + slots
@endpoint
async def doctors(request: Request):
    auth(request)
    q = request.query_params
    spec, term, gender, lang = q.get("specialty"), (q.get("q") or "").lower(), q.get("gender"), q.get("language")
    out = []
    for d in STORE.doctors.values():
        if spec and d["specialty"] != spec:
            continue
        if term and term not in f"{d['name']} {data.SPECIALTIES[d['specialty']][0]} {d['qualification']}".lower():
            continue
        if gender and d["gender"] != gender:
            continue
        if lang and lang not in d["languages"]:
            continue
        out.append({**STORE.public_doctor(d), "next": STORE.next_free(d["id"], 3), "today_open": len(STORE.open_slots(d["id"], STORE.today()))})
    out.sort(key=lambda x: (not x["next"], (x["next"] or [{"day": "9", "time": "9"}])[0]["day"], (x["next"] or [{"time": "9"}])[0]["time"]))
    return ok(out)


@endpoint
async def doctor_slots(request: Request):
    auth(request)
    did = int(request.path_params["did"])
    d = STORE.get_doctor(did)
    if not d:
        raise Err(404, "Doctor not found.")
    day = request.query_params.get("day") or STORE.today()
    days = [{"day": STORE.day_offset(n), "open": len(STORE.open_slots(did, STORE.day_offset(n)))} for n in range(14)]
    return ok({"doctor": STORE.public_doctor(d), "day": day, "slots": [STORE.slot_view(s) for s in STORE.open_slots(did, day)], "days": days})


# ------------------------------------------------------------------ appointments
@endpoint
async def appointments_list(request: Request):
    u, q = auth(request), request.query_params
    if u["role"] == "patient" or q.get("scope") == "mine":
        return ok(STORE.appointments_for(pid_of(u, q.get("patient_id"))))
    return ok(STORE.list_appointments(day=q.get("day") or None, status=q.get("status"), doctor_id=q.get("doctor_id") or None,
                                      q=q.get("q"), specialty=q.get("specialty") or None, upcoming=q.get("upcoming") == "1"))


@endpoint
async def appointment_create(request: Request):
    u, b = auth(request), await body_of(request)
    pid = pid_of(u, b.get("patient_id"))
    res = pipeline.manual_book(STORE, pid, str(b.get("slot_id") or ""), str(b.get("reason") or "")[:120], "walk-in" if u["role"] == "admin" else "manual")
    if not res["ok"]:
        raise Err(409, res["reason"].capitalize() + ".")
    return ok(res)


@endpoint
async def appointment_status(request: Request):
    admin(request)
    b = await body_of(request)
    res = STORE.set_status(int(request.path_params["aid"]), str(b.get("status")))
    if not res["ok"]:
        raise Err(400, res["reason"].capitalize() + ".")
    return ok(STORE.appt_view(STORE.appts[int(request.path_params["aid"])]))


@endpoint
async def appointment_cancel(request: Request):
    u, b = auth(request), await body_of(request)
    a = STORE.appts.get(int(request.path_params["aid"]))
    if not can_touch(u, a):
        raise Err(404, "Appointment not found.")
    res = STORE.cancel_appointment(a["id"], str(b.get("reason") or "")[:200] or None)
    if not res["ok"]:
        raise Err(400, res["reason"].capitalize() + ".")
    return ok(res)


@endpoint
async def appointment_alternatives(request: Request):
    u = auth(request)
    a = STORE.appts.get(int(request.path_params["aid"]))
    if not can_touch(u, a):
        raise Err(404, "Appointment not found.")
    d = STORE.doctors[a["doctor_id"]]
    same = STORE.next_free(d["id"], 8)
    others = []
    for o in STORE.doctors_by_specialty(d["specialty"]):
        if o["id"] != d["id"]:
            nf = STORE.next_free(o["id"], 3)
            if nf:
                others.append({**STORE.public_doctor(o), "slots": nf})
    others.sort(key=lambda x: (x["slots"][0]["day"], x["slots"][0]["time"]))
    return ok({"appointment": STORE.appt_view(a), "same_doctor": same, "other_doctors": others[:4]})


@endpoint
async def appointment_reschedule(request: Request):
    u, b = auth(request), await body_of(request)
    a = STORE.appts.get(int(request.path_params["aid"]))
    if not can_touch(u, a):
        raise Err(404, "Appointment not found.")
    res = STORE.reschedule(a["id"], str(b.get("slot_id") or ""))
    if not res["ok"]:
        raise Err(409, res["reason"].capitalize() + ".")
    new = STORE.appts[res["appointment_id"]]
    d = STORE.doctors[new["doctor_id"]]
    n = pipeline.notify_agent.confirmation(STORE, new["patient_id"], {"specialty_label": data.SPECIALTIES[d["specialty"]][0], "doctor": d["name"]},
                                           {**res, "room": d["room"]})
    return ok({**res, "appointment": STORE.appt_view(new), "message": n["message"]})


@endpoint
async def appointment_ics(request: Request):
    u = auth(request) if request.headers.get("authorization") else None
    tok = request.query_params.get("t")
    u = u or read_token(tok)
    a = STORE.appts.get(int(request.path_params["aid"]))
    if not u or not can_touch(u, a):
        raise Err(404, "Appointment not found.")
    v = STORE.appt_view(a)
    start = datetime.fromisoformat(f"{a['day']}T{a['time']}:00")
    end = start + timedelta(minutes=v["duration"] or 30)
    f = lambda x: x.strftime("%Y%m%dT%H%M%S")
    ics = "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//CarePath//EN", "BEGIN:VEVENT", f"UID:{v['ref']}@carepath",
                       f"DTSTAMP:{f(STORE.now())}", f"DTSTART;TZID={STORE.tz}:{f(start)}", f"DTEND;TZID={STORE.tz}:{f(end)}",
                       f"SUMMARY:{v['specialty_label']} with {v['doctor']}", f"LOCATION:CarePath Hospital, Room {v['room']}",
                       f"DESCRIPTION:Ref {v['ref']}. Please arrive 10 minutes early.", "END:VEVENT", "END:VCALENDAR", ""])
    return Response(ics, media_type="text/calendar", headers={"Content-Disposition": f'attachment; filename="{v["ref"]}.ics"'})


# ------------------------------------------------------------------ patients (front desk)
@endpoint
async def patients_list(request: Request):
    admin(request)
    q = request.query_params
    return ok(STORE.search_patients(q.get("q") or "", q.get("status") or "all"))


@endpoint
async def patient_create(request: Request):
    admin(request)
    b = await body_of(request)
    name = re.sub(r"\s+", " ", str(b.get("name") or "")).strip()
    if len(name) < 2:
        raise Err(400, "Enter the patient's name.")
    digits = re.sub(r"\D", "", str(b.get("phone") or ""))
    if digits and len(digits) < 10:
        raise Err(400, "Phone number should have 10 digits.")
    age = int(b["age"]) if str(b.get("age") or "").isdigit() else None
    gender = b.get("gender") if b.get("gender") in ("Female", "Male", "Other") else None
    pid = STORE.create_patient(name, digits[-10:] or None, age, gender, str(b.get("notes") or "")[:300])
    return ok({"id": pid, "patient": STORE.patient_view(STORE.patients[pid])})


@endpoint
async def patient_detail(request: Request):
    u = auth(request)
    pid = pid_of(u, request.path_params["pid"]) if u["role"] == "admin" else int(u["patient_id"])
    p = STORE.get_patient(pid)
    return ok({"patient": STORE.patient_view(p), "memory": STORE.memory(pid), "feedback": STORE.feedback_summary(pid),
               "appointments": STORE.appointments_for(pid), "waitlist": STORE.waitlist_view(pid),
               "notifications": STORE.notifications_for(pid, 10)})


@endpoint
async def patient_update(request: Request):
    u, b = auth(request), await body_of(request)
    pid = pid_of(u, request.path_params["pid"]) if u["role"] == "admin" else int(u["patient_id"])
    fields = {k: b.get(k) for k in ("name", "phone", "age", "gender", "notes") if k in b}
    if "phone" in fields:
        digits = re.sub(r"\D", "", str(fields["phone"] or ""))
        if digits and len(digits) < 10:
            raise Err(400, "Phone number should have 10 digits.")
        fields["phone"] = digits[-10:] or None
    if "age" in fields:
        fields["age"] = int(fields["age"]) if str(fields["age"] or "").isdigit() else None
    if u["role"] != "admin":
        fields.pop("notes", None)
    return ok({"patient": STORE.patient_view(STORE.update_patient(pid, **fields))})


@endpoint
async def patient_status(request: Request):
    admin(request)
    b = await body_of(request)
    if b.get("status") not in ("active", "deactivated"):
        raise Err(400, "Unknown status.")
    res = STORE.set_patient_status(int(request.path_params["pid"]), b["status"])
    if not res["ok"]:
        raise Err(404, res["reason"].capitalize() + ".")
    return ok(res)


# ------------------------------------------------------------------ waitlist, notifications, board, analytics
@endpoint
async def waitlist(request: Request):
    u = auth(request)
    rows = STORE.waitlist_view(None if u["role"] == "admin" else u["patient_id"])
    return ok([w for w in rows if w["status"] in ("waiting", "filled")][::-1])


@endpoint
async def waitlist_remove(request: Request):
    u = auth(request)
    wid = int(request.path_params["wid"])
    w = next((x for x in STORE.waitlist if x["id"] == wid), None)
    if not w or (u["role"] != "admin" and w["patient_id"] != u["patient_id"]):
        raise Err(404, "Waitlist entry not found.")
    STORE.remove_waitlist(wid)
    return ok()


@endpoint
async def notifications(request: Request):
    u = auth(request)
    return ok(STORE.notifications_for(None if u["role"] == "admin" else u["patient_id"], 30))


@endpoint
async def schedule(request: Request):
    admin(request)
    q = request.query_params
    return ok({"day": q.get("day") or STORE.today(), "rows": STORE.day_grid(q.get("day") or STORE.today(), q.get("specialty") or None)})


@endpoint
async def stats(request: Request):
    admin(request)
    return ok(STORE.stats())


@endpoint
async def agent_runs(request: Request):
    admin(request)
    return ok(list(reversed(STORE.runs)))


@endpoint
async def system_check(request: Request):
    admin(request)
    return ok(selfcheck.run())


@endpoint
async def reset(request: Request):
    admin(request)
    STORE.reset()
    return ok()


@endpoint
async def settings(request: Request):
    admin(request)
    if request.method == "POST":
        b = await body_of(request)
        if "enabled" in b:
            llm.CONFIG["enabled"] = bool(b["enabled"])
    return ok({"llm": llm.status(), "tz": str(STORE.tz), "version": "2.0"})


@endpoint
async def settings_test(request: Request):
    admin(request)
    b = await body_of(request)
    return ok(llm.test(str(b.get("provider") or "")))


@endpoint
async def health(request: Request):
    return ok({"ok": True, "python": sys.version.split()[0], "uptime_s": round(time.time() - START), "llm": llm.status()["order"],
               "doctors": len(STORE.doctors), "slots": len(STORE.slots), "storage": "in-memory"})


# ------------------------------------------------------------------ static files (Vercel serves /public itself; this is the local fallback)
async def static(request: Request):
    path = request.path_params.get("path") or "index.html"
    full = os.path.realpath(os.path.join(PUBLIC, path))
    if path.startswith("api") or not full.startswith(os.path.realpath(PUBLIC) + os.sep) or not os.path.isfile(full):
        return JSONResponse({"detail": f"Not found: {request.url.path}"}, status_code=404)
    return FileResponse(full, headers={"Cache-Control": "no-cache"} if full.endswith((".js", ".css", ".html")) else {})


A = "/api"
routes = [
    Route(f"{A}/health", health), Route(f"{A}/auth/login", login, methods=["POST"]), Route(f"{A}/bootstrap", bootstrap),
    Route(f"{A}/agent/request", agent_request, methods=["POST"]), Route(f"{A}/agent/decide", agent_decide, methods=["POST"]),
    Route(f"{A}/triage", triage_api, methods=["POST"]), Route(f"{A}/doctors", doctors),
    Route(f"{A}/doctors/{{did:int}}/slots", doctor_slots),
    Route(f"{A}/appointments", appointments_list), Route(f"{A}/appointments/new", appointment_create, methods=["POST"]),
    Route(f"{A}/appointments/{{aid:int}}/status", appointment_status, methods=["POST"]),
    Route(f"{A}/appointments/{{aid:int}}/cancel", appointment_cancel, methods=["POST"]),
    Route(f"{A}/appointments/{{aid:int}}/alternatives", appointment_alternatives),
    Route(f"{A}/appointments/{{aid:int}}/reschedule", appointment_reschedule, methods=["POST"]),
    Route(f"{A}/appointments/{{aid:int}}/ics", appointment_ics),
    Route(f"{A}/patients", patients_list), Route(f"{A}/patients/new", patient_create, methods=["POST"]),
    Route(f"{A}/patients/{{pid:int}}", patient_detail), Route(f"{A}/patients/{{pid:int}}/update", patient_update, methods=["POST"]),
    Route(f"{A}/patients/{{pid:int}}/status", patient_status, methods=["POST"]),
    Route(f"{A}/waitlist", waitlist), Route(f"{A}/waitlist/{{wid:int}}/remove", waitlist_remove, methods=["POST"]),
    Route(f"{A}/notifications", notifications), Route(f"{A}/schedule", schedule), Route(f"{A}/stats", stats),
    Route(f"{A}/agents/runs", agent_runs), Route(f"{A}/admin/check", system_check, methods=["POST"]),
    Route(f"{A}/admin/reset", reset, methods=["POST"]), Route(f"{A}/settings", settings, methods=["GET", "POST"]),
    Route(f"{A}/settings/test", settings_test, methods=["POST"]),
    Route("/", static), Route("/{path:path}", static),
]


class RouteFix:
    """Makes routing independent of how the host rewrites URLs: the browser calls /api/index?__r=/route and this
    turns it back into /api/route. (Same trick the original Vercel deployment used.)"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope.get("path", "") or "/"
            r = parse_qs((scope.get("query_string") or b"").decode()).get("__r")
            new = path
            if r:
                new = "/api" + (r[0] if r[0].startswith("/") else "/" + r[0])
                rest = "&".join(p for p in (scope.get("query_string") or b"").decode().split("&") if not p.startswith("__r="))
                scope = dict(scope, query_string=rest.encode())
            elif path in ("/api/index", "/api/index.py"):
                new = "/api/health"
            if new != path:
                scope = dict(scope, path=new, raw_path=new.encode())
        await self.app(scope, receive, send)


async def http_error(request: Request, exc: HTTPException):
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


_app = Starlette(routes=routes, exception_handlers={HTTPException: http_error})
app = RouteFix(_app)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")), log_level="warning")
