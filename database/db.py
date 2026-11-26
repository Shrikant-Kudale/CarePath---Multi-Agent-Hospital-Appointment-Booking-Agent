"""MongoDB database layer + hospital environment tools (migrated from SQLite to PyMongo).

Collections:
  - doctors
  - patients
  - slots
  - appointments
  - memory
  - feedback
  - waitlist
  - notifications
  - counters (internal for atomic auto-increment integer IDs)

Features:
  - Atomic booking via find_one_and_update (no double-booking)
  - Read-back verification from MongoDB before confirming booking
  - Safe rollback on insertion or verification failures
  - Support for multi-database isolation (live hospital_agent vs test hospital_agent_test)
  - Indexing on all key search fields
  - Thread-safe auto-incrementing integer IDs
  - In-memory TTLCache integration (cachetools) with hit/miss tracking and invalidation
  - Robust appointments_for query supporting int and string IDs
"""
import os
import sqlite3
from datetime import date, timedelta, datetime
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv
from pymongo import MongoClient, ReturnDocument, ASCENDING

from cache import cache

load_dotenv()

_URI_ENV_NAMES = ("MONGODB_URI", "MONGO_URI", "MONGODB_URL", "MONGO_URL", "MONGODB_ATLAS_URI", "DATABASE_URL")


def _clean_env(v):
    """Vercel users often paste values wrapped in quotes or with stray whitespace."""
    return (v or "").strip().strip('"').strip("'").strip()


def mongo_uri_source():
    """Return (env_var_name, uri) for the first configured Mongo connection string."""
    for n in _URI_ENV_NAMES:
        v = _clean_env(os.getenv(n))
        if v:
            return n, v
    return None, "mongodb://localhost:27017"


MONGODB_URI = mongo_uri_source()[1]
MONGODB_DB = _clean_env(os.getenv("MONGODB_DB")) or "hospital_agent"

_client: Optional[MongoClient] = None


def get_client() -> MongoClient:
    global _client
    if _client is None:
        # Re-read at connect time (serverless cold starts) and allow time for Atlas DNS/TLS handshakes.
        _client = MongoClient(
            mongo_uri_source()[1],
            serverSelectionTimeoutMS=int(os.getenv("MONGODB_TIMEOUT_MS", "8000")),
            connectTimeoutMS=int(os.getenv("MONGODB_TIMEOUT_MS", "8000")),
            maxPoolSize=int(os.getenv("MONGODB_MAX_POOL", "10")),
            retryWrites=True,
        )
    return _client


def get_db(db_name: Optional[str] = None):
    target = db_name or _clean_env(os.getenv("MONGODB_DB")) or MONGODB_DB or "hospital_agent"
    return get_client()[target]


ORIGINAL_DOCTORS = [
    (1, "Dr. Mehta", "cardiology"), (2, "Dr. Rao", "cardiology"),
    (3, "Dr. Iyer", "cardiology"), (4, "Dr. Khan", "cardiology"),
    (5, "Dr. Sharma", "neurology"), (6, "Dr. Patil", "dermatology"),
    (7, "Dr. Joshi", "orthopedics"), (8, "Dr. Desai", "general"),
    (9, "Dr. Kulkarni", "pediatrics"),
]

# Tomorrow's busy windows (doctor_id -> [start, end)) so the demo has a clear earliest slot + retry path
BLOCK = {
    1: ("15:00", "16:30"),
    2: ("15:00", "15:30"),
    3: ("15:00", "23:59"),
    4: ("15:00", "16:00"),
    9: ("15:00", "23:59")  # Tomorrow Dr. Kulkarni has no slots after 3 PM, so planner relaxes day
}


def day_offset(n: int) -> str:
    return (date.today() + timedelta(days=n)).isoformat()


def _times() -> List[str]:
    return [f"{h:02d}:{m:02d}" for h in range(9, 18) for m in (0, 30)]  # 09:00 .. 17:30


def get_next_sequence(name: str, initial: int = 1, db_name: Optional[str] = None) -> int:
    """Atomic auto-incrementing integer sequence generator."""
    db_inst = get_db(db_name)
    doc = db_inst["counters"].find_one_and_update(
        {"_id": name},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER
    )
    return int(doc["seq"])


def set_sequence(name: str, val: int, db_name: Optional[str] = None):
    db_inst = get_db(db_name)
    db_inst["counters"].update_one({"_id": name}, {"$set": {"seq": val}}, upsert=True)


def init_indexes(db_name: Optional[str] = None):
    """Create indexes across collections. A failure on one index (e.g. pre-existing hand-made
    documents that violate a unique index) is logged and skipped so the API still starts."""
    db_inst = get_db(db_name)
    A = ASCENDING
    specs = [
        ("doctors", [("id", A)], {"unique": True}),
        ("doctors", [("specialty", A)], {}),
        ("slots", [("id", A)], {"unique": True}),
        ("slots", [("doctor_id", A), ("day", A), ("time", A), ("booked", A)], {}),
        ("patients", [("id", A)], {"unique": True}),
        ("appointments", [("id", A)], {"unique": True}),
        ("appointments", [("patient_id", A)], {}),
        ("appointments", [("slot_id", A)], {}),
        ("memory", [("patient_id", A), ("key", A)], {"unique": True}),
        ("feedback", [("patient_id", A), ("doctor_id", A)], {}),
        ("waitlist", [("patient_id", A), ("day", A)], {}),
        ("notifications", [("patient_id", A)], {}),
        ("users", [("id", A)], {"unique": True}),
        ("users", [("email", A)], {"unique": True}),
        ("users", [("patient_id", A)], {}),
        ("users", [("role", A)], {}),
        ("audit_logs", [("id", A)], {"unique": True}),
        ("audit_logs", [("appointment_id", A)], {}),
        ("audit_logs", [("admin_id", A)], {}),
    ]
    for coll, keys, opts in specs:
        try:
            db_inst[coll].create_index(keys, **opts)
        except Exception as e:  # noqa: BLE001
            print(f"[init_indexes] skipped index on {coll} {keys}: {e}")


INIT_VERSION = 2
DEMO_ADMIN_ID = 0  # stateless demo sign-in: the "Administrator" button signs in as user id 0 (nothing is stored)


def _is_admin(db_inst, admin_id: int) -> bool:
    if admin_id == DEMO_ADMIN_ID:
        return True
    u = db_inst["users"].find_one({"id": admin_id})
    return bool(u and u.get("role") == "admin")


def _clean_doc(doc: Optional[Dict]) -> Optional[Dict]:
    """Strip MongoDB internal _id field and ensure clean dictionary."""
    if not doc:
        return None
    d = dict(doc)
    d.pop("_id", None)
    if "status" not in d and ("phone" in d or "notes" in d or "gender" in d):
        d["status"] = "active"
    return d


def _seed_slots(db_inst):
    db_inst["slots"].delete_many({})
    slot_docs = []
    slot_id = 1
    for off in (0, 1, 2):
        d = day_offset(off)
        for doc_id, _, _ in ORIGINAL_DOCTORS:
            lo, hi = BLOCK.get(doc_id, ("99", "99")) if off == 1 else ("99", "99")
            for t in _times():
                slot_docs.append({
                    "id": slot_id,
                    "doctor_id": doc_id,
                    "day": d,
                    "time": t,
                    "booked": 1 if lo <= t < hi else 0
                })
                slot_id += 1
    if slot_docs:
        db_inst["slots"].insert_many(slot_docs)
    set_sequence("slots", slot_id, db_name=db_inst.name)


def migrate_from_sqlite(db_name: Optional[str] = None):
    """Migrate data from SQLite hospital.db if it exists and MongoDB is unpopulated."""
    sqlite_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hospital.db")
    if not os.path.exists(sqlite_path):
        return

    db_inst = get_db(db_name)
    if db_inst["patients"].count_documents({}) > 0:
        return  # Already populated, never overwrite automatically

    try:
        conn = sqlite3.connect(sqlite_path)
        conn.row_factory = sqlite3.Row

        # Doctors
        try:
            docs = [dict(r) for r in conn.execute("SELECT * FROM doctors")]
            for d in docs:
                db_inst["doctors"].update_one({"id": d["id"]}, {"$set": d}, upsert=True)
        except Exception:
            pass

        # Patients
        try:
            pts = [dict(r) for r in conn.execute("SELECT * FROM patients")]
            max_pid = 0
            for p in pts:
                max_pid = max(max_pid, p["id"])
                db_inst["patients"].update_one({"id": p["id"]}, {"$set": p}, upsert=True)
            if max_pid > 0:
                set_sequence("patients", max_pid, db_name=db_inst.name)
        except Exception:
            pass

        # Memory
        try:
            mems = [dict(r) for r in conn.execute("SELECT * FROM memory")]
            for m in mems:
                db_inst["memory"].update_one(
                    {"patient_id": m["patient_id"], "key": m["key"]},
                    {"$set": {"value": m["value"]}},
                    upsert=True
                )
        except Exception:
            pass

        # Feedback
        try:
            fbs = [dict(r) for r in conn.execute("SELECT * FROM feedback")]
            max_fbid = 0
            for f in fbs:
                max_fbid = max(max_fbid, f.get("id", 0))
                db_inst["feedback"].insert_one({
                    "id": f.get("id", get_next_sequence("feedback", db_name=db_inst.name)),
                    "patient_id": f["patient_id"],
                    "doctor_id": f["doctor_id"],
                    "event": f["event"]
                })
            if max_fbid > 0:
                set_sequence("feedback", max_fbid, db_name=db_inst.name)
        except Exception:
            pass

        # Appointments
        try:
            appts = [dict(r) for r in conn.execute("SELECT * FROM appointments")]
            max_aid = 0
            for a in appts:
                max_aid = max(max_aid, a["id"])
                db_inst["appointments"].update_one({"id": a["id"]}, {"$set": a}, upsert=True)
            if max_aid > 0:
                set_sequence("appointments", max_aid, db_name=db_inst.name)
        except Exception:
            pass

        conn.close()
    except Exception as e:
        print(f"Notice: SQLite migration skipped or encountered {e}")


def init_db(db_name: Optional[str] = None):
    """Initialize MongoDB collections, indexes, and initial demo data.
    NEVER deletes existing appointments or user data.
    """
    db_inst = get_db(db_name)
    today_iso = day_offset(0)
    # Fast path: a marker document means indexes/doctors/patients are already set up for today,
    # so a cold start costs one query instead of ~40 round trips to Atlas.
    try:
        mk = db_inst["settings"].find_one({"_id": "init"})
        if mk and mk.get("v") == INIT_VERSION and mk.get("day") == today_iso:
            return
    except Exception:  # noqa: BLE001
        pass
    init_indexes(db_name=db_name)

    # Attempt migration from SQLite if present
    migrate_from_sqlite(db_name=db_name)

    # Seed doctors if missing
    for did, name, spec in ORIGINAL_DOCTORS:
        db_inst["doctors"].update_one(
            {"id": did},
            {"$setOnInsert": {"id": did, "name": name, "specialty": spec}},
            upsert=True
        )

    # Seed initial demo patients if collection is completely empty
    if db_inst["patients"].count_documents({}) == 0:
        db_inst["patients"].insert_one({"id": 1, "name": "Anita", "phone": "9876543210"})
        db_inst["patients"].insert_one({"id": 2, "name": "Ravi", "phone": "9123456780"})
        set_sequence("patients", 2, db_name=db_inst.name)

        # Seed Anita's memory & feedback
        db_inst["memory"].update_one(
            {"patient_id": 1, "key": "preferred_doctor"},
            {"$set": {"value": "Dr. Mehta"}},
            upsert=True
        )
        fb_docs = [
            {"id": 1, "patient_id": 1, "doctor_id": 1, "event": "accepted"},
            {"id": 2, "patient_id": 1, "doctor_id": 1, "event": "accepted"},
            {"id": 3, "patient_id": 1, "doctor_id": 2, "event": "rejected"}
        ]
        db_inst["feedback"].insert_many(fb_docs)
        set_sequence("feedback", 3, db_name=db_inst.name)

    # Seed slots if today's slots don't exist
    if db_inst["slots"].count_documents({"day": today_iso}) == 0:
        _seed_slots(db_inst)
    try:
        db_inst["settings"].update_one({"_id": "init"}, {"$set": {"v": INIT_VERSION, "day": today_iso}}, upsert=True)
    except Exception:  # noqa: BLE001
        pass


def reset(db_name: Optional[str] = None):
    """Explicit demo reset: re-seeds slots, demo memory, and feedback.
    When called on a test database (e.g. hospital_agent_test), clears appointments.
    """
    db_inst = get_db(db_name)
    target_name = db_inst.name

    # Reset slots to default schedule
    _seed_slots(db_inst)

    # Ensure demo patients 1 and 2 exist
    for p in [
        {"id": 1, "name": "Anita", "phone": "9876543210", "status": "active"},
        {"id": 2, "name": "Ravi", "phone": "9123456780", "status": "active"}
    ]:
        db_inst["patients"].update_one(
            {"id": p["id"]},
            {
                "$set": p,
                "$unset": {
                    "deactivated_at": "",
                    "deactivated_by": "",
                    "deactivation_reason": ""
                }
            },
            upsert=True
        )

    # Reset memory and feedback for demo patients
    db_inst["memory"].delete_many({"patient_id": {"$in": [1, 2]}})
    db_inst["memory"].insert_one({"patient_id": 1, "key": "preferred_doctor", "value": "Dr. Mehta"})

    db_inst["feedback"].delete_many({"patient_id": {"$in": [1, 2]}})
    fb_docs = [
        {"id": 1, "patient_id": 1, "doctor_id": 1, "event": "accepted"},
        {"id": 2, "patient_id": 1, "doctor_id": 1, "event": "accepted"},
        {"id": 3, "patient_id": 1, "doctor_id": 2, "event": "rejected"}
    ]
    db_inst["feedback"].insert_many(fb_docs)

    # Clear waitlist and notifications for demo patients
    db_inst["waitlist"].delete_many({"patient_id": {"$in": [1, 2]}})
    db_inst["notifications"].delete_many({"patient_id": {"$in": [1, 2]}})

    # Only delete appointments and test artifacts if in test database
    if "test" in str(target_name).lower():
        db_inst["appointments"].delete_many({})
        db_inst["audit_logs"].delete_many({})
        db_inst["notifications"].delete_many({})
        db_inst["users"].update_many(
            {},
            {
                "$set": {"status": "active"},
                "$unset": {"deactivated_at": ""}
            }
        )
        set_sequence("appointments", 0, db_name=target_name)
        set_sequence("audit_logs", 0, db_name=target_name)
        set_sequence("notifications", 0, db_name=target_name)
    else:
        # On live DB, reset demo patient appointments for reproducible demo tests
        db_inst["appointments"].delete_many({"patient_id": {"$in": [1, 2]}})

    set_sequence("feedback", 3, db_name=target_name)
    cache.clear_all()


# ------------------------------------------------------------------ TOOLS WITH CACHING
def search_doctors(specialty: str, db_name: Optional[str] = None) -> List[Dict]:
    """Search doctors by specialty with cache support."""
    spec = specialty.strip().lower()
    if db_name is None:
        cached = cache.get_doctor_search(spec)
        if cached is not None:
            return cached

    db_inst = get_db(db_name)
    docs = [_clean_doc(d) for d in db_inst["doctors"].find({"specialty": spec}).sort("id", ASCENDING)]
    if db_name is None:
        cache.set_doctor_search(spec, docs)
    return docs


def get_doctor(did: int, db_name: Optional[str] = None) -> Dict:
    """Get doctor details by ID with cache support."""
    if db_name is None:
        cached = cache.get_doctor_info(did)
        if cached is not None:
            return cached

    db_inst = get_db(db_name)
    doc = _clean_doc(db_inst["doctors"].find_one({"id": int(did)}))
    res = doc if doc else {}
    if res and db_name is None:
        cache.set_doctor_info(did, res)
    return res


def get_slots(doctor_id: int, day: str, after: str = "00:00", strict_after: bool = False, db_name: Optional[str] = None) -> List[Dict]:
    """Query available free slots for a doctor with cache support.
    
    If strict_after is True, excludes the exact 'after' time (e.g. 'after 3 PM' excludes 15:00).
    """
    cache_key_after = f"{after}_strict" if strict_after else after
    if db_name is None:
        cached = cache.get_slots(doctor_id, day, cache_key_after)
        if cached is not None:
            return cached

    db_inst = get_db(db_name)
    time_filter = {"$gt": str(after)} if strict_after else {"$gte": str(after)}
    query = {
        "doctor_id": int(doctor_id),
        "day": str(day),
        "time": time_filter,
        "booked": 0
    }
    slots = [_clean_doc(s) for s in db_inst["slots"].find(query).sort("time", ASCENDING)]
    if db_name is None:
        cache.set_slots(doctor_id, day, cache_key_after, slots)
    return slots


def book_slot(slot_id: int, patient_id: int, db_name: Optional[str] = None) -> Dict:
    """Atomic booking operation in MongoDB to prevent double-booking.

    Requirements:
      1. Verify patient exists in MongoDB.
      2. Verify slot exists and is available.
      3. Atomically reserve slot (test-and-set booked=1 only if booked=0).
      4. Insert appointment document containing patient_id, doctor_id, slot_id, day, time, status.
      5. Read back from MongoDB to verify persistence.
      6. Return success with appointment_id only after persistence is verified.
      7. Safe rollback if insert or verification fails.
    """
    db_inst = get_db(db_name)
    slot_id = int(slot_id)
    patient_id = int(patient_id)

    # 1. Verify patient exists
    patient = db_inst["patients"].find_one({"id": patient_id})
    if not patient:
        return {"ok": False, "reason": "patient_not_found"}
    if patient.get("status") == "deactivated":
        return {"ok": False, "reason": "patient_deactivated"}

    # 2. Verify slot exists
    slot_existing = db_inst["slots"].find_one({"id": slot_id})
    if not slot_existing:
        return {"ok": False, "reason": "slot_not_found"}
    if slot_existing.get("booked", 0) != 0:
        return {"ok": False, "reason": "slot_taken"}

    # 3. Atomic test-and-set: update booked=1 ONLY IF booked is currently 0
    slot = db_inst["slots"].find_one_and_update(
        {"id": slot_id, "booked": 0},
        {"$set": {"booked": 1}},
        return_document=ReturnDocument.AFTER
    )

    if not slot:
        return {"ok": False, "reason": "slot_taken"}

    # Invalidate cache for this doctor & day immediately
    cache.invalidate_availability(doctor_id=slot["doctor_id"], day=slot["day"])

    try:
        appt_id = get_next_sequence("appointments", db_name=db_inst.name)
        appt_doc = {
            "id": appt_id,
            "patient_id": patient_id,
            "doctor_id": int(slot["doctor_id"]),
            "slot_id": slot_id,
            "day": str(slot["day"]),
            "time": str(slot["time"]),
            "status": "confirmed",
            "created_at": datetime.now().isoformat()
        }
        insert_res = db_inst["appointments"].insert_one(appt_doc)
        if not insert_res.acknowledged:
            raise RuntimeError("MongoDB insert_one was not acknowledged")

        # 4. Persistence verification: read back the newly created appointment document from MongoDB
        verified_doc = db_inst["appointments"].find_one({"id": appt_id})
        if not verified_doc or verified_doc.get("status") != "confirmed":
            raise RuntimeError("Appointment verification read-back failed")

        return {
            "ok": True,
            "appointment_id": appt_id,
            "doctor_id": int(slot["doctor_id"]),
            "slot_id": slot_id,
            "day": str(slot["day"]),
            "time": str(slot["time"]),
            "patient_id": patient_id,
            "status": "confirmed"
        }
    except Exception as e:
        # Rollback slot booking on failure to ensure data consistency
        db_inst["slots"].update_one({"id": slot_id}, {"$set": {"booked": 0}})
        cache.invalidate_availability(doctor_id=slot["doctor_id"], day=slot["day"])
        return {"ok": False, "reason": f"booking_error: {str(e)}"}


def simulate_conflict(slot_id: int, db_name: Optional[str] = None):
    """Demo helper: another patient or process grabs the slot between proposal and booking."""
    db_inst = get_db(db_name)
    slot_id = int(slot_id)
    slot = db_inst["slots"].find_one_and_update(
        {"id": slot_id},
        {"$set": {"booked": 1}},
        return_document=ReturnDocument.AFTER
    )
    if slot:
        cache.invalidate_availability(doctor_id=slot["doctor_id"], day=slot["day"])


def add_waitlist(patient_id: int, specialty: str, day: str, db_name: Optional[str] = None):
    db_inst = get_db(db_name)
    w_id = get_next_sequence("waitlist", db_name=db_inst.name)
    db_inst["waitlist"].insert_one({
        "id": w_id,
        "patient_id": int(patient_id),
        "specialty": str(specialty),
        "day": str(day)
    })


def mask_phone(p: Optional[str]) -> str:
    return ("*" * (len(p) - 4) + p[-4:]) if p and len(p) > 4 else "unknown"


def send_notification(patient_id: int, message: str, db_name: Optional[str] = None) -> str:
    db_inst = get_db(db_name)
    n_id = get_next_sequence("notifications", db_name=db_inst.name)
    db_inst["notifications"].insert_one({
        "id": n_id,
        "patient_id": int(patient_id),
        "message": str(message)
    })
    p = get_patient(patient_id, db_name=db_name)
    return f"SMS sent to {mask_phone(p.get('phone'))}"


# ------------------------------------------------------------------ Patient & History Helpers
def get_patient(pid: int, db_name: Optional[str] = None) -> Dict:
    db_inst = get_db(db_name)
    try:
        int_id = int(pid)
    except (ValueError, TypeError):
        int_id = None
    query = {"$or": [{"id": int_id}, {"id": str(pid)}]} if int_id is not None else {"id": str(pid)}
    doc = _clean_doc(db_inst["patients"].find_one(query))
    return doc if doc else {}


def list_patients(db_name: Optional[str] = None) -> List[Dict]:
    db_inst = get_db(db_name)
    return [_clean_doc(p) for p in db_inst["patients"].find().sort("id", ASCENDING)]


def create_patient(
    name: str,
    phone: Optional[str] = None,
    age: Optional[int] = None,
    gender: Optional[str] = None,
    notes: Optional[str] = None,
    db_name: Optional[str] = None
) -> int:
    db_inst = get_db(db_name)
    pid = get_next_sequence("patients", db_name=db_inst.name)
    doc = {
        "id": pid,
        "name": name.strip(),
        "phone": phone.strip() if phone else None,
        "age": int(age) if (age is not None and str(age).isdigit()) else None,
        "gender": gender.strip() if gender else None,
        "notes": notes.strip() if notes else None,
        "status": "active"
    }
    db_inst["patients"].insert_one(doc)
    return pid


def set_phone(pid: int, phone: str, db_name: Optional[str] = None):
    db_inst = get_db(db_name)
    try:
        int_pid = int(pid)
    except (ValueError, TypeError):
        int_pid = None
    q = {"$or": [{"id": int_pid}, {"id": str(pid)}]} if int_pid is not None else {"id": str(pid)}
    db_inst["patients"].update_one(q, {"$set": {"phone": str(phone)}})


def appointments_for(pid: int, db_name: Optional[str] = None) -> List[Dict]:
    """Retrieve appointments for a patient joined with doctor name.
    Robustly handles both integer and string IDs and joins doctor information.
    """
    db_inst = get_db(db_name)
    try:
        int_pid = int(pid)
    except (ValueError, TypeError):
        int_pid = None

    match_clause = (
        {"$or": [{"patient_id": int_pid}, {"patient_id": str(pid)}]}
        if int_pid is not None
        else {"patient_id": str(pid)}
    )

    pipeline = [
        {"$match": match_clause},
        {
            "$lookup": {
                "from": "doctors",
                "let": {"d_id": "$doctor_id"},
                "pipeline": [
                    {
                        "$match": {
                            "$expr": {
                                "$or": [
                                    {"$eq": ["$id", "$$d_id"]},
                                    {"$eq": [{"$toString": "$id"}, {"$toString": "$$d_id"}]}
                                ]
                            }
                        }
                    }
                ],
                "as": "doc"
            }
        },
        {"$unwind": {"path": "$doc", "preserveNullAndEmptyArrays": True}},
        {"$sort": {"id": -1}},
        {
            "$project": {
                "_id": 0,
                "id": 1,
                "patient_id": 1,
                "doctor_id": 1,
                "slot_id": 1,
                "doctor": {"$ifNull": ["$doc.name", "Unknown Doctor"]},
                "specialty": {"$ifNull": ["$doc.specialty", "general"]},
                "day": 1,
                "time": 1,
                "status": 1,
                "created_at": 1,
                "cancelled_at": 1,
                "cancellation_reason": 1
            }
        }
    ]
    return list(db_inst["appointments"].aggregate(pipeline))


# ------------------------------------------------------------------ Memory & Feedback Database Methods
def get_patient_memory(pid: int, db_name: Optional[str] = None) -> Dict[str, str]:
    db_inst = get_db(db_name)
    try:
        int_pid = int(pid)
    except (ValueError, TypeError):
        int_pid = None
    q = {"$or": [{"patient_id": int_pid}, {"patient_id": str(pid)}]} if int_pid is not None else {"patient_id": str(pid)}
    docs = db_inst["memory"].find(q)
    return {d["key"]: d["value"] for d in docs}


def set_patient_memory(pid: int, key: str, value: str, db_name: Optional[str] = None):
    db_inst = get_db(db_name)
    db_inst["memory"].update_one(
        {"patient_id": int(pid), "key": str(key)},
        {"$set": {"value": str(value)}},
        upsert=True
    )


def get_feedback_counts(pid: int, doctor_id: int, db_name: Optional[str] = None) -> Dict[str, int]:
    db_inst = get_db(db_name)
    pipeline = [
        {"$match": {"patient_id": int(pid), "doctor_id": int(doctor_id)}},
        {"$group": {"_id": "$event", "count": {"$sum": 1}}}
    ]
    res = {doc["_id"]: doc["count"] for doc in db_inst["feedback"].aggregate(pipeline)}
    return {"accepted": res.get("accepted", 0), "rejected": res.get("rejected", 0)}


def record_patient_feedback(pid: int, doctor_id: int, event: str, db_name: Optional[str] = None):
    db_inst = get_db(db_name)
    f_id = get_next_sequence("feedback", db_name=db_inst.name)
    db_inst["feedback"].insert_one({
        "id": f_id,
        "patient_id": int(pid),
        "doctor_id": int(doctor_id),
        "event": str(event)
    })
    counts = get_feedback_counts(pid, doctor_id, db_name=db_name)
    if event == "accepted" and counts.get("accepted", 0) >= 2:
        doc = get_doctor(doctor_id, db_name=db_name)
        if doc and "name" in doc:
            set_patient_memory(pid, "preferred_doctor", doc["name"], db_name=db_name)


def get_feedback_summary(pid: int, db_name: Optional[str] = None) -> List[Dict]:
    """Summary of patient feedback joined with doctor names for display."""
    db_inst = get_db(db_name)
    pipeline = [
        {"$match": {"patient_id": int(pid)}},
        {
            "$lookup": {
                "from": "doctors",
                "localField": "doctor_id",
                "foreignField": "id",
                "as": "doc"
            }
        },
        {"$unwind": {"path": "$doc", "preserveNullAndEmptyArrays": True}},
        {
            "$group": {
                "_id": {"doctor": "$doc.name", "event": "$event"},
                "count": {"$sum": 1}
            }
        },
        {
            "$project": {
                "_id": 0,
                "doctor": "$_id.doctor",
                "event": "$_id.event",
                "count": 1
            }
        },
        {"$sort": {"doctor": 1, "event": 1}}
    ]
    return list(db_inst["feedback"].aggregate(pipeline))


def get_db_stats(db_name: Optional[str] = None) -> Dict[str, Any]:
    """Returns database connection status and collection document counts."""
    try:
        db_inst = get_db(db_name)
        server_info = get_client().server_info()
        return {
            "status": "connected",
            "version": server_info.get("version", "unknown"),
            "db_name": db_inst.name,
            "counts": {
                "doctors": db_inst["doctors"].count_documents({}),
                "patients": db_inst["patients"].count_documents({}),
                "slots": db_inst["slots"].count_documents({}),
                "appointments": db_inst["appointments"].count_documents({}),
                "memory": db_inst["memory"].count_documents({}),
                "feedback": db_inst["feedback"].count_documents({}),
                "waitlist": db_inst["waitlist"].count_documents({}),
                "notifications": db_inst["notifications"].count_documents({}),
                "audit_logs": db_inst["audit_logs"].count_documents({}),
            }
        }
    except Exception as e:
        return {
            "status": "error",
            "error": str(e),
            "db_name": db_name or MONGODB_DB,
            "counts": {}
        }


def list_all_appointments(db_name: Optional[str] = None) -> List[Dict[str, Any]]:
    """Retrieve all appointments joined with doctor and patient records, sorted newest first."""
    db_inst = get_db(db_name)
    pipeline = [
        {
            "$lookup": {
                "from": "doctors",
                "localField": "doctor_id",
                "foreignField": "id",
                "as": "doc"
            }
        },
        {"$unwind": {"path": "$doc", "preserveNullAndEmptyArrays": True}},
        {
            "$lookup": {
                "from": "patients",
                "localField": "patient_id",
                "foreignField": "id",
                "as": "pat"
            }
        },
        {"$unwind": {"path": "$pat", "preserveNullAndEmptyArrays": True}},
        {"$sort": {"id": -1}},
        {
            "$project": {
                "_id": 0,
                "id": 1,
                "patient_id": 1,
                "doctor_id": 1,
                "slot_id": 1,
                "day": 1,
                "time": 1,
                "status": 1,
                "created_at": 1,
                "cancelled_at": 1,
                "cancellation_reason": 1,
                "cancelled_by_admin_id": 1,
                "doctor": {"$ifNull": ["$doc.name", "Specialist"]},
                "specialty": {"$ifNull": ["$doc.specialty", "general"]},
                "patient_name": {"$ifNull": ["$pat.name", "Unknown Patient"]},
                "patient_phone": "$pat.phone"
            }
        }
    ]
    return list(db_inst["appointments"].aggregate(pipeline))


def cancel_appointment(
    appointment_id: int,
    admin_id: int,
    reason: Optional[str] = None,
    db_name: Optional[str] = None
) -> Dict[str, Any]:
    """Cancels an existing confirmed appointment and releases its slot safely.

    Requirements:
      1. Verify the appointment exists.
      2. Check status: if already cancelled, return idempotent success.
      3. If not confirmed, reject.
      4. Atomically update appointment status to 'cancelled' with timestamp, reason, and admin ID.
      5. Find associated slot and release it (set booked=0) only if currently associated and booked.
      6. Invalidate Python TTL availability cache for the doctor and day.
      7. Generate a simulated cancellation SMS notification for the patient.
      8. Write an audit log entry in 'audit_logs' collection.
    """
    db_inst = get_db(db_name)
    try:
        int_aid = int(appointment_id)
        int_admin_id = int(admin_id)
    except (ValueError, TypeError):
        return {"ok": False, "reason": "invalid_parameters"}

    # 0. Verify administrator authorization against MongoDB users collection
    if not _is_admin(db_inst, int_admin_id):
        return {"ok": False, "reason": "unauthorized_admin_required"}

    appt = db_inst["appointments"].find_one({"id": int_aid})
    if not appt:
        return {"ok": False, "reason": "appointment_not_found"}

    # Idempotent handling: if already cancelled, return without error
    if appt.get("status") == "cancelled":
        return {
            "ok": True,
            "idempotent": True,
            "message": "Appointment is already cancelled.",
            "appointment_id": int_aid,
            "status": "cancelled"
        }

    if appt.get("status") != "confirmed":
        return {
            "ok": False,
            "reason": f"cannot_cancel_status_{appt.get('status')}"
        }

    now_iso = datetime.now().isoformat()
    clean_reason = (reason or "Cancelled by administrator").strip()

    # 1. Atomically update the appointment to cancelled
    updated_appt = db_inst["appointments"].find_one_and_update(
        {"id": int_aid, "status": "confirmed"},
        {
            "$set": {
                "status": "cancelled",
                "cancellation_reason": clean_reason,
                "cancelled_at": now_iso,
                "cancelled_by_admin_id": int(admin_id)
            }
        },
        return_document=ReturnDocument.AFTER
    )

    if not updated_appt:
        # Race condition check: already cancelled concurrently
        check_again = db_inst["appointments"].find_one({"id": int_aid})
        if check_again and check_again.get("status") == "cancelled":
            return {"ok": True, "idempotent": True, "appointment_id": int_aid, "status": "cancelled"}
        return {"ok": False, "reason": "concurrent_modification_failed"}

    # 2. Locate and atomically release the booked slot
    slot_id = updated_appt.get("slot_id")
    target_slot = None
    if slot_id is not None:
        target_slot = db_inst["slots"].find_one({"id": int(slot_id)})
    else:
        # Backward compatibility for legacy appointment records without slot_id
        target_slot = db_inst["slots"].find_one({
            "doctor_id": updated_appt.get("doctor_id"),
            "day": updated_appt.get("day"),
            "time": updated_appt.get("time")
        })

    released_slot = False
    if target_slot:
        actual_slot_id = target_slot["id"]
        # Release only if currently booked
        rel_res = db_inst["slots"].find_one_and_update(
            {"id": actual_slot_id, "booked": 1},
            {"$set": {"booked": 0}},
            return_document=ReturnDocument.AFTER
        )
        if rel_res:
            released_slot = True
            # 3. Invalidate Python TTL availability cache
            cache.invalidate_availability(doctor_id=target_slot["doctor_id"], day=target_slot["day"])

    # 4. Generate simulated SMS notification for patient
    patient = db_inst["patients"].find_one({"id": updated_appt.get("patient_id")})
    pat_name = patient.get("name", "Patient") if patient else "Patient"
    doctor = db_inst["doctors"].find_one({"id": updated_appt.get("doctor_id")})
    doc_name = doctor.get("name", "Specialist") if doctor else "Specialist"

    sim_sms = (
        f"(Simulated SMS) Dear {pat_name}, your appointment with {doc_name} "
        f"on {updated_appt.get('day')} at {updated_appt.get('time')} has been cancelled "
        f"by hospital administration. Reason: {clean_reason}."
    )
    n_id = get_next_sequence("notifications", db_name=db_inst.name)
    db_inst["notifications"].insert_one({
        "id": n_id,
        "patient_id": updated_appt.get("patient_id"),
        "appointment_id": int_aid,
        "message": sim_sms,
        "type": "cancellation",
        "created_at": now_iso,
        "status": "sent"
    })

    # 5. Record Audit Log entry
    audit_id = get_next_sequence("audit_logs", db_name=db_inst.name)
    db_inst["audit_logs"].insert_one({
        "id": audit_id,
        "appointment_id": int_aid,
        "admin_id": int(admin_id),
        "action": "cancel_appointment",
        "timestamp": now_iso,
        "cancellation_reason": clean_reason,
        "slot_released": released_slot,
        "slot_id": target_slot["id"] if target_slot else None
    })

    return {
        "ok": True,
        "appointment_id": int_aid,
        "patient_id": updated_appt.get("patient_id"),
        "status": "cancelled",
        "released_slot": released_slot,
        "slot_id": target_slot["id"] if target_slot else None,
        "cancelled_at": now_iso
    }


def get_patient_details(patient_id: int, db_name: Optional[str] = None) -> Dict[str, Any]:
    """Retrieve complete clinical and account profile for a patient."""
    db_inst = get_db(db_name)
    try:
        int_pid = int(patient_id)
    except (ValueError, TypeError):
        return {}

    pat = db_inst["patients"].find_one({"id": int_pid})
    if not pat:
        return {}

    pat_clean = _clean_doc(pat)
    linked_u = db_inst["users"].find_one({"patient_id": int_pid})
    linked_clean = dict(linked_u) if linked_u else {}
    linked_clean.pop("_id", None)
    linked_clean.pop("password_hash", None)

    all_appts = list(db_inst["appointments"].find({"patient_id": int_pid}))
    confirmed_appts = [a for a in all_appts if a.get("status") == "confirmed"]
    cancelled_appts = [a for a in all_appts if a.get("status") == "cancelled"]

    mem = get_patient_memory(int_pid, db_name=db_name)
    fb = get_feedback_summary(int_pid, db_name=db_name)

    return {
        "patient": pat_clean,
        "linked_user": linked_clean,
        "total_appointments": len(all_appts),
        "confirmed_appointments": confirmed_appts,
        "cancelled_appointments": cancelled_appts,
        "memory": mem,
        "feedback_count": len(fb)
    }


def deactivate_patient(
    patient_id: int,
    admin_id: int,
    reason: Optional[str] = None,
    db_name: Optional[str] = None
) -> Dict[str, Any]:
    """Soft-deactivates a patient profile, disabling new bookings and linked accounts.

    Security & Business Rules:
      1. Verifies caller is an authenticated administrator against MongoDB users collection.
      2. Checks that patient exists.
      3. If patient has upcoming confirmed appointments, rejects deactivation and requires
         the admin to cancel or resolve them first.
      4. Idempotent: If already deactivated, returns clean success without modifying data.
      5. Atomically updates patient record with status='deactivated', timestamp, admin ID, and reason.
      6. Disables linked authentication account in 'users' and revokes active server sessions.
      7. Writes audit log entry in 'audit_logs'.
    """
    db_inst = get_db(db_name)
    try:
        int_pid = int(patient_id)
        int_admin_id = int(admin_id)
    except (ValueError, TypeError):
        return {"ok": False, "reason": "invalid_parameters"}

    # 1. Verify administrator authorization against MongoDB users collection
    if not _is_admin(db_inst, int_admin_id):
        return {"ok": False, "reason": "unauthorized_admin_required"}

    pat = db_inst["patients"].find_one({"id": int_pid})
    if not pat:
        return {"ok": False, "reason": "patient_not_found"}

    # Idempotent check
    if pat.get("status") == "deactivated":
        return {
            "ok": True,
            "idempotent": True,
            "already_deactivated": True,
            "message": "Patient profile is already deactivated.",
            "patient_id": int_pid,
            "status": "deactivated"
        }

    # 2. Check for upcoming confirmed appointments
    confirmed_appts = list(db_inst["appointments"].find({
        "patient_id": int_pid,
        "status": "confirmed"
    }))
    if confirmed_appts:
        return {
            "ok": False,
            "reason": "has_active_appointments",
            "active_count": len(confirmed_appts),
            "active_appointments_count": len(confirmed_appts),
            "upcoming_appointments": [
                {
                    "id": a["id"],
                    "doctor": a.get("doctor"),
                    "specialty": a.get("specialty"),
                    "day": a.get("day"),
                    "time": a.get("time")
                }
                for a in confirmed_appts
            ],
            "message": f"Patient has {len(confirmed_appts)} active confirmed appointment(s). Please cancel or resolve them from All Appointments before deactivating this patient profile."
        }

    now_iso = datetime.now().isoformat()
    clean_reason = (reason or "Administrative deactivation").strip()

    # 3. Atomically update patient record
    updated_pat = db_inst["patients"].find_one_and_update(
        {"id": int_pid, "status": {"$ne": "deactivated"}},
        {
            "$set": {
                "status": "deactivated",
                "deactivated_at": now_iso,
                "deactivated_by": int_admin_id,
                "deactivation_reason": clean_reason
            }
        },
        return_document=ReturnDocument.AFTER
    )
    if not updated_pat:
        curr = db_inst["patients"].find_one({"id": int_pid})
        if curr and curr.get("status") == "deactivated":
            return {"ok": True, "idempotent": True, "already_deactivated": True, "patient_id": int_pid, "status": "deactivated"}
        return {"ok": False, "reason": "deactivation_failed"}

    # 4. Disable linked authentication account and revoke sessions
    linked_user = db_inst["users"].find_one({"patient_id": int_pid})
    linked_account_disabled = False
    if linked_user:
        db_inst["users"].update_one(
            {"id": linked_user["id"]},
            {"$set": {"status": "deactivated", "deactivated_at": now_iso}}
        )
        try:
            from auth.session_manager import session_manager
            session_manager.revoke_user_sessions(linked_user["id"])
            session_manager.revoke_patient_sessions(int_pid)
        except Exception:
            pass
        linked_account_disabled = True

    # 5. Record audit log entry
    audit_id = get_next_sequence("audit_logs", db_name=db_inst.name)
    db_inst["audit_logs"].insert_one({
        "id": audit_id,
        "patient_id": int_pid,
        "admin_id": int_admin_id,
        "action": "deactivate_patient",
        "timestamp": now_iso,
        "reason": clean_reason,
        "linked_account_disabled": linked_account_disabled
    })

    return {
        "ok": True,
        "patient_id": int_pid,
        "status": "deactivated",
        "deactivated_at": now_iso,
        "linked_account_disabled": linked_account_disabled
    }


def reactivate_patient(
    patient_id: int,
    admin_id: int,
    reason: Optional[str] = None,
    db_name: Optional[str] = None
) -> Dict[str, Any]:
    """Reactivates a previously deactivated patient profile and restores linked account access.

    Security & Business Rules:
      1. Verifies caller is an authenticated administrator against MongoDB users collection.
      2. Checks that patient exists.
      3. Idempotent: If already active, returns clean success without modifying data.
      4. Atomically updates patient record with status='active', timestamp, and admin ID.
      5. Restores linked user account in 'users' collection to status='active'.
      6. Writes audit log entry in 'audit_logs'.
    """
    db_inst = get_db(db_name)
    try:
        int_pid = int(patient_id)
        int_admin_id = int(admin_id)
    except (ValueError, TypeError):
        return {"ok": False, "reason": "invalid_parameters"}

    # 1. Verify administrator authorization against MongoDB users collection
    if not _is_admin(db_inst, int_admin_id):
        return {"ok": False, "reason": "unauthorized_admin_required"}

    pat = db_inst["patients"].find_one({"id": int_pid})
    if not pat:
        return {"ok": False, "reason": "patient_not_found"}

    # Idempotent: already active
    if pat.get("status", "active") == "active":
        return {
            "ok": True,
            "idempotent": True,
            "already_active": True,
            "message": "Patient is already active.",
            "patient_id": int_pid,
            "status": "active"
        }

    now_iso = datetime.now().isoformat()
    clean_reason = (reason or "Administrative reactivation").strip()

    # 2. Atomic update to active
    res = db_inst["patients"].find_one_and_update(
        {"id": int_pid, "status": "deactivated"},
        {
            "$set": {
                "status": "active",
                "reactivated_at": now_iso,
                "reactivated_by": int_admin_id,
                "reactivation_reason": clean_reason
            }
        },
        return_document=ReturnDocument.AFTER
    )
    if not res:
        curr = db_inst["patients"].find_one({"id": int_pid})
        if curr and curr.get("status") == "active":
            return {"ok": True, "idempotent": True, "patient_id": int_pid, "status": "active"}
        return {"ok": False, "reason": "reactivation_failed"}

    # 3. Restore linked user account
    linked_user = db_inst["users"].find_one({"patient_id": int_pid})
    linked_restored = False
    if linked_user:
        db_inst["users"].update_one(
            {"id": linked_user["id"]},
            {"$set": {"status": "active", "reactivated_at": now_iso}}
        )
        linked_restored = True

    # 4. Audit log entry
    audit_id = get_next_sequence("audit_logs", db_name=db_inst.name)
    db_inst["audit_logs"].insert_one({
        "id": audit_id,
        "patient_id": int_pid,
        "admin_id": int_admin_id,
        "action": "reactivate_patient",
        "timestamp": now_iso,
        "reason": clean_reason,
        "linked_account_restored": linked_restored
    })

    return {
        "ok": True,
        "patient_id": int_pid,
        "status": "active",
        "reactivated_at": now_iso,
        "linked_account_restored": linked_restored
    }
