"""Core authentication service: registration, login, rate-limiting, and account linking."""
import re
from datetime import datetime
from typing import Dict, Any, Optional, Tuple, List
from pymongo.errors import DuplicateKeyError

import db
from auth.password_utils import hash_password, verify_password, validate_password_strength
from auth.session_manager import session_manager
from auth.permissions import ROLE_PATIENT, ROLE_ADMIN

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")


def normalize_email(email: str) -> str:
    """Normalizes email to lowercase, trimmed string."""
    return str(email or "").strip().lower()


def is_valid_email(email: str) -> bool:
    """Validates basic email structure."""
    norm = normalize_email(email)
    return bool(norm and EMAIL_REGEX.match(norm))


def get_user_by_email(email: str, db_name: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Fetch user account by normalized email."""
    norm = normalize_email(email)
    if not norm:
        return None
    db_inst = db.get_db(db_name)
    doc = db_inst["users"].find_one({"email": norm})
    if not doc:
        return None
    doc_dict = dict(doc)
    doc_dict.pop("_id", None)
    if "status" not in doc_dict:
        doc_dict["status"] = "active"
    return doc_dict


def get_user_by_id(user_id: int, db_name: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Fetch user account by integer user ID."""
    db_inst = db.get_db(db_name)
    doc = db_inst["users"].find_one({"id": int(user_id)})
    if not doc:
        return None
    doc_dict = dict(doc)
    doc_dict.pop("_id", None)
    if "status" not in doc_dict:
        doc_dict["status"] = "active"
    return doc_dict


def get_user_by_patient_id(patient_id: int, db_name: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Fetch user account linked to an integer patient ID."""
    db_inst = db.get_db(db_name)
    doc = db_inst["users"].find_one({"patient_id": int(patient_id)})
    if not doc:
        return None
    doc_dict = dict(doc)
    doc_dict.pop("_id", None)
    if "status" not in doc_dict:
        doc_dict["status"] = "active"
    return doc_dict


def register_patient(
    name: str,
    email: str,
    password: str,
    phone: Optional[str] = None,
    db_name: Optional[str] = None
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Registers a new patient account and creates an associated patient profile."""
    name_clean = str(name or "").strip()
    if len(name_clean) < 2:
        return False, "Please enter your full name (minimum 2 characters).", None

    norm_email = normalize_email(email)
    if not is_valid_email(norm_email):
        return False, "Please provide a valid email address.", None

    # Check if email is already registered
    existing = get_user_by_email(norm_email, db_name=db_name)
    if existing:
        return False, "An account with this email address already exists.", None

    # Password validation
    valid_pass, pass_msg = validate_password_strength(password)
    if not valid_pass:
        return False, pass_msg, None

    # Sanitize phone number (optional)
    clean_phone = re.sub(r"\D", "", str(phone or "")) if phone else ""
    if clean_phone and len(clean_phone) < 10:
        return False, "Phone number must be at least 10 digits.", None
    phone_final = clean_phone[-10:] if clean_phone else None

    db_inst = db.get_db(db_name)
    # 1. Create Patient Record in MongoDB
    patient_id = db.create_patient(name=name_clean, phone=phone_final, db_name=db_name)

    # 2. Hash Password and Create User Account
    pwd_hash = hash_password(password)
    user_id = db.get_next_sequence("users", db_name=db_inst.name)

    user_doc = {
        "id": user_id,
        "email": norm_email,
        "name": name_clean,
        "password_hash": pwd_hash,
        "role": ROLE_PATIENT,
        "patient_id": patient_id,
        "created_at": datetime.now().isoformat(),
    }

    try:
        db_inst["users"].insert_one(user_doc)
    except DuplicateKeyError:
        return False, "An account with this email address already exists.", None

    user_doc_clean = dict(user_doc)
    user_doc_clean.pop("_id", None)
    user_doc_clean.pop("password_hash", None)
    return True, "Patient account registered successfully.", user_doc_clean


def authenticate_user(
    email: str,
    password: str,
    db_name: Optional[str] = None
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Authenticates credentials against MongoDB with rate limiting and generic error messages."""
    norm_email = normalize_email(email)
    if not norm_email or not password:
        return False, "Invalid email or password.", None

    # Check rate limit
    allowed, retry_after = session_manager.check_rate_limit(norm_email)
    if not allowed:
        return False, f"Too many failed login attempts. Please try again in {retry_after} seconds.", None

    db_inst = db.get_db(db_name)
    user = db_inst["users"].find_one({"email": norm_email})
    if not user:
        session_manager.record_failed_attempt(norm_email)
        return False, "Invalid email or password.", None

    stored_hash = user.get("password_hash", "")
    if not verify_password(password, stored_hash):
        session_manager.record_failed_attempt(norm_email)
        return False, "Invalid email or password.", None

    # Successful login: reset failed attempts
    session_manager.reset_failed_attempts(norm_email)

    # Verify account active status
    if user.get("status") == "deactivated":
        return False, "This account has been deactivated. Please contact hospital administration.", None

    # Verify linked patient profile active status
    if user.get("patient_id"):
        pat = db_inst["patients"].find_one({"id": user["patient_id"]})
        if pat and pat.get("status") == "deactivated":
            return False, "This patient account has been deactivated. Please contact hospital administration.", None

    clean_user = dict(user)
    clean_user.pop("_id", None)
    clean_user.pop("password_hash", None)
    return True, "Login successful.", clean_user


def create_admin_user(
    name: str,
    email: str,
    password: str,
    db_name: Optional[str] = None
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Creates an administrative user account. Administrator accounts do not bind to patient records."""
    name_clean = str(name or "").strip()
    norm_email = normalize_email(email)

    if not is_valid_email(norm_email):
        return False, "Invalid email format.", None

    valid_pass, pass_msg = validate_password_strength(password)
    if not valid_pass:
        return False, pass_msg, None

    db_inst = db.get_db(db_name)
    if db_inst["users"].find_one({"email": norm_email}):
        return False, "An administrator with this email already exists.", None

    pwd_hash = hash_password(password)
    user_id = db.get_next_sequence("users", db_name=db_inst.name)

    user_doc = {
        "id": user_id,
        "email": norm_email,
        "name": name_clean or "Hospital Administrator",
        "password_hash": pwd_hash,
        "role": ROLE_ADMIN,
        "patient_id": None,
        "created_at": datetime.now().isoformat(),
    }

    try:
        db_inst["users"].insert_one(user_doc)
    except DuplicateKeyError:
        return False, "An administrator with this email already exists.", None

    clean_user = dict(user_doc)
    clean_user.pop("_id", None)
    clean_user.pop("password_hash", None)
    return True, "Administrator account created successfully.", clean_user


def link_patient_to_user(
    user_id: int,
    patient_id: int,
    db_name: Optional[str] = None
) -> Tuple[bool, str]:
    """Links an existing patient record to a user account."""
    db_inst = db.get_db(db_name)
    pat = db_inst["patients"].find_one({"id": int(patient_id)})
    if not pat:
        return False, f"Patient #{patient_id} does not exist."

    res = db_inst["users"].update_one(
        {"id": int(user_id)},
        {"$set": {"patient_id": int(patient_id)}}
    )
    if res.matched_count == 0:
        return False, f"User #{user_id} not found."
    return True, f"Patient #{patient_id} linked successfully."


def seed_default_accounts(db_name: Optional[str] = None):
    """Provisions default demo accounts for existing demo patients and an initial admin.

    - Anita (#1): anita@hospital.org / Patient123!
    - Ravi (#2): ravi@hospital.org / Patient123!
    - Admin: admin@hospital.org / Admin123!

    Only inserts accounts if the respective email does not already exist.
    """
    db_inst = db.get_db(db_name)
    demo_accounts = [
        {"name": "Anita (Demo)", "email": "anita@hospital.org", "pwd": "Patient123!", "role": ROLE_PATIENT, "patient_id": 1},
        {"name": "Ravi (Demo)", "email": "ravi@hospital.org", "pwd": "Patient123!", "role": ROLE_PATIENT, "patient_id": 2},
        {"name": "Hospital Administrator", "email": "admin@hospital.org", "pwd": "Admin123!", "role": ROLE_ADMIN, "patient_id": None},
    ]

    for acc in demo_accounts:
        norm_email = acc["email"].lower()
        if not db_inst["users"].find_one({"email": norm_email}):
            u_id = db.get_next_sequence("users", db_name=db_inst.name)
            doc = {
                "id": u_id,
                "email": norm_email,
                "name": acc["name"],
                "password_hash": hash_password(acc["pwd"]),
                "role": acc["role"],
                "status": "active",
                "patient_id": acc["patient_id"],
                "created_at": datetime.now().isoformat()
            }
            try:
                db_inst["users"].insert_one(doc)
            except DuplicateKeyError:
                pass
