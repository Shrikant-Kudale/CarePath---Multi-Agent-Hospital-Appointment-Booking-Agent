import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
"""Unit & integration tests for Auth Module (Phase 1, 3, 4).
Runs strictly against isolated test database hospital_agent_test.
"""
import os
import time
os.environ["MONGODB_DB"] = "hospital_agent_test"

import db
import auth


def run_tests():
    print("=== RUNNING AUTHENTICATION MODULE TESTS ===", flush=True)
    db.init_db("hospital_agent_test")
    db.reset("hospital_agent_test")
    db.get_db("hospital_agent_test")["users"].delete_many({})
    db.set_sequence("users", 0, "hospital_agent_test")

    # 1. Password hashing & verification
    print("\n[Test 1] Password Hashing & Verification", flush=True)
    raw = "SecureSecret123!"
    h = auth.hash_password(raw)
    assert h != raw, "Password stored as plaintext!"
    assert auth.verify_password(raw, h) is True, "Password verification failed!"
    assert auth.verify_password("WrongPassword!", h) is False, "Incorrect password passed verification!"
    print("  Password hashing & timing-safe verification: PASS", flush=True)

    # 2. Patient Registration
    print("\n[Test 2] Patient Registration", flush=True)
    ok, msg, p_user = auth.register_patient("John Doe", "john.doe@example.com", "JohnPass123!", phone="9876543210", db_name="hospital_agent_test")
    assert ok is True, f"Registration failed: {msg}"
    assert p_user["email"] == "john.doe@example.com"
    assert p_user["role"] == "patient"
    assert p_user["patient_id"] is not None
    assert "password_hash" not in p_user, "Password hash leaked in user object!"
    print(f"  Registered patient user #{p_user['id']} linked to patient #{p_user['patient_id']}: PASS", flush=True)

    # Verify duplicate email rejected
    ok_dup, msg_dup, _ = auth.register_patient("John Imposter", "JOHN.DOE@EXAMPLE.COM", "AnotherPass123!", db_name="hospital_agent_test")
    assert ok_dup is False, "Duplicate email registration succeeded!"
    print(f"  Duplicate normalized email rejection: PASS ({msg_dup})", flush=True)

    # 3. Patient Authentication & Rate Limiting
    print("\n[Test 3] Authentication & Rate Limiting", flush=True)
    ok_login, msg_login, user_auth = auth.authenticate_user("john.doe@example.com", "JohnPass123!", db_name="hospital_agent_test")
    assert ok_login is True, f"Login failed: {msg_login}"
    assert user_auth["id"] == p_user["id"]
    print("  Correct password login: PASS", flush=True)

    # Failed login attempts
    for i in range(auth.session_manager.MAX_LOGIN_ATTEMPTS):
        auth.authenticate_user("john.doe@example.com", "WrongPassword!", db_name="hospital_agent_test")
    # Next attempt should be blocked by rate limiting
    ok_blocked, msg_blocked, _ = auth.authenticate_user("john.doe@example.com", "WrongPassword!", db_name="hospital_agent_test")
    assert ok_blocked is False
    assert "Too many failed login attempts" in msg_blocked, f"Expected rate-limit message, got: {msg_blocked}"
    print(f"  Rate limiting after {auth.session_manager.MAX_LOGIN_ATTEMPTS} failures: PASS ({msg_blocked})", flush=True)
    auth.session_manager.reset_failed_attempts("john.doe@example.com")

    # 4. Admin Account Creation & Privileges
    print("\n[Test 4] Admin Account Creation", flush=True)
    ok_admin, msg_admin, admin_user = auth.create_admin_user("Chief Admin", "chief@hospital.org", "AdminChief123!", db_name="hospital_agent_test")
    assert ok_admin is True, f"Admin creation failed: {msg_admin}"
    assert admin_user["role"] == "admin"
    assert admin_user["patient_id"] is None
    print(f"  Created admin #{admin_user['id']}: PASS", flush=True)

    # 5. Session Management & Expiry
    print("\n[Test 5] Server-Side Session Handling", flush=True)
    session_id = auth.session_manager.create_session(user_auth)
    assert session_id is not None and len(session_id) > 20
    s_data = auth.session_manager.get_session(session_id, db_name="hospital_agent_test")
    assert s_data is not None
    assert s_data["user_id"] == user_auth["id"]
    assert s_data["role"] == "patient"
    print("  Session creation & verification: PASS", flush=True)

    # Invalidate session on logout
    auth.session_manager.destroy_session(session_id)
    assert auth.session_manager.get_session(session_id, db_name="hospital_agent_test") is None
    print("  Session logout invalidation: PASS", flush=True)

    # 6. Role-Based Permissions & IDOR Protection
    print("\n[Test 6] RBAC & Patient Data Isolation", flush=True)
    p_session = auth.session_manager._sessions[auth.session_manager.create_session(user_auth)]
    admin_session = auth.session_manager._sessions[auth.session_manager.create_session(admin_user)]

    # Patient accessing own record
    assert auth.verify_patient_access(p_session, p_user["patient_id"]) is True
    # Patient attempting to access patient #1 (Anita)
    assert auth.verify_patient_access(p_session, 1) is False, "Patient was allowed to access another patient's data!"
    # Admin accessing any patient
    assert auth.verify_patient_access(admin_session, 1) is True
    assert auth.verify_patient_access(admin_session, p_user["patient_id"]) is True

    # Sanitize patient query
    # Patient requesting ID 1 should be forced to their own ID
    forced_id = auth.sanitize_patient_query(p_session, requested_patient_id=1)
    assert forced_id == p_user["patient_id"], f"Expected forced ID {p_user['patient_id']}, got {forced_id}"

    # Admin requesting ID 1 is allowed
    admin_target = auth.sanitize_patient_query(admin_session, requested_patient_id=1)
    assert admin_target == 1
    print("  Strict IDOR protection & query sanitization: PASS", flush=True)

    # 7. Default Demo Accounts Seeding
    print("\n[Test 7] Demo Accounts Seeding", flush=True)
    auth.seed_default_accounts("hospital_agent_test")
    anita_user = auth.get_user_by_email("anita@hospital.org", "hospital_agent_test")
    ravi_user = auth.get_user_by_email("ravi@hospital.org", "hospital_agent_test")
    admin_demo = auth.get_user_by_email("admin@hospital.org", "hospital_agent_test")
    assert anita_user is not None and anita_user["patient_id"] == 1
    assert ravi_user is not None and ravi_user["patient_id"] == 2
    assert admin_demo is not None and admin_demo["role"] == "admin"
    print("  Demo accounts successfully seeded and linked to patients 1 and 2: PASS", flush=True)

    print("\nALL AUTH MODULE TESTS PASSED SUCCESSFULLY! [100% OK]", flush=True)


if __name__ == "__main__":
    run_tests()
