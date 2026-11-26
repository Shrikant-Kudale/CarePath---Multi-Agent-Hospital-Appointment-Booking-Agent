import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
"""Automated tests for Hospital Booking Agent.
Runs strictly against isolated test database hospital_agent_test.
Never touches or resets the live hospital_agent database.
"""
import os
os.environ["MONGODB_DB"] = "hospital_agent_test"

import db
import cache
import graph
import llm

def run_tests():
    print("--- 1. Testing DB Init & Reset on Test DB (hospital_agent_test) ---", flush=True)
    db.init_db("hospital_agent_test")
    db.reset("hospital_agent_test")
    stats = db.get_db_stats("hospital_agent_test")
    print("DB Stats:", stats["status"], stats["counts"], flush=True)
    assert stats["status"] == "connected"
    assert stats["counts"]["doctors"] == 9
    assert stats["counts"]["patients"] >= 2

    print("\n--- 2. Testing Caching (Hits/Misses) ---", flush=True)
    docs1 = db.search_doctors("cardiology", db_name="hospital_agent_test")
    docs2 = db.search_doctors("cardiology", db_name="hospital_agent_test")
    search_stats = cache.cache.stats["doctor_search"]
    print("Doctor search cache stats:", search_stats, flush=True)

    tomorrow = db.day_offset(1)
    slots1 = db.get_slots(1, tomorrow, "15:00", db_name="hospital_agent_test")
    slots2 = db.get_slots(1, tomorrow, "15:00", db_name="hospital_agent_test")
    avail_stats = cache.cache.stats["availability"]
    print("Slots cache stats:", avail_stats, flush=True)

    print("\n--- 3. Testing Atomic Booking & Double Booking Prevention ---", flush=True)
    free_slot = slots1[0]
    slot_id = free_slot["id"]
    print(f"Booking slot #{slot_id} ({free_slot['time']}) for patient 1...", flush=True)
    res = db.book_slot(slot_id, 1, db_name="hospital_agent_test")
    print("Booking result:", res, flush=True)
    assert res["ok"] is True
    assert "appointment_id" in res

    # Verify persistence by reading back from appointments collection
    appts = list(db.get_db("hospital_agent_test")["appointments"].find({"id": res["appointment_id"]}))
    assert len(appts) == 1, "Appointment was not found in MongoDB appointments collection!"
    print("Appointment persistence confirmed in MongoDB:", appts[0], flush=True)

    # Attempt to double book the same slot
    res2 = db.book_slot(slot_id, 2, db_name="hospital_agent_test")
    print("Double booking attempt result:", res2, flush=True)
    assert res2["ok"] is False
    assert res2["reason"] == "slot_taken"
    print("Atomic double-booking prevention verified successfully!", flush=True)

    print("\n--- 4. Testing Cache Invalidation ---", flush=True)
    cached_after_book = cache.cache.get_slots(1, tomorrow, "15:00")
    print("Cached after book (should be None due to invalidation):", cached_after_book, flush=True)
    assert cached_after_book is None, "Cache was not invalidated on booking!"

    print("\n--- 5. Testing Evaluation Scenarios (Deterministic / Rules Mode) ---", flush=True)
    llm.CONFIG["use_llm"] = False
    app = graph.build()
    all_passed = True
    for name, text, pid, sim, expect in graph.SCENARIOS:
        db.reset("hospital_agent_test")
        out = graph.run_scenario(app, text, pid, sim, db_name="hospital_agent_test")
        doc = out["bids"][0]["doctor"] if out.get("outcome") == "booked" else None
        ok = out.get("outcome") == expect["outcome"] and doc == expect["doctor"]
        status = "PASS [OK]" if ok else f"FAIL (got {out.get('outcome')}/{doc}, expected {expect['outcome']}/{expect['doctor']})"
        print(f"  * {name:<36}: {status}", flush=True)
        if not ok:
            all_passed = False

    assert all_passed, "One or more evaluation scenarios failed!"
    print("\nSUCCESS: All unit tests and all 8 evaluation scenarios PASSED on hospital_agent_test!", flush=True)

if __name__ == "__main__":
    run_tests()
