"""FastAPI backend for Vercel (Python serverless). All API routes live under /api/*; the web UI in public/ is also served as a fallback.

State that Streamlit kept in st.session_state (chat transcript, graph state) is stored server-side in MongoDB
(`chat_states`), keyed by session + patient, so a client can never tamper with proposals before booking.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import sys
import time
from typing import Any, Dict, Optional

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from urllib.parse import parse_qs

from fastapi import FastAPI
from fastapi import Depends, HTTPException, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import db
import llm
import memory
import cache

app = FastAPI(title="Hospital AI", docs_url=None, redoc_url=None)


class RouteFix:
    """Makes routing independent of how Vercel rewrites the URL.

    The browser calls /api/index?__r=/auth/login (a real function URL that never needs a rewrite).
    This middleware turns that back into /api/auth/login before FastAPI routes it.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope.get("path", "") or "/"
            r = parse_qs((scope.get("query_string") or b"").decode()).get("__r")
            new = path
            if r:
                new = "/api" + (r[0] if r[0].startswith("/") else "/" + r[0])
            elif path in ("/api/index", "/api/index.py", "/index", "/index.py"):
                new = "/api/health"
            if new != path:
                scope = dict(scope, path=new, raw_path=new.encode())
        await self.app(scope, receive, send)


app.add_middleware(GZipMiddleware, minimum_size=800)
app.add_middleware(RouteFix)


@app.exception_handler(404)
async def not_found(request: Request, exc):
    detail = getattr(exc, "detail", "Not Found")
    return JSONResponse({"detail": f"{detail}: {request.method} {request.url.path}"}, status_code=404)
_agent = None
_ready = False
TOKEN_TTL = int(os.getenv("SESSION_TTL_SECONDS", str(7 * 24 * 3600)))
ATLAS_URL = os.getenv("ATLAS_URL") or "https://cloud.mongodb.com/"
DEMO_PATIENTS = {1: ("Anita", "9876543210"), 2: ("Ravi", "9123456780")}


# ------------------------------------------------------------------ demo sign-in (stateless: no passwords, nothing stored)
def _secret() -> bytes:
    return (os.getenv("SESSION_SECRET") or "carepath-demo-secret").encode()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(t: str) -> bytes:
    return base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))


def make_token(user: Dict[str, Any]) -> str:
    body = _b64(json.dumps(dict(user, exp=int(time.time()) + TOKEN_TTL), separators=(",", ":")).encode())
    sig = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def read_token(tok: Optional[str]) -> Optional[Dict[str, Any]]:
    try:
        body, sig = (tok or "").split(".")
        good = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good):
            return None
        d = json.loads(_unb64(body))
        return d if d.get("exp", 0) > time.time() else None
    except Exception:  # noqa: BLE001
        return None


def is_admin(s) -> bool:
    return bool(s and s.get("role") == "admin")


def verify_patient_access(s, target: int) -> bool:
    if is_admin(s):
        return True
    return bool(s and s.get("role") == "patient" and s.get("patient_id") is not None and int(s["patient_id"]) == int(target))


def _graph():
    """Lazy import so a LangGraph problem can never block sign-in (auth only needs MongoDB)."""
    import graph as g
    return g


def ensure_db():
    """Connect to MongoDB, create indexes and seed demo data once per warm instance."""
    global _ready
    if not _ready:
        try:
            db.init_db()
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            raise HTTPException(503, f"Database unavailable: {type(e).__name__}: {str(e)[:300]}")
        _ready = True


def agent():
    global _agent
    ensure_db()
    if _agent is None:
        try:
            _agent = _graph().build()
        except Exception as e:  # noqa: BLE001
            raise HTTPException(503, f"Agent engine failed to start: {type(e).__name__}: {str(e)[:300]}")
    return _agent


def jsonable(o):
    return json.loads(json.dumps(o, default=str))


# ------------------------------------------------------------------ settings (persisted: instances are stateless)
_settings_cache = {"t": 0.0, "d": {}}


def load_settings(force: bool = False):
    """Settings rarely change, so cache them for 20s instead of querying MongoDB on every request."""
    now = time.time()
    if force or now - _settings_cache["t"] > 20:
        _settings_cache["d"] = db.get_db()["settings"].find_one({"_id": "app"}) or {}
        _settings_cache["t"] = now
    d = _settings_cache["d"]
    llm.CONFIG["use_llm"] = d.get("use_llm", True)
    llm.CONFIG["llm_planner"] = d.get("llm_planner", False)
    if d.get("model"):
        llm.CONFIG["model"] = d["model"]
    if d.get("pollinations_model"):
        llm.CONFIG["pollinations_model"] = d["pollinations_model"]
    memory.CONFIG["min_sim"] = d.get("min_sim", 0.5)
    return d


# ------------------------------------------------------------------ auth dependencies
def current(request: Request) -> Dict[str, Any]:
    h = request.headers.get("authorization", "")
    s = read_token(h[7:].strip() if h.lower().startswith("bearer ") else None)
    if not s:
        raise HTTPException(401, "Not signed in")
    ensure_db()
    try:
        load_settings()
    except Exception:  # noqa: BLE001  (settings are optional; defaults apply)
        pass
    return s


def admin_only(s=Depends(current)):
    if not is_admin(s):
        raise HTTPException(403, "Administrator role required")
    return s


def pid_for(s, requested: Optional[int]) -> int:
    if s.get("role") == "patient":
        return int(s["patient_id"])  # patients are always pinned to their own record
    return int(requested) if requested is not None else 1


# ------------------------------------------------------------------ models
class Login(BaseModel):
    """One-click demo sign-in. role = admin | patient. patient_id 1/2 = demo patients; otherwise give a name."""
    role: str = "patient"
    patient_id: Optional[int] = None
    name: Optional[str] = None
    phone: Optional[str] = None


class Turn(BaseModel):
    patient_id: Optional[int] = None
    text: str
    sim_conflict: bool = False
    window: int = 60


class PidBody(BaseModel):
    patient_id: Optional[int] = None


class Phone(BaseModel):
    patient_id: Optional[int] = None
    phone: str


class Reason(BaseModel):
    reason: Optional[str] = None


class NewPatient(BaseModel):
    name: str
    phone: str
    age: Optional[int] = None
    gender: Optional[str] = None
    notes: Optional[str] = None


class Settings(BaseModel):
    use_llm: Optional[bool] = None
    llm_planner: Optional[bool] = None
    model: Optional[str] = None
    pollinations_model: Optional[str] = None
    min_sim: Optional[float] = None


# ------------------------------------------------------------------ auth routes
def _ensure_demo_patient(pid: int):
    name, phone = DEMO_PATIENTS[pid]
    d = db.get_db()
    if not d["patients"].find_one({"id": pid}):
        d["patients"].insert_one({"id": pid, "name": name, "phone": phone, "status": "active"})
    d["counters"].update_one({"_id": "patients"}, {"$max": {"seq": max(DEMO_PATIENTS)}}, upsert=True)


def _signin(b: Login) -> Dict[str, Any]:
    role = (b.role or "patient").strip().lower()
    if role == "admin":
        user = {"user_id": db.DEMO_ADMIN_ID, "email": "admin@demo.carepath", "name": "Hospital Administrator",
                "role": "admin", "patient_id": None}
        return user
    ensure_db()
    if b.patient_id in DEMO_PATIENTS:
        pid = int(b.patient_id)
        _ensure_demo_patient(pid)
        name = db.get_patient(pid).get("name") or DEMO_PATIENTS[pid][0]
    else:
        name = (b.name or "").strip()
        if len(name) < 2:
            raise HTTPException(400, "Please enter your name (at least 2 characters).")
        phone = re.sub(r"\D", "", b.phone or "")[-10:] or None
        found = db.get_db()["patients"].find_one({"name": {"$regex": "^" + re.escape(name) + "$", "$options": "i"}})
        pid = int(found["id"]) if found else db.create_patient(name, phone)
        name = (found or {}).get("name") or name
    slug = re.sub(r"[^a-z0-9]+", ".", name.lower()).strip(".") or "patient"
    return {"user_id": pid, "email": f"{slug}@demo.carepath", "name": name, "role": "patient", "patient_id": pid}


@app.post("/api/auth/login")
def login(b: Login):
    user = _signin(b)
    return {"ok": True, "token": make_token(user), "user": user}


@app.post("/api/auth/register")
def register(b: Login):
    b.role, b.patient_id = "patient", None
    return login(b)


@app.post("/api/auth/logout")
def logout():
    return {"ok": True}  # tokens are stateless; the browser simply forgets it


@app.get("/api/me")
def me(s=Depends(current)):
    out = {"user": {k: s.get(k) for k in ("user_id", "email", "name", "role", "patient_id")},
           "atlas_url": ATLAS_URL if is_admin(s) else None}
    if is_admin(s):
        out["patients"] = jsonable(db.list_patients())
    return out


# ------------------------------------------------------------------ patients
@app.get("/api/patients/{pid}/context")
def patient_context(pid: int, s=Depends(current)):
    pid = pid_for(s, pid)
    p = db.get_patient(pid)
    return jsonable({"id": pid, "name": p.get("name"), "status": p.get("status", "active"),
                     "phone": db.mask_phone(p.get("phone")), "age": p.get("age"), "gender": p.get("gender"),
                     "preferred_doctor": memory.get_memory(pid).get("preferred_doctor", "None on record"),
                     "memory": memory.get_memory(pid), "feedback": db.get_feedback_summary(pid)})


@app.get("/api/patients")
def patients(_=Depends(admin_only)):
    return jsonable(db.list_patients())


@app.post("/api/patients")
def new_patient(b: NewPatient, _=Depends(admin_only)):
    digits = re.sub(r"\D", "", b.phone)
    if not b.name.strip():
        raise HTTPException(400, "Patient name cannot be empty.")
    if len(digits) < 10:
        raise HTTPException(400, "Enter a valid 10-digit phone number.")
    gender = b.gender if b.gender and b.gender != "Prefer not to say" else None
    pid = db.create_patient(b.name.strip(), digits[-10:], b.age, gender, (b.notes or "").strip() or None)
    return {"id": pid}


@app.get("/api/patients/{pid}/details")
def patient_details(pid: int, s=Depends(current)):
    pid = pid_for(s, pid)
    return jsonable(db.get_patient_details(pid))


@app.post("/api/patients/{pid}/deactivate")
def deactivate(pid: int, b: Reason, s=Depends(admin_only)):
    res = db.deactivate_patient(pid, s["user_id"], b.reason)
    if not res.get("ok"):
        raise HTTPException(400, str(res.get("reason")))
    return jsonable(res)


@app.post("/api/patients/{pid}/reactivate")
def reactivate(pid: int, b: Reason, s=Depends(admin_only)):
    res = db.reactivate_patient(pid, s["user_id"], b.reason)
    if not res.get("ok"):
        raise HTTPException(400, str(res.get("reason")))
    return jsonable(res)


# ------------------------------------------------------------------ chat / agents
def _key(s, pid):
    return f"{s['role']}:{s['user_id']}:{pid}"


def _load(s, pid):
    return db.get_db()["chat_states"].find_one({"_id": _key(s, pid)}) or {"chat": [], "state": None, "pending": None, "asking": None}


def _save(s, pid, doc):
    doc = jsonable({k: v for k, v in doc.items() if k != "_id"})
    db.get_db()["chat_states"].update_one({"_id": _key(s, pid)}, {"$set": doc}, upsert=True)


def _view(doc):
    st = doc.get("state") or {}
    return {"chat": doc["chat"], "asking": doc.get("asking"), "outcome": st.get("outcome"),
            "proposal": (st.get("bids") or [None])[0] if st.get("outcome") == "awaiting_approval" else None,
            "state": st}


def _run_turn(s, pid, doc, text, sim, window):
    out = agent().invoke({"user_text": text, "patient_id": pid, "stage": "plan", "simulate_conflict": sim,
                          "window": window, "trace": [], "acl": [], "agent_sequence": []})
    out = dict(out, sim_conflict=sim, window=window)
    doc["pending"], doc["state"] = text, out
    doc["asking"] = out["missing"][0] if out.get("outcome") == "need_info" and out.get("missing") else None
    doc["chat"].append(["assistant", out.get("reply", "")])


@app.get("/api/chat")
def chat_get(patient_id: Optional[int] = None, s=Depends(current)):
    pid = pid_for(s, patient_id)
    return jsonable(_view(_load(s, pid)))


@app.post("/api/chat/turn")
def chat_turn(b: Turn, s=Depends(current)):
    pid = pid_for(s, b.patient_id)
    if db.get_patient(pid).get("status") == "deactivated":
        raise HTTPException(403, "Patient profile is deactivated")
    doc = _load(s, pid)
    raw = b.text.strip()
    if not raw:
        raise HTTPException(400, "Empty message")
    doc["chat"].append(["user", raw])
    digits = re.sub(r"\D", "", raw)
    short = len(raw.split()) <= 4
    asking, pending = doc.get("asking"), doc.get("pending")
    if asking == "phone" and len(digits) >= 10:
        db.set_phone(pid, digits[-10:])
        doc["chat"].append(["assistant", "Thank you, phone number saved to your profile."])
        _run_turn(s, pid, doc, pending, b.sim_conflict, b.window)
    elif asking == "phone" and short:
        doc["chat"].append(["assistant", "Please enter a valid 10-digit phone number for appointment confirmation."])
    elif asking == "specialty" and short and pending:
        _run_turn(s, pid, doc, pending + " " + raw, b.sim_conflict, b.window)
    else:
        _run_turn(s, pid, doc, raw, b.sim_conflict, b.window)
    _save(s, pid, doc)
    return jsonable(_view(doc))


@app.post("/api/chat/approve")
def chat_approve(b: PidBody, s=Depends(current)):
    pid = pid_for(s, b.patient_id)
    doc = _load(s, pid)
    st = doc.get("state")
    if not st or st.get("outcome") != "awaiting_approval":
        raise HTTPException(400, "No proposal awaiting approval")
    if int(st["patient_id"]) != pid:
        raise HTTPException(403, "Access denied")
    out = agent().invoke(dict(st, stage="execute"))
    doc["state"] = out
    doc["chat"].append(["assistant", out.get("reply", "Appointment confirmed.")])
    _save(s, pid, doc)
    return jsonable(_view(doc))


@app.post("/api/chat/reject")
def chat_reject(b: PidBody, s=Depends(current)):
    pid = pid_for(s, b.patient_id)
    doc = _load(s, pid)
    st = doc.get("state")
    if not st or st.get("outcome") != "awaiting_approval":
        raise HTTPException(400, "No proposal awaiting approval")
    new = _graph().reject(st)
    if new.get("stage") == "waitlist":
        new = agent().invoke(new)
    doc["state"] = new
    doc["chat"].append(["assistant", new.get("reply", "Alternative explored.")])
    _save(s, pid, doc)
    return jsonable(_view(doc))


@app.post("/api/chat/clear")
def chat_clear(b: PidBody, s=Depends(current)):
    pid = pid_for(s, b.patient_id)
    db.get_db()["chat_states"].delete_one({"_id": _key(s, pid)})
    return {"ok": True}


# ------------------------------------------------------------------ appointments
@app.get("/api/appointments")
def appointments(patient_id: Optional[int] = None, all: bool = False, s=Depends(current)):
    if all:
        if not is_admin(s):
            raise HTTPException(403, "Administrator role required")
        return jsonable(db.list_all_appointments())
    return jsonable(db.appointments_for(pid_for(s, patient_id)))


@app.post("/api/appointments/{aid}/cancel")
def cancel(aid: int, b: Reason, s=Depends(current)):
    appt = db.get_db()["appointments"].find_one({"id": aid})
    if not appt or not verify_patient_access(s, int(appt["patient_id"])):
        raise HTTPException(404, "Appointment not found")
    # Ownership was verified above, so a patient may cancel their own booking (the demo has no separate staff accounts).
    res = db.cancel_appointment(aid, s["user_id"] if is_admin(s) else db.DEMO_ADMIN_ID, b.reason)
    if not res.get("ok"):
        raise HTTPException(400, str(res.get("reason")))
    return jsonable(res)


# ------------------------------------------------------------------ dashboards / admin
@app.get("/api/overview")
def overview(s=Depends(current)):
    if is_admin(s):
        appts = list(db.get_db()["appointments"].find({}, {"status": 1}))
    else:
        appts = db.appointments_for(pid_for(s, None))
    return jsonable({"confirmed": sum(a.get("status") == "confirmed" for a in appts),
                     "cancelled": sum(a.get("status") == "cancelled" for a in appts),
                     "db": db.get_db_stats() if is_admin(s) else None,
                     "cache": cache.cache.get_stats_summary() if is_admin(s) else None,
                     "backend": llm.backend()})


_HIDDEN_FIELDS = {"password_hash", "password", "salt", "token", "secret"}


def _db_names():
    return sorted(n for n in db.get_db().list_collection_names() if not n.startswith("system."))


@app.get("/api/db/collections")
def db_collections(_=Depends(admin_only)):
    d = db.get_db()
    _, uri = db.mongo_uri_source()
    host = re.sub(r"^mongodb(\+srv)?://", "", uri).split("@")[-1].split("/")[0].split("?")[0]  # never include credentials
    cols = [{"name": n, "count": d[n].estimated_document_count()} for n in _db_names()]
    return {"database": d.name, "host": host, "atlas_url": ATLAS_URL, "collections": cols}


@app.get("/api/db/browse")
def db_browse(collection: str, skip: int = 0, limit: int = 15, _=Depends(admin_only)):
    if collection not in _db_names():
        raise HTTPException(404, "Unknown collection")
    d = db.get_db()
    limit, skip = max(1, min(int(limit), 50)), max(0, int(skip))
    docs = list(d[collection].find({}, {"_id": 0}).skip(skip).limit(limit))
    docs = [{k: v for k, v in x.items() if k not in _HIDDEN_FIELDS} for x in docs]
    return jsonable({"collection": collection, "total": d[collection].estimated_document_count(), "skip": skip, "limit": limit, "docs": docs})


@app.get("/api/settings")
def settings_get(_=Depends(admin_only)):
    return {"use_llm": llm.CONFIG["use_llm"], "llm_planner": llm.CONFIG["llm_planner"], "model": llm.get_model(),
            "pollinations_model": llm.CONFIG["pollinations_model"], "min_sim": memory.CONFIG["min_sim"],
            "backend": llm.backend(), "models": llm.SUPPORTED_MODELS,
            "keys": {"groq": bool(llm._key("groq")), "pollinations": bool(os.getenv("POLLINATIONS_API_KEY"))}}


@app.post("/api/settings")
def settings_set(b: Settings, _=Depends(admin_only)):
    upd = {k: v for k, v in b.dict().items() if v is not None}
    db.get_db()["settings"].update_one({"_id": "app"}, {"$set": upd}, upsert=True)
    load_settings(force=True)
    return settings_get()


@app.post("/api/cache/purge")
def purge(_=Depends(admin_only)):
    cache.cache.clear_all()
    return {"ok": True}


@app.post("/api/admin/reset")
def reset(_=Depends(admin_only)):
    db.reset()
    return {"ok": True}


@app.post("/api/admin/evaluate")
def evaluate(_=Depends(admin_only)):
    test_db = os.getenv("MONGODB_TEST_DB", "hospital_agent_test")
    db.init_db(db_name=test_db)
    rows, passed = [], 0
    graph = _graph()
    test_agent = graph.build()
    for name, text, p_id, sim, expect in graph.SCENARIOS:
        db.reset(db_name=test_db)
        out = graph.run_scenario(test_agent, text, p_id, sim=sim, window=60, db_name=test_db)
        doc = (out["bids"][0].get("doctor_name") or out["bids"][0].get("doctor")) if out.get("outcome") == "booked" and out.get("bids") else None
        ok = out.get("outcome") == expect["outcome"] and doc == expect["doctor"]
        passed += ok
        rows.append({"scenario": name, "expected": f"{expect['outcome']} / {expect['doctor'] or 'None'}",
                     "actual": f"{out.get('outcome')} / {doc or 'None'}", "pass": ok})
    db.reset(db_name=test_db)
    return {"rows": rows, "passed": passed, "total": len(rows)}


@app.get("/api/health")
def health():
    """Diagnostics for deployment problems. Never returns secrets - only booleans / names."""
    info = {"ok": True, "llm": llm.backend(), "python": sys.version.split()[0]}
    var, _ = db.mongo_uri_source()
    info["mongo_env_var"] = var or "NOT SET (falling back to localhost - this will fail on Vercel)"
    info["keys"] = {"groq": bool(llm._key("groq")), "pollinations": bool(os.getenv("POLLINATIONS_API_KEY"))}
    try:
        db.get_client().admin.command("ping")
        info["mongo"] = "connected"
        ensure_db()
        d = db.get_db()
        info["users"] = d["users"].count_documents({})
        info["patients"] = d["patients"].count_documents({})
    except HTTPException as e:
        info.update(ok=False, mongo="error", error=e.detail)
    except Exception as e:  # noqa: BLE001
        info.update(ok=False, mongo="error", error=f"{type(e).__name__}: {str(e)[:300]}")
    try:
        _graph()
        info["agent_engine"] = "importable"
    except Exception as e:  # noqa: BLE001
        info.update(ok=False, agent_engine=f"{type(e).__name__}: {str(e)[:300]}")
    return info


# ------------------------------------------------------------------ static web UI (fallback)
# Vercel normally serves public/ from its CDN before the request reaches Python. If it does not, these routes do.
from fastapi.responses import FileResponse  # noqa: E402

PUBLIC = os.path.join(ROOT, "public")


@app.get("/")
def home():
    return FileResponse(os.path.join(PUBLIC, "index.html"))


@app.get("/{file_path:path}")
def static_files(file_path: str):
    full = os.path.realpath(os.path.join(PUBLIC, file_path))
    if file_path.startswith("api") or not full.startswith(os.path.realpath(PUBLIC) + os.sep) or not os.path.isfile(full):
        raise HTTPException(404, "Not Found")
    return FileResponse(full)
