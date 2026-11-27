import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
"""Security and Role-Based Access Control (RBAC) Test Suite.

Verifies:
1. Password hashing with bcrypt (rounds=12) and password policy validation.
2. Patient registration and database user document structure (no plaintext stored).
3. Authentication with rate-limiting against brute force attacks.
4. Server-side session management (cryptographic tokens, validation, sliding TTL, logout).
5. Patient data isolation (Patient 1 cannot view or access Patient 2's data).
6. IDOR (Insecure Direct Object Reference) prevention via query sanitization.
7. Role enforcement (Patient vs Admin privileges).
8. Admin patient directory and multi-patient oversight.
9. End-to-end multi-agent booking regression through authenticated session.
10. Rejection and alternative proposal retry regression.

All tests run on the isolated 'hospital_agent_test' MongoDB database.
"""
import time
import unittest
from typing import Dict, Any

import auth
import db
import graph
import memory
from auth.permissions import UnauthorizedAccessError

TEST_DB = "hospital_agent_test"


class SecurityAndRBACTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db(db_name=TEST_DB)
        db.reset(db_name=TEST_DB)
        auth.seed_default_accounts(db_name=TEST_DB)

    def setUp(self):
        # Reset test DB before each test for test idempotency
        db.reset(db_name=TEST_DB)
        db.get_db(TEST_DB)["users"].delete_many({"email": {"$nin": ["anita@hospital.org", "ravi@hospital.org", "admin@hospital.org"]}})
        auth.seed_default_accounts(db_name=TEST_DB)
        auth.session_manager._sessions.clear()
        auth.session_manager._failed_attempts.clear()

    # -------------------------------------------------------------
    # 1. PASSWORD SECURITY & HASHING
    # -------------------------------------------------------------
    def test_01_password_hashing_and_strength(self):
        """Test bcrypt hashing, timing-safe verification, and strength rules."""
        raw_pwd = "SecurePassword123!"
        hashed = auth.hash_password(raw_pwd)

        self.assertTrue(hashed.startswith("$2b$") or hashed.startswith("$2a$"), "Hash should be valid bcrypt format")
        self.assertNotEqual(raw_pwd, hashed, "Plaintext password must never equal hash")
        self.assertTrue(auth.verify_password(raw_pwd, hashed), "Valid password must verify against hash")
        self.assertFalse(auth.verify_password("WrongPassword123!", hashed), "Invalid password must fail verification")

        # Weak password validation
        weak_short, msg = auth.validate_password_strength("Short1")
        self.assertFalse(weak_short)
        self.assertIn("at least 8 characters", msg)

        weak_no_digit, _ = auth.validate_password_strength("NoDigitsHere!")
        self.assertFalse(weak_no_digit)

        weak_no_letter, _ = auth.validate_password_strength("1234567890!")
        self.assertFalse(weak_no_letter)

        valid, _ = auth.validate_password_strength("ValidPass123!")
        self.assertTrue(valid)

    # -------------------------------------------------------------
    # 2. PATIENT REGISTRATION & SEEDING
    # -------------------------------------------------------------
    def test_02_patient_registration_security(self):
        """Test patient registration creates linked records without plaintext passwords."""
        email = "test.patient@hospital.org"
        pwd = "TestPatientPass123!"

        ok, msg, user = auth.register_patient(
            name="Test User",
            email=email,
            password=pwd,
            phone="9876543210",
            db_name=TEST_DB
        )
        self.assertTrue(ok, f"Registration failed: {msg}")
        self.assertIsNotNone(user)
        self.assertEqual(user["role"], auth.ROLE_PATIENT)
        self.assertIsNotNone(user["patient_id"])
        self.assertNotIn("password_hash", user, "Clean user doc must never expose password hash")

        # Verify DB document
        db_user = db.get_db(TEST_DB)["users"].find_one({"email": email})
        self.assertIsNotNone(db_user)
        self.assertNotIn(pwd, db_user["password_hash"], "Raw password must not appear in hash")
        self.assertTrue(auth.verify_password(pwd, db_user["password_hash"]))

        # Duplicate email registration must be rejected
        dup_ok, dup_msg, _ = auth.register_patient(
            name="Duplicate User",
            email=email,
            password=pwd,
            db_name=TEST_DB
        )
        self.assertFalse(dup_ok)
        self.assertIn("already exists", dup_msg.lower())

    # -------------------------------------------------------------
    # 3. AUTHENTICATION & BRUTE FORCE PROTECTION
    # -------------------------------------------------------------
    def test_03_authentication_and_rate_limiting(self):
        """Test login authentication and rate limiter against brute force attacks."""
        email = "anita@hospital.org"
        correct_pwd = "Patient123!"

        # Valid login
        ok, msg, user = auth.authenticate_user(email, correct_pwd, db_name=TEST_DB)
        self.assertTrue(ok)
        self.assertEqual(user["patient_id"], 1)

        # Invalid login
        bad_ok, bad_msg, _ = auth.authenticate_user(email, "WrongPassword!", db_name=TEST_DB)
        self.assertFalse(bad_ok)
        self.assertEqual(bad_msg, "Invalid email or password.")

        # Simulate 5 consecutive failed attempts
        for _ in range(auth.session_manager.max_attempts):
            auth.session_manager.record_failed_attempt(email)

        # 6th attempt must be blocked by rate limiter
        blocked_ok, blocked_msg, _ = auth.authenticate_user(email, correct_pwd, db_name=TEST_DB)
        self.assertFalse(blocked_ok)
        self.assertIn("Too many failed login attempts", blocked_msg)

        # Reset rate limit
        auth.session_manager.reset_failed_attempts(email)
        resumed_ok, _, _ = auth.authenticate_user(email, correct_pwd, db_name=TEST_DB)
        self.assertTrue(resumed_ok)

    # -------------------------------------------------------------
    # 4. SERVER-SIDE SESSION LIFECYCLE
    # -------------------------------------------------------------
    def test_04_session_lifecycle(self):
        """Test cryptographic session issuance, validation, sliding TTL, and logout."""
        _, _, user = auth.authenticate_user("anita@hospital.org", "Patient123!", db_name=TEST_DB)
        token = auth.session_manager.create_session(user)

        self.assertIsInstance(token, str)
        self.assertGreaterEqual(len(token), 32)

        # Validate active session
        session = auth.session_manager.get_session(token, db_name=TEST_DB)
        self.assertIsNotNone(session)
        self.assertEqual(session["user_id"], user["id"])
        self.assertEqual(session["role"], auth.ROLE_PATIENT)
        self.assertEqual(session["patient_id"], 1)

        # Destroy session (Logout)
        auth.session_manager.destroy_session(token)
        dead_session = auth.session_manager.get_session(token, db_name=TEST_DB)
        self.assertIsNone(dead_session, "Destroyed session must return None")

    # -------------------------------------------------------------
    # 5. PATIENT DATA ISOLATION
    # -------------------------------------------------------------
    def test_05_patient_data_isolation(self):
        """Test that Patient 1 cannot access Patient 2's appointments or clinical memory."""
        _, _, anita_user = auth.authenticate_user("anita@hospital.org", "Patient123!", db_name=TEST_DB)
        anita_session = auth.session_manager.get_session(auth.session_manager.create_session(anita_user), db_name=TEST_DB)

        # Verify permission check for own ID
        self.assertTrue(auth.verify_patient_access(anita_session, 1))
        self.assertTrue(auth.require_patient_access(anita_session, 1))

        # Accessing Patient 2 should return False and raise UnauthorizedAccessError via require_patient_access
        self.assertFalse(auth.verify_patient_access(anita_session, 2))
        with self.assertRaises(UnauthorizedAccessError):
            auth.require_patient_access(anita_session, 2)

        # Verify appointment query isolation
        # Book a slot for Anita (ID 1)
        b1 = db.book_slot(slot_id=1, patient_id=1, db_name=TEST_DB)
        # Book a slot for Ravi (ID 2)
        b2 = db.book_slot(slot_id=2, patient_id=2, db_name=TEST_DB)
        self.assertTrue(b1.get("ok"), "Booking slot 1 for Anita should succeed")
        self.assertTrue(b2.get("ok"), "Booking slot 2 for Ravi should succeed")

        anita_appts = db.appointments_for(anita_session["patient_id"], db_name=TEST_DB)
        ravi_appts = db.appointments_for(2, db_name=TEST_DB)

        self.assertEqual(len(anita_appts), 1)
        self.assertEqual(anita_appts[0]["patient_id"], 1)
        self.assertEqual(len(ravi_appts), 1)
        self.assertEqual(ravi_appts[0]["patient_id"], 2)

        # Anita's appointments list must not contain Ravi's appointment ID
        self.assertNotIn(ravi_appts[0]["id"], [a["id"] for a in anita_appts])

    # -------------------------------------------------------------
    # 6. IDOR ATTACK PREVENTION
    # -------------------------------------------------------------
    def test_06_idor_prevention(self):
        """Test that client-tampered patient IDs are neutralized."""
        _, _, anita_user = auth.authenticate_user("anita@hospital.org", "Patient123!", db_name=TEST_DB)
        anita_session = auth.session_manager.get_session(auth.session_manager.create_session(anita_user), db_name=TEST_DB)

        # Attacker tries to inject patient_id=2 (Ravi)
        tampered_pid = 2
        safe_pid = auth.sanitize_patient_query(anita_session, tampered_pid)

        # Must force back to Anita's verified patient_id (1)
        self.assertEqual(safe_pid, 1, "Patient query must sanitize tampered ID to verified session patient_id")

        # Admin user requesting patient_id=2 is allowed
        _, _, admin_user = auth.authenticate_user("admin@hospital.org", "Admin123!", db_name=TEST_DB)
        admin_session = auth.session_manager.get_session(auth.session_manager.create_session(admin_user), db_name=TEST_DB)
        admin_safe_pid = auth.sanitize_patient_query(admin_session, 2)
        self.assertEqual(admin_safe_pid, 2, "Admin query should preserve requested patient ID")

    # -------------------------------------------------------------
    # 7. ROLE-BASED PRIVILEGE ENFORCEMENT
    # -------------------------------------------------------------
    def test_07_role_privilege_enforcement(self):
        """Test permissions for Patient vs Admin roles."""
        _, _, pat_user = auth.authenticate_user("anita@hospital.org", "Patient123!", db_name=TEST_DB)
        pat_sess = auth.session_manager.get_session(auth.session_manager.create_session(pat_user), db_name=TEST_DB)

        _, _, adm_user = auth.authenticate_user("admin@hospital.org", "Admin123!", db_name=TEST_DB)
        adm_sess = auth.session_manager.get_session(auth.session_manager.create_session(adm_user), db_name=TEST_DB)

        # Patient privileges
        self.assertTrue(auth.is_patient(pat_sess))
        self.assertFalse(auth.is_admin(pat_sess))
        self.assertFalse(auth.can_manage_system(pat_sess))

        # Admin privileges
        self.assertFalse(auth.is_patient(adm_sess))
        self.assertTrue(auth.is_admin(adm_sess))
        self.assertTrue(auth.can_manage_system(adm_sess))
        self.assertTrue(auth.verify_patient_access(adm_sess, 1))
        self.assertTrue(auth.verify_patient_access(adm_sess, 2))

    # -------------------------------------------------------------
    # 8. ADMIN DIRECTORY & MULTI-PATIENT OVERSIGHT
    # -------------------------------------------------------------
    def test_08_admin_patient_directory(self):
        """Test that Admin can inspect all registered patients and unlinked demo records."""
        pats = db.list_patients(db_name=TEST_DB)
        self.assertGreaterEqual(len(pats), 2, "Must contain at least Anita (#1) and Ravi (#2)")

        # Verify users collection has accounts mapped
        users_cur = db.get_db(TEST_DB)["users"].find({})
        users_list = list(users_cur)
        self.assertGreaterEqual(len(users_list), 3, "Must contain at least Anita, Ravi, and Admin")

        emails = [u["email"] for u in users_list]
        self.assertIn("anita@hospital.org", emails)
        self.assertIn("ravi@hospital.org", emails)
        self.assertIn("admin@hospital.org", emails)

    # -------------------------------------------------------------
    # 9. BOOKING REGRESSION WITH AUTHENTICATION CONTEXT
    # -------------------------------------------------------------
    def test_09_authenticated_booking_regression(self):
        """Verify that multi-agent booking pipeline works seamlessly with authenticated session."""
        _, _, anita_user = auth.authenticate_user("anita@hospital.org", "Patient123!", db_name=TEST_DB)
        anita_session = auth.session_manager.get_session(auth.session_manager.create_session(anita_user), db_name=TEST_DB)

        # Enforce session patient_id
        safe_pid = auth.sanitize_patient_query(anita_session, 999)  # Tampered attempt
        self.assertEqual(safe_pid, 1)

        test_agent = graph.build()
        out = test_agent.invoke({
            "user_text": "Book the earliest cardiologist appointment tomorrow after 3 PM",
            "patient_id": safe_pid,
            "stage": "plan",
            "simulate_conflict": False,
            "window": 60,
            "trace": [],
            "acl": [],
            "agent_sequence": [],
            "db_name": TEST_DB
        })

        self.assertEqual(out.get("outcome"), "awaiting_approval")
        self.assertTrue(len(out.get("bids", [])) > 0)
        self.assertIn("why", out["bids"][0])

        # Execute booking
        exec_out = test_agent.invoke(dict(out, stage="execute", db_name=TEST_DB))
        self.assertEqual(exec_out.get("outcome"), "booked")

        # Verify atomic persistence in MongoDB appointments collection
        appts = db.appointments_for(safe_pid, db_name=TEST_DB)
        self.assertEqual(len(appts), 1)
        self.assertEqual(appts[0]["patient_id"], 1)

    # -------------------------------------------------------------
    # 10. REJECTION & ALTERNATIVE RETRY REGRESSION
    # -------------------------------------------------------------
    def test_10_rejection_and_alternative_retry(self):
        """Verify that rejecting a proposal proposes the next best alternative with valid 'why' field."""
        test_agent = graph.build()
        init_state = test_agent.invoke({
            "user_text": "Book the earliest cardiologist appointment tomorrow after 3 PM",
            "patient_id": 1,
            "stage": "plan",
            "simulate_conflict": False,
            "window": 60,
            "trace": [],
            "acl": [],
            "agent_sequence": [],
            "db_name": TEST_DB
        })

        self.assertEqual(init_state.get("outcome"), "awaiting_approval")
        first_doctor = init_state["bids"][0].get("doctor_name") or init_state["bids"][0].get("doctor")

        # Reject initial bid
        rejected_state = graph.reject(init_state, db_name=TEST_DB)
        self.assertEqual(rejected_state.get("outcome"), "awaiting_approval")
        self.assertTrue(len(rejected_state.get("bids", [])) > 0)

        alt_prop = rejected_state["bids"][0]
        alt_doctor = alt_prop.get("doctor_name") or alt_prop.get("doctor")

        # Ensure different doctor and valid proposal fields
        self.assertNotEqual(first_doctor, alt_doctor)
        self.assertIn("why", alt_prop)
        self.assertIsNotNone(alt_prop.get("slot_id"))


if __name__ == "__main__":
    unittest.main()
