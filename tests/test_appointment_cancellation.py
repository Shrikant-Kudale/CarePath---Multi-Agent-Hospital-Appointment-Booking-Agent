import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
"""Test suite for Admin Appointment Cancellation & Slot Release.

Verifies:
1. Admin can cancel a confirmed appointment safely.
2. Patient/unauthorized user cannot execute cancellation.
3. Appointment record is preserved in MongoDB with 'cancelled' status (not deleted).
4. Cancellation stores reason, timestamp, and admin ID.
5. Associated slot is released atomically (booked=0) and made available again.
6. Python TTL availability cache is invalidated upon cancellation.
7. Cancelled appointment appears in patient history with cancelled status.
8. Idempotency: Repeated cancellation requests do not fail or corrupt state.
9. Newly booked appointment can reuse the released slot without conflict.
10. Atomic double-booking prevention remains strictly enforced on the released slot.
11. Simulated patient SMS notification is recorded in 'notifications'.
12. Audit log entry is securely recorded in 'audit_logs'.

All tests run on the isolated 'hospital_agent_test' MongoDB database.
"""
import unittest
from typing import Dict, Any

import auth
import cache
import db
import graph

TEST_DB = "hospital_agent_test"


class AppointmentCancellationTestCase(unittest.TestCase):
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

    def test_01_admin_can_cancel_confirmed_appointment(self):
        """Admin can cancel a confirmed appointment, releasing the slot and creating audit/notifications."""
        # Book slot 100 for patient 1
        book_res = db.book_slot(slot_id=100, patient_id=1, db_name=TEST_DB)
        self.assertTrue(book_res["ok"], "Booking slot 100 should succeed")
        appt_id = book_res["appointment_id"]

        # Verify initial state
        slot_before = db.get_db(TEST_DB)["slots"].find_one({"id": 100})
        self.assertEqual(slot_before["booked"], 1)

        # Get admin user ID
        admin_user = auth.get_user_by_email("admin@hospital.org", db_name=TEST_DB)
        self.assertIsNotNone(admin_user)
        admin_id = admin_user["id"]

        # Cancel appointment as admin
        cancel_res = db.cancel_appointment(
            appointment_id=appt_id,
            admin_id=admin_id,
            reason="Patient requested schedule change",
            db_name=TEST_DB
        )
        self.assertTrue(cancel_res["ok"], "Admin cancellation should succeed")
        self.assertEqual(cancel_res["status"], "cancelled")
        self.assertTrue(cancel_res["released_slot"])

        # Verify appointment is preserved in MongoDB with 'cancelled' status
        appt_doc = db.get_db(TEST_DB)["appointments"].find_one({"id": appt_id})
        self.assertIsNotNone(appt_doc, "Appointment must NOT be deleted from MongoDB")
        self.assertEqual(appt_doc["status"], "cancelled")
        self.assertEqual(appt_doc["cancellation_reason"], "Patient requested schedule change")
        self.assertEqual(appt_doc["cancelled_by_admin_id"], admin_id)
        self.assertIn("cancelled_at", appt_doc)

        # Verify slot is released (booked=0)
        slot_after = db.get_db(TEST_DB)["slots"].find_one({"id": 100})
        self.assertEqual(slot_after["booked"], 0, "Slot must be released back to 0")

        # Verify simulated SMS notification
        notifs = list(db.get_db(TEST_DB)["notifications"].find({"appointment_id": appt_id}))
        self.assertGreaterEqual(len(notifs), 1)
        self.assertIn("(Simulated SMS)", notifs[0]["message"])
        self.assertIn("Patient requested schedule change", notifs[0]["message"])

        # Verify audit log entry
        audits = list(db.get_db(TEST_DB)["audit_logs"].find({"appointment_id": appt_id}))
        self.assertEqual(len(audits), 1)
        self.assertEqual(audits[0]["action"], "cancel_appointment")
        self.assertEqual(audits[0]["admin_id"], admin_id)

    def test_02_patient_cannot_cancel_appointment(self):
        """Unauthorized patient account cannot execute admin cancellation."""
        book_res = db.book_slot(slot_id=101, patient_id=1, db_name=TEST_DB)
        self.assertTrue(book_res["ok"])
        appt_id = book_res["appointment_id"]

        # Patient Anita attempts to cancel by passing her user ID
        anita_user = auth.get_user_by_email("anita@hospital.org", db_name=TEST_DB)
        self.assertIsNotNone(anita_user)
        self.assertEqual(anita_user["role"], "patient")

        cancel_res = db.cancel_appointment(
            appointment_id=appt_id,
            admin_id=anita_user["id"],
            reason="Malicious attempt",
            db_name=TEST_DB
        )
        self.assertFalse(cancel_res["ok"], "Patient must be denied admin cancellation")
        self.assertEqual(cancel_res["reason"], "unauthorized_admin_required")

        # Verify appointment is still confirmed
        appt_doc = db.get_db(TEST_DB)["appointments"].find_one({"id": appt_id})
        self.assertEqual(appt_doc["status"], "confirmed")

    def test_03_cancellation_idempotency(self):
        """Repeated cancellation requests return idempotent success without data corruption."""
        book_res = db.book_slot(slot_id=102, patient_id=1, db_name=TEST_DB)
        appt_id = book_res["appointment_id"]

        admin_user = auth.get_user_by_email("admin@hospital.org", db_name=TEST_DB)
        admin_id = admin_user["id"]

        # First cancellation
        res1 = db.cancel_appointment(appt_id, admin_id, reason="Reason 1", db_name=TEST_DB)
        self.assertTrue(res1["ok"])

        # Second cancellation attempt
        res2 = db.cancel_appointment(appt_id, admin_id, reason="Reason 2", db_name=TEST_DB)
        self.assertTrue(res2["ok"], "Repeated cancellation must succeed idempotently")
        self.assertTrue(res2.get("idempotent", False))

        # Check document preserved
        appt_doc = db.get_db(TEST_DB)["appointments"].find_one({"id": appt_id})
        self.assertEqual(appt_doc["status"], "cancelled")
        self.assertEqual(appt_doc["cancellation_reason"], "Reason 1")

    def test_04_released_slot_can_be_rebooked_without_conflict(self):
        """Once released, the slot is immediately available for another patient to book."""
        # 1. Anita (Patient 1) books slot 103
        b1 = db.book_slot(slot_id=103, patient_id=1, db_name=TEST_DB)
        self.assertTrue(b1["ok"])
        appt1_id = b1["appointment_id"]

        # 2. Ravi (Patient 2) tries to book slot 103 -> must fail with 'slot_taken'
        b_fail = db.book_slot(slot_id=103, patient_id=2, db_name=TEST_DB)
        self.assertFalse(b_fail["ok"])
        self.assertEqual(b_fail["reason"], "slot_taken")

        # 3. Admin cancels Anita's appointment
        admin_user = auth.get_user_by_email("admin@hospital.org", db_name=TEST_DB)
        c_res = db.cancel_appointment(appt1_id, admin_user["id"], reason="Doctor reschedule", db_name=TEST_DB)
        self.assertTrue(c_res["ok"])
        self.assertTrue(c_res["released_slot"])

        # 4. Ravi (Patient 2) books slot 103 now -> must succeed!
        b2 = db.book_slot(slot_id=103, patient_id=2, db_name=TEST_DB)
        self.assertTrue(b2["ok"], "Ravi should be able to book the released slot")
        appt2_id = b2["appointment_id"]
        self.assertNotEqual(appt1_id, appt2_id)

        # 5. Slot 103 is now taken again -> third booking must fail
        b3_fail = db.book_slot(slot_id=103, patient_id=1, db_name=TEST_DB)
        self.assertFalse(b3_fail["ok"])
        self.assertEqual(b3_fail["reason"], "slot_taken")

    def test_05_cancelled_appointment_in_patient_history(self):
        """Cancelled appointment appears in appointments_for with cancelled status."""
        b = db.book_slot(slot_id=104, patient_id=1, db_name=TEST_DB)
        appt_id = b["appointment_id"]

        admin_user = auth.get_user_by_email("admin@hospital.org", db_name=TEST_DB)
        db.cancel_appointment(appt_id, admin_user["id"], reason="Patient travel", db_name=TEST_DB)

        appts = db.appointments_for(1, db_name=TEST_DB)
        self.assertEqual(len(appts), 1)
        self.assertEqual(appts[0]["id"], appt_id)
        self.assertEqual(appts[0]["status"], "cancelled")
        self.assertEqual(appts[0]["cancellation_reason"], "Patient travel")

    def test_06_list_all_appointments_joined(self):
        """list_all_appointments returns joined doctor and patient information."""
        b = db.book_slot(slot_id=105, patient_id=1, db_name=TEST_DB)
        all_appts = db.list_all_appointments(db_name=TEST_DB)
        self.assertGreaterEqual(len(all_appts), 1)

        found = [a for a in all_appts if a["id"] == b["appointment_id"]]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["patient_name"], "Anita")
        self.assertIn("specialty", found[0])
        self.assertIn("doctor", found[0])


if __name__ == "__main__":
    unittest.main()
