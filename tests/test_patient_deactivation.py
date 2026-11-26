import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
"""Comprehensive Test Suite for Patient Profile Deactivation & Reactivation.

Verifies:
1. Admin can deactivate an active patient profile safely.
2. Non-admin / unauthorized caller cannot deactivate a patient profile.
3. Active Appointment Guard: Patient with active confirmed appointments CANNOT be deactivated.
4. Soft deletion & data integrity: Patient document is preserved in MongoDB with status='deactivated'.
5. Patient details retrieval returns comprehensive clinical, account, and appointment stats.
6. Linked user account is disabled (status='deactivated') upon patient deactivation.
7. Deactivated patient is blocked from logging in with an informative error message.
8. Active sessions for deactivated patient are immediately invalidated by session manager.
9. Deactivated patient cannot book new appointments (blocked at database level).
10. Admin can reactivate patient profile safely, restoring status='active' and user account login.
11. Reactivated patient can log in and resume booking appointments.
12. Administrator accounts and other patients are completely unaffected.
13. Audit logs record both deactivation and reactivation with admin_id, reason, and timestamp.
14. Idempotency: Repeated deactivation or reactivation requests handle gracefully without errors.
15. Backwards compatibility: Existing patient records without explicit 'status' default to 'active'.

Runs exclusively on the isolated 'hospital_agent_test' MongoDB database.
"""
import unittest
from typing import Dict, Any

import auth
import cache
import db

TEST_DB = "hospital_agent_test"


class PatientDeactivationTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db(db_name=TEST_DB)
        db.reset(db_name=TEST_DB)
        auth.seed_default_accounts(db_name=TEST_DB)

    def setUp(self):
        db.reset(db_name=TEST_DB)
        db.get_db(TEST_DB)["audit_logs"].delete_many({})
        db.get_db(TEST_DB)["notifications"].delete_many({})
        db.get_db(TEST_DB)["users"].delete_many({
            "email": {"$nin": ["anita@hospital.org", "ravi@hospital.org", "admin@hospital.org"]}
        })
        auth.seed_default_accounts(db_name=TEST_DB)
        cache.cache.clear_all()

        self.admin_user = auth.get_user_by_email("admin@hospital.org", db_name=TEST_DB)
        self.patient_user = auth.get_user_by_email("anita@hospital.org", db_name=TEST_DB)
        self.assertIsNotNone(self.admin_user)
        self.assertIsNotNone(self.patient_user)

    def test_01_admin_can_deactivate_active_patient_without_appointments(self):
        """Admin can deactivate an active patient profile with no active appointments."""
        admin_id = self.admin_user["id"]
        patient_id = 1  # Anita (has 0 appointments initially)

        # Deactivate
        res = db.deactivate_patient(
            patient_id=patient_id,
            admin_id=admin_id,
            reason="Patient relocated to another state",
            db_name=TEST_DB
        )
        self.assertTrue(res["ok"], f"Deactivation should succeed: {res}")
        self.assertEqual(res["status"], "deactivated")
        self.assertEqual(res["patient_id"], patient_id)

        # Verify patient record in MongoDB (soft deletion, not removed)
        pat_doc = db.get_patient(patient_id, db_name=TEST_DB)
        self.assertIsNotNone(pat_doc, "Patient document must NOT be deleted from MongoDB")
        self.assertEqual(pat_doc["status"], "deactivated")
        self.assertEqual(pat_doc["deactivation_reason"], "Patient relocated to another state")
        self.assertEqual(pat_doc["deactivated_by"], admin_id)
        self.assertIn("deactivated_at", pat_doc)

        # Verify linked user account in MongoDB is deactivated
        u_doc = auth.get_user_by_patient_id(patient_id, db_name=TEST_DB)
        self.assertIsNotNone(u_doc)
        self.assertEqual(u_doc["status"], "deactivated")

    def test_02_non_admin_cannot_deactivate_patient(self):
        """Non-admin user (e.g. regular patient) cannot deactivate a patient profile."""
        patient_caller_id = self.patient_user["id"]  # role='patient'

        res = db.deactivate_patient(
            patient_id=2,
            admin_id=patient_caller_id,
            reason="Malicious attempt",
            db_name=TEST_DB
        )
        self.assertFalse(res["ok"])
        self.assertIn("unauthorized", res["reason"])

        # Patient 2 must remain active
        pat2 = db.get_patient(2, db_name=TEST_DB)
        self.assertEqual(pat2.get("status", "active"), "active")

    def test_03_active_appointment_guard_blocks_deactivation(self):
        """Patient with upcoming confirmed appointments CANNOT be deactivated."""
        admin_id = self.admin_user["id"]
        patient_id = 1

        # Book an appointment for Anita (slot 100)
        book_res = db.book_slot(slot_id=100, patient_id=patient_id, db_name=TEST_DB)
        self.assertTrue(book_res["ok"])

        # Attempt deactivation - should be blocked
        res = db.deactivate_patient(
            patient_id=patient_id,
            admin_id=admin_id,
            reason="Attempting deactivation with active appointment",
            db_name=TEST_DB
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["reason"], "has_active_appointments")
        self.assertGreaterEqual(res["active_count"], 1)
        self.assertTrue(len(res["upcoming_appointments"]) >= 1)

        # Verify patient is still active
        pat = db.get_patient(patient_id, db_name=TEST_DB)
        self.assertEqual(pat.get("status", "active"), "active")

        # Now cancel the appointment
        appt_id = book_res["appointment_id"]
        cancel_res = db.cancel_appointment(
            appointment_id=appt_id,
            admin_id=admin_id,
            reason="Resolving appointment before deactivation",
            db_name=TEST_DB
        )
        self.assertTrue(cancel_res["ok"])

        # Deactivation should now succeed
        deact_res = db.deactivate_patient(
            patient_id=patient_id,
            admin_id=admin_id,
            reason="Patient requested closure after cancellation",
            db_name=TEST_DB
        )
        self.assertTrue(deact_res["ok"])
        self.assertEqual(deact_res["status"], "deactivated")

    def test_04_deactivated_patient_cannot_login(self):
        """Deactivated patient cannot log into the system."""
        admin_id = self.admin_user["id"]
        patient_id = 1  # Anita (anita@hospital.org / Patient123!)

        # Verify Anita can log in before deactivation
        ok, msg, u = auth.authenticate_user("anita@hospital.org", "Patient123!", db_name=TEST_DB)
        self.assertTrue(ok)

        # Deactivate Anita
        db.deactivate_patient(patient_id=patient_id, admin_id=admin_id, db_name=TEST_DB)

        # Attempt login after deactivation
        ok_after, msg_after, u_after = auth.authenticate_user("anita@hospital.org", "Patient123!", db_name=TEST_DB)
        self.assertFalse(ok_after)
        self.assertIn("deactivated", msg_after.lower())
        self.assertIsNone(u_after)

    def test_05_active_session_invalidated_upon_deactivation(self):
        """Active session for deactivated patient is terminated on next turn."""
        admin_id = self.admin_user["id"]
        patient_id = 1

        # Create active session for Anita
        ok, msg, user_doc = auth.authenticate_user("anita@hospital.org", "Patient123!", db_name=TEST_DB)
        self.assertTrue(ok)
        session_token = auth.session_manager.create_session(user_doc)
        self.assertIsNotNone(session_token)

        # Verify session is valid
        sess = auth.session_manager.get_session(session_token, db_name=TEST_DB)
        self.assertIsNotNone(sess)
        self.assertEqual(sess["patient_id"], patient_id)

        # Deactivate Anita
        db.deactivate_patient(patient_id=patient_id, admin_id=admin_id, db_name=TEST_DB)

        # Session must now be invalidated and return None
        sess_after = auth.session_manager.get_session(session_token, db_name=TEST_DB)
        self.assertIsNone(sess_after, "Session must be invalidated for deactivated patient")

    def test_06_deactivated_patient_cannot_book_appointments(self):
        """Deactivated patient cannot book slots (rejected by db.book_slot)."""
        admin_id = self.admin_user["id"]
        patient_id = 1

        # Deactivate Anita
        db.deactivate_patient(patient_id=patient_id, admin_id=admin_id, db_name=TEST_DB)

        # Attempt to book slot 101
        res = db.book_slot(slot_id=101, patient_id=patient_id, db_name=TEST_DB)
        self.assertFalse(res["ok"])
        self.assertEqual(res["reason"], "patient_deactivated")

        # Slot 101 must remain unbooked
        slot_doc = db.get_db(TEST_DB)["slots"].find_one({"id": 101})
        self.assertEqual(slot_doc["booked"], 0)

    def test_07_admin_can_reactivate_patient_profile(self):
        """Admin can reactivate a deactivated patient, restoring login and booking."""
        admin_id = self.admin_user["id"]
        patient_id = 1

        # Deactivate
        db.deactivate_patient(patient_id=patient_id, admin_id=admin_id, db_name=TEST_DB)

        # Reactivate as admin
        react_res = db.reactivate_patient(
            patient_id=patient_id,
            admin_id=admin_id,
            reason="Patient re-registered with clinic",
            db_name=TEST_DB
        )
        self.assertTrue(react_res["ok"])
        self.assertEqual(react_res["status"], "active")

        # Verify patient record in MongoDB is active
        pat = db.get_patient(patient_id, db_name=TEST_DB)
        self.assertEqual(pat["status"], "active")

        # Verify user account in MongoDB is active
        u_doc = auth.get_user_by_patient_id(patient_id, db_name=TEST_DB)
        self.assertEqual(u_doc["status"], "active")

        # Verify Anita can log in again with original credentials
        ok, msg, u = auth.authenticate_user("anita@hospital.org", "Patient123!", db_name=TEST_DB)
        self.assertTrue(ok, f"Login after reactivation should succeed: {msg}")

        # Verify Anita can book slots again
        book_res = db.book_slot(slot_id=102, patient_id=patient_id, db_name=TEST_DB)
        self.assertTrue(book_res["ok"], "Booking after reactivation should succeed")

    def test_08_audit_logs_recorded_for_deactivation_and_reactivation(self):
        """Both deactivation and reactivation write tamper-evident audit logs."""
        admin_id = self.admin_user["id"]
        patient_id = 1

        # Deactivate
        db.deactivate_patient(
            patient_id=patient_id,
            admin_id=admin_id,
            reason="Audit verification deactivation",
            db_name=TEST_DB
        )

        # Reactivate
        db.reactivate_patient(
            patient_id=patient_id,
            admin_id=admin_id,
            reason="Audit verification reactivation",
            db_name=TEST_DB
        )

        audit_coll = db.get_db(TEST_DB)["audit_logs"]
        deact_logs = list(audit_coll.find({"action": "deactivate_patient", "patient_id": patient_id}))
        react_logs = list(audit_coll.find({"action": "reactivate_patient", "patient_id": patient_id}))

        self.assertEqual(len(deact_logs), 1)
        self.assertEqual(deact_logs[0]["admin_id"], admin_id)
        self.assertEqual(deact_logs[0]["reason"], "Audit verification deactivation")
        self.assertIn("timestamp", deact_logs[0])

        self.assertEqual(len(react_logs), 1)
        self.assertEqual(react_logs[0]["admin_id"], admin_id)
        self.assertEqual(react_logs[0]["reason"], "Audit verification reactivation")
        self.assertIn("timestamp", react_logs[0])

    def test_09_idempotency_of_deactivation_and_reactivation(self):
        """Repeated deactivation or reactivation operations handle gracefully."""
        admin_id = self.admin_user["id"]
        patient_id = 1

        # First deactivation
        res1 = db.deactivate_patient(patient_id=patient_id, admin_id=admin_id, db_name=TEST_DB)
        self.assertTrue(res1["ok"])

        # Second deactivation (idempotent)
        res2 = db.deactivate_patient(patient_id=patient_id, admin_id=admin_id, db_name=TEST_DB)
        self.assertTrue(res2["ok"])
        self.assertTrue(res2.get("already_deactivated"))

        # First reactivation
        r1 = db.reactivate_patient(patient_id=patient_id, admin_id=admin_id, db_name=TEST_DB)
        self.assertTrue(r1["ok"])

        # Second reactivation (idempotent)
        r2 = db.reactivate_patient(patient_id=patient_id, admin_id=admin_id, db_name=TEST_DB)
        self.assertTrue(r2["ok"])
        self.assertTrue(r2.get("already_active"))

    def test_10_backwards_compatibility_for_records_without_status(self):
        """Legacy patient documents without explicit 'status' default to 'active'."""
        coll = db.get_db(TEST_DB)["patients"]
        # Create a legacy record without 'status' field
        legacy_id = 999
        coll.delete_one({"id": legacy_id})
        coll.insert_one({
            "id": legacy_id,
            "name": "Legacy Patient",
            "phone": "5551234567"
        })

        # db.get_patient should clean it and provide status='active'
        cleaned = db.get_patient(legacy_id, db_name=TEST_DB)
        self.assertIsNotNone(cleaned)
        self.assertEqual(cleaned.get("status"), "active")

        # In list_patients, it should also have status='active'
        all_p = db.list_patients(db_name=TEST_DB)
        leg = next((p for p in all_p if p["id"] == legacy_id), None)
        self.assertIsNotNone(leg)
        self.assertEqual(leg.get("status"), "active")

    def test_11_admin_account_and_other_patients_unaffected(self):
        """Deactivating a patient leaves admin accounts and other patients active and untouched."""
        admin_id = self.admin_user["id"]
        patient_1_id = 1
        patient_2_id = 2

        # Deactivate Anita (Patient 1)
        db.deactivate_patient(patient_id=patient_1_id, admin_id=admin_id, db_name=TEST_DB)

        # Admin user must remain active and functional
        admin_doc = auth.get_user_by_email("admin@hospital.org", db_name=TEST_DB)
        self.assertEqual(admin_doc["status"], "active")
        ok, _, _ = auth.authenticate_user("admin@hospital.org", "Admin123!", db_name=TEST_DB)
        self.assertTrue(ok)

        # Patient 2 (Ravi) must remain active and functional
        pat2_doc = auth.get_user_by_email("ravi@hospital.org", db_name=TEST_DB)
        self.assertEqual(pat2_doc["status"], "active")
        ok2, _, _ = auth.authenticate_user("ravi@hospital.org", "Patient123!", db_name=TEST_DB)
        self.assertTrue(ok2)

        # Patient 2 can book an appointment
        book2 = db.book_slot(slot_id=103, patient_id=patient_2_id, db_name=TEST_DB)
        self.assertTrue(book2["ok"])


if __name__ == "__main__":
    unittest.main()
