import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
"""End-to-end verification for appointment booking persistence.
Runs exclusively on isolated test database: hospital_agent_test.
Guarantees zero writes or deletes to live hospital_agent database.
"""
import os
import sys

# Isolate to test database
os.environ["MONGODB_DB"] = "hospital_agent_test"

import db
import graph
import llm

TEST_DB = "hospital_agent_test"

def run_end_to_end_test():
    print("=" * 60, flush=True)
    print("TASK 8: END-TO-END BOOKING PERSISTENCE TEST", flush=True)
    print(f"Target Database: {TEST_DB} (Isolated from live DB)", flush=True)
    print("=" * 60, flush=True)

    # 0. Setup fresh test database
    db.init_db(TEST_DB)
    db.reset(TEST_DB)
    test_db = db.get_db(TEST_DB)

    # 1. Register or select demo patient (Anita #1)
    patient = db.get_patient(1, db_name=TEST_DB)
    print(f"Step 1: Selected Patient: {patient['name']} (ID #{patient['id']})", flush=True)
    assert patient["id"] == 1
    assert patient["name"] == "Anita"

    # 2. Find an available pediatrician slot
    tomorrow = db.day_offset(1)
    pedia_docs = db.search_doctors("pediatrics", db_name=TEST_DB)
    assert len(pedia_docs) > 0, "No pediatrician found!"
    doc_kulkarni = pedia_docs[0]
    print(f"Step 2: Found Pediatrician: {doc_kulkarni['name']} (ID #{doc_kulkarni['id']})", flush=True)

    slots = db.get_slots(doc_kulkarni["id"], tomorrow, "09:00", db_name=TEST_DB)
    if not slots:
        slots = db.get_slots(doc_kulkarni["id"], db.day_offset(2), "10:00", db_name=TEST_DB)
    assert len(slots) > 0, "No free slots for pediatrician!"
    target_slot = slots[0]
    slot_id = target_slot["id"]
    print(f"        Available Slot: ID #{slot_id} on {target_slot['day']} at {target_slot['time']}", flush=True)

    # 3. Book that slot using atomic booking in db.py
    print(f"Step 3: Booking slot #{slot_id} for Patient #1...", flush=True)
    book_res = db.book_slot(slot_id, 1, db_name=TEST_DB)
    print("        Booking result:", book_res, flush=True)
    assert book_res["ok"] is True, f"Booking failed: {book_res}"
    appt_id = book_res["appointment_id"]
    assert appt_id > 0

    # 4. Verify MongoDB appointments collection contains exactly one matching appointment
    print(f"Step 4: Querying MongoDB collection 'appointments' in {TEST_DB}...", flush=True)
    matching_appts = list(test_db["appointments"].find({"id": appt_id}))
    assert len(matching_appts) == 1, f"Expected 1 matching appointment, got {len(matching_appts)}"
    doc = matching_appts[0]
    print(f"        Persisted appointment doc: {doc}", flush=True)
    assert doc["patient_id"] == 1
    assert doc["doctor_id"] == doc_kulkarni["id"]
    assert doc["slot_id"] == slot_id
    assert doc["day"] == target_slot["day"]
    assert doc["time"] == target_slot["time"]
    assert doc["status"] == "confirmed"

    # 5. Verify the selected slot is marked booked=1 in MongoDB
    print("Step 5: Verifying slot status in MongoDB 'slots' collection...", flush=True)
    slot_in_db = test_db["slots"].find_one({"id": slot_id})
    assert slot_in_db["booked"] == 1, f"Slot {slot_id} was not marked booked! status={slot_in_db}"
    print(f"        Slot #{slot_id} confirmed booked=1.", flush=True)

    # 6. Verify My Appointments query returns that appointment
    print("Step 6: Calling db.appointments_for(1)...", flush=True)
    my_appts = db.appointments_for(1, db_name=TEST_DB)
    print(f"        My Appointments count: {len(my_appts)}", flush=True)
    assert len(my_appts) >= 1
    found = any(a["id"] == appt_id and a["doctor"] == doc_kulkarni["name"] for a in my_appts)
    assert found, f"Appointment #{appt_id} not returned by appointments_for! Got: {my_appts}"
    print(f"        Verified returned appointment: {my_appts[0]}", flush=True)

    # 7. Simulate restart or reload of the application
    print("Step 7: Simulating application restart / db.init_db() re-execution...", flush=True)
    db.init_db(TEST_DB)  # App startup hook

    # 8. Verify the appointment still exists after application restart
    print("Step 8: Verifying appointment persistence after init_db...", flush=True)
    appts_after_restart = list(test_db["appointments"].find({"id": appt_id}))
    assert len(appts_after_restart) == 1, "Appointment disappeared after init_db!"
    print("        Appointment safely persisted across application restarts.", flush=True)

    # 9. Attempt to book the same slot again
    print(f"Step 9: Attempting to double-book slot #{slot_id} for Patient #2...", flush=True)
    double_book_res = db.book_slot(slot_id, 2, db_name=TEST_DB)
    print("        Double-booking response:", double_book_res, flush=True)

    # 10. Verify double booking is rejected
    assert double_book_res["ok"] is False, "Double-booking was allowed!"
    assert double_book_res["reason"] == "slot_taken"
    print("Step 10: Verified double-booking was strictly rejected with 'slot_taken'.", flush=True)

    # 11. Verify neither navigation nor initialization deletes the appointment
    print("Step 11: Testing simulated page navigation queries...", flush=True)
    # Simulate user navigating to Dashboard, Settings, Book Appointment, My Appointments
    _ = db.list_patients(db_name=TEST_DB)
    _ = db.get_db_stats(db_name=TEST_DB)
    nav_appts = db.appointments_for(1, db_name=TEST_DB)
    assert len(nav_appts) >= 1
    print("         Verified appointment remains intact across simulated navigation.", flush=True)

    # 12. Also test exact scenario: "Book the earliest cardiologist appointment tomorrow after 3 PM"
    print("\n--- Testing Exact Cardiologist Request Flow ---", flush=True)
    llm.CONFIG["use_llm"] = False
    app = graph.build()
    cardio_query = "Book the earliest cardiologist appointment tomorrow after 3 PM"
    s_cardio = graph.run_scenario(app, cardio_query, 1, sim=False, db_name=TEST_DB)
    print("Cardio scenario outcome:", s_cardio.get("outcome"), flush=True)
    assert s_cardio.get("outcome") == "booked"
    cardio_appt = s_cardio.get("appointment")
    print("Cardio booked appointment:", cardio_appt, flush=True)
    assert cardio_appt["ok"] is True

    # Check persistence of cardio appointment
    cardio_db_check = test_db["appointments"].find_one({"id": cardio_appt["appointment_id"]})
    assert cardio_db_check is not None
    assert cardio_db_check["status"] == "confirmed"
    print(f"Cardio appointment #{cardio_appt['appointment_id']} verified in MongoDB!", flush=True)

    total_appts_in_test_db = test_db["appointments"].count_documents({})
    print(f"\nFinal Verified Appointments in {TEST_DB}: {total_appts_in_test_db}", flush=True)
    print("=" * 60, flush=True)
    print("ALL 11 END-TO-END VERIFICATION CHECKS PASSED SUCCESSFULLY!", flush=True)
    print("=" * 60, flush=True)

if __name__ == "__main__":
    run_end_to_end_test()
