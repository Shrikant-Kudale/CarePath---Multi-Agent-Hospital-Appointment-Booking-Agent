"""MongoDB-backed sessions + login rate-limiting (serverless-safe: no in-process state).

Collections: `sessions` (TTL index on `expires_dt`) and `login_attempts` (TTL index on `at_dt`).
Public interface is unchanged from the Streamlit version.
"""
import os
import secrets
import time
from datetime import datetime, timedelta
from typing import Any, Dict, Optional, Tuple

import db

DEFAULT_SESSION_TTL_SECONDS = int(os.getenv("SESSION_TTL_SECONDS", "7200"))
MAX_LOGIN_ATTEMPTS = int(os.getenv("MAX_LOGIN_ATTEMPTS", "5"))
LOGIN_RATE_LIMIT_WINDOW = int(os.getenv("LOGIN_RATE_LIMIT_WINDOW", "300"))

_indexed = set()


def _col(name: str, db_name: Optional[str] = None):
    inst = db.get_db(db_name)
    key = (inst.name, name)
    if key not in _indexed:
        try:
            if name == "sessions":
                inst[name].create_index("session_id", unique=True)
                inst[name].create_index("expires_dt", expireAfterSeconds=0)
            else:
                inst[name].create_index("at_dt", expireAfterSeconds=LOGIN_RATE_LIMIT_WINDOW)
                inst[name].create_index("key")
        except Exception:
            pass
        _indexed.add(key)
    return inst[name]


class SessionManager:
    MAX_LOGIN_ATTEMPTS = MAX_LOGIN_ATTEMPTS
    LOGIN_RATE_LIMIT_WINDOW = LOGIN_RATE_LIMIT_WINDOW

    def __init__(self, ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS):
        self.ttl = ttl_seconds
        self.max_attempts = MAX_LOGIN_ATTEMPTS

    def create_session(self, user: Dict[str, Any]) -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        _col("sessions").insert_one({
            "session_id": token,
            "user_id": int(user["id"]),
            "email": str(user["email"]).lower(),
            "name": str(user["name"]),
            "role": str(user["role"]),
            "patient_id": int(user["patient_id"]) if user.get("patient_id") is not None else None,
            "created_at": now,
            "last_active": now,
            "expires_at": now + self.ttl,
            "expires_dt": datetime.utcnow() + timedelta(seconds=self.ttl),
        })
        return token

    def get_session(self, session_id: Optional[str], db_name: Optional[str] = None) -> Optional[Dict[str, Any]]:
        if not session_id or not isinstance(session_id, str):
            return None
        col = _col("sessions", db_name)
        s = col.find_one({"session_id": session_id}, {"_id": 0})
        now = time.time()
        if not s or now > s["expires_at"]:
            col.delete_one({"session_id": session_id})
            return None
        inst = db.get_db(db_name)
        user = inst["users"].find_one({"id": s["user_id"]})
        if not user or user.get("role") != s["role"] or user.get("status") == "deactivated":
            col.delete_one({"session_id": session_id})
            return None
        if s.get("patient_id"):
            pat = inst["patients"].find_one({"id": s["patient_id"]})
            if pat and pat.get("status") == "deactivated":
                col.delete_one({"session_id": session_id})
                return None
        s["last_active"], s["expires_at"] = now, now + self.ttl
        col.update_one({"session_id": session_id}, {"$set": {
            "last_active": s["last_active"], "expires_at": s["expires_at"],
            "expires_dt": datetime.utcnow() + timedelta(seconds=self.ttl)}})
        return s

    def destroy_session(self, session_id: Optional[str]):
        if session_id:
            _col("sessions").delete_one({"session_id": session_id})

    def revoke_user_sessions(self, user_id: int):
        _col("sessions").delete_many({"user_id": int(user_id)})

    def revoke_patient_sessions(self, patient_id: int):
        _col("sessions").delete_many({"patient_id": int(patient_id)})

    def cleanup_expired(self):
        _col("sessions").delete_many({"expires_at": {"$lt": time.time()}})

    def check_rate_limit(self, identifier: str) -> Tuple[bool, int]:
        key = identifier.strip().lower()
        now = time.time()
        times = sorted(d["t"] for d in _col("login_attempts").find({"key": key}) if now - d["t"] < LOGIN_RATE_LIMIT_WINDOW)
        if len(times) >= MAX_LOGIN_ATTEMPTS:
            return False, max(1, int(LOGIN_RATE_LIMIT_WINDOW - (now - times[0])))
        return True, 0

    def record_failed_attempt(self, identifier: str):
        _col("login_attempts").insert_one({"key": identifier.strip().lower(), "t": time.time(), "at_dt": datetime.utcnow()})

    def reset_failed_attempts(self, identifier: str):
        _col("login_attempts").delete_many({"key": identifier.strip().lower()})


session_manager = SessionManager()
