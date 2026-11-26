"""Role-based access control and patient data isolation enforcement."""
from typing import Dict, Any, Optional

ROLE_PATIENT = "patient"
ROLE_ADMIN = "admin"


class UnauthorizedAccessError(PermissionError):
    """Raised when an unauthenticated or unauthorized action is attempted."""
    pass


def is_admin(session: Optional[Dict[str, Any]]) -> bool:
    """Checks if active session possesses verified admin privileges."""
    return bool(session and session.get("role") == ROLE_ADMIN)


def is_patient(session: Optional[Dict[str, Any]]) -> bool:
    """Checks if active session belongs to an authenticated patient."""
    return bool(session and session.get("role") == ROLE_PATIENT and session.get("patient_id") is not None)


def verify_patient_access(session: Optional[Dict[str, Any]], target_patient_id: int, raise_exception: bool = False) -> bool:
    """Verifies that the session user has legitimate authorization to access target_patient_id.

    Rules:
    - Administrators have system-wide access to all patient profiles.
    - Patients can ONLY access their own registered patient ID.
    - Unauthenticated callers are strictly denied.
    """
    if not session:
        if raise_exception:
            raise UnauthorizedAccessError("Unauthenticated session cannot access patient records.")
        return False
    if is_admin(session):
        return True
    if is_patient(session):
        allowed = int(session["patient_id"]) == int(target_patient_id)
        if not allowed and raise_exception:
            raise UnauthorizedAccessError(f"Access denied: Patient #{session['patient_id']} cannot access patient #{target_patient_id}.")
        return allowed
    if raise_exception:
        raise UnauthorizedAccessError("Unauthorized role.")
    return False


def require_patient_access(session: Optional[Dict[str, Any]], target_patient_id: int) -> bool:
    """Enforces patient access authorization; raises UnauthorizedAccessError if denied."""
    return verify_patient_access(session, target_patient_id, raise_exception=True)


def sanitize_patient_query(session: Optional[Dict[str, Any]], requested_patient_id: Optional[int] = None) -> int:
    """Enforces strict server-side scoping of patient queries (Prevents IDOR).

    - For patients: Always forces the query to use session['patient_id'], ignoring
      any arbitrary patient_id sent by the client.
    - For admins: Uses requested_patient_id if valid; otherwise defaults to 1.
    - Raises UnauthorizedAccessError if unauthenticated.
    """
    if not session:
        raise UnauthorizedAccessError("Authentication required to access patient records.")

    if is_patient(session):
        # Patient is strictly pinned to their verified identity
        return int(session["patient_id"])

    if is_admin(session):
        return int(requested_patient_id) if requested_patient_id is not None else 1

    raise UnauthorizedAccessError("Invalid role for patient query.")


def can_manage_system(session: Optional[Dict[str, Any]]) -> bool:
    """Verifies authority for administrative actions (reset demo data, system settings, agent monitoring)."""
    return is_admin(session)
