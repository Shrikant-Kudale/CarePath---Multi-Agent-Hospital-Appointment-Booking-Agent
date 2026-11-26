"""Authentication & Role-Based Access Control Module for Hospital Booking Agent."""
from auth.password_utils import (
    hash_password,
    verify_password,
    validate_password_strength,
)
from auth.session_manager import (
    session_manager,
    SessionManager,
)
from auth.permissions import (
    ROLE_PATIENT,
    ROLE_ADMIN,
    UnauthorizedAccessError,
    is_admin,
    is_patient,
    verify_patient_access,
    require_patient_access,
    sanitize_patient_query,
    can_manage_system,
)
from auth.auth_service import (
    register_patient,
    authenticate_user,
    create_admin_user,
    link_patient_to_user,
    seed_default_accounts,
    get_user_by_email,
    get_user_by_id,
    get_user_by_patient_id,
    normalize_email,
    is_valid_email,
)

__all__ = [
    "hash_password",
    "verify_password",
    "validate_password_strength",
    "session_manager",
    "SessionManager",
    "ROLE_PATIENT",
    "ROLE_ADMIN",
    "UnauthorizedAccessError",
    "is_admin",
    "is_patient",
    "verify_patient_access",
    "require_patient_access",
    "sanitize_patient_query",
    "can_manage_system",
    "register_patient",
    "authenticate_user",
    "create_admin_user",
    "link_patient_to_user",
    "seed_default_accounts",
    "get_user_by_email",
    "get_user_by_id",
    "get_user_by_patient_id",
    "normalize_email",
    "is_valid_email",
]
