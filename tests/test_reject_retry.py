import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
"""Automated tests for Reject & Explore Alternatives workflow.
Runs strictly against isolated test database hospital_agent_test.
Never touches or resets the live hospital_agent database.
"""
import os
os.environ["MONGODB_DB"] = "hospital_agent_test"

import db
import graph
import llm
from agents.protocol import standardize_proposal, Proposal


def test_proposal_standardization():
    print("--- 1. Testing Proposal Standardization & Schema ---", flush=True)
    raw_bid = {
        "doctor_id": 1,
        "doctor": "Dr. Rao",
        "slot_id": 101,
        "time": "15:30",
        "day": "2026-11-22"
    }
    std = standardize_proposal(raw_bid, specialty="cardiology")
    assert "why" in std and len(std["why"]) > 0, "why field missing!"
    assert std["doctor_name"] == "Dr. Rao"
    assert std["doctor"] == "Dr. Rao"
    assert std["specialty"] == "cardiology"
    assert std["slot_id"] == 101
    assert std["time"] == "15:30"
    assert std["day"] == "2026-11-22"
    assert "score" in std
    assert "mem" in std
    assert std["minutes"] == 15 * 60 + 30
    print("  Proposal standardization: PASS [OK]", flush=True)


def test_reject_and_explore_alternatives():
    print("\n--- 2. Testing Reject & Explore Alternatives Workflow ---", flush=True)
    llm.CONFIG["use_llm"] = False
    db.init_db("hospital_agent_test")
    db.reset("hospital_agent_test")

    app = graph.build()

    # Step 1: Initial request for patient 2
    # "Book the earliest cardiologist appointment tomorrow after 3 PM"
    initial_state = app.invoke({
        "user_text": "Book the earliest cardiologist appointment tomorrow after 3 PM",
        "patient_id": 2,
        "stage": "plan",
        "simulate_conflict": False,
        "window": 60,
        "trace": [],
        "acl": [],
        "agent_sequence": [],
        "db_name": "hospital_agent_test"
    })

    assert initial_state["outcome"] == "awaiting_approval"
    assert len(initial_state["bids"]) > 1, f"Expected multiple bids, got {len(initial_state['bids'])}"

    prop1 = initial_state["bids"][0]
    print(f"  Initial Proposal 1: {prop1['doctor']} at {prop1['time']} | Why: '{prop1['why']}'", flush=True)
    assert prop1["doctor"] == "Dr. Rao"
    assert "why" in prop1 and len(prop1["why"]) > 0

    # Verify no appointment is booked yet in MongoDB
    test_db = db.get_db("hospital_agent_test")
    appts_count_before = test_db["appointments"].count_documents({})
    assert appts_count_before == 0, "No appointment should be booked before human approval!"

    # Step 2: Patient clicks 'Reject & Explore Alternatives'
    rejected_state = graph.reject(initial_state)

    # Verify rejected slot was NOT booked
    appts_count_after_reject = test_db["appointments"].count_documents({})
    assert appts_count_after_reject == 0, "Rejected slot was mistakenly booked!"

    # Verify feedback was stored in MongoDB memory
    fb = list(test_db["feedback"].find({"patient_id": 2, "doctor_id": prop1["doctor_id"]}))
    assert len(fb) > 0, "Rejection feedback was not recorded in MongoDB feedback collection!"
    assert fb[-1]["event"] == "rejected", f"Expected event 'rejected', got {fb[-1].get('event')}"
    print(f"  Rejection feedback recorded in MongoDB: {fb[-1]}", flush=True)

    # Step 3: Verify Proposal 2 is offered with valid 'why' (NO KeyError!)
    assert rejected_state["outcome"] == "awaiting_approval"
    assert len(rejected_state["bids"]) >= 1
    prop2 = rejected_state["bids"][0]
    print(f"  Alternative Proposal 2: {prop2['doctor']} at {prop2['time']} | Why: '{prop2['why']}'", flush=True)
    assert prop2["doctor"] == "Dr. Khan"
    assert "why" in prop2 and len(prop2["why"]) > 0
    assert "after rejected proposal from Dr. Rao" in prop2["why"] or "Next" in prop2["why"]

    # Step 4: Patient approves and books Proposal 2
    booked_state = app.invoke(dict(rejected_state, stage="execute", db_name="hospital_agent_test"))
    assert booked_state["outcome"] == "booked"
    appt_id = booked_state["appointment"]["appointment_id"]

    # Verify Proposal 2 is persisted in MongoDB appointments collection
    persisted = list(test_db["appointments"].find({"id": appt_id}))
    assert len(persisted) == 1, "Booked alternative was not found in MongoDB!"
    assert persisted[0]["doctor_id"] == prop2["doctor_id"]
    print(f"  Confirmed alternative booking persisted in MongoDB: Ref #{appt_id} with Dr. Khan", flush=True)


def test_consecutive_rejections_to_waitlist():
    print("\n--- 3. Testing Consecutive Rejections Exhausting All Options -> Waitlist ---", flush=True)
    db.reset("hospital_agent_test")
    app = graph.build()

    state = app.invoke({
        "user_text": "Book the earliest cardiologist appointment tomorrow after 3 PM",
        "patient_id": 2,
        "stage": "plan",
        "simulate_conflict": False,
        "window": 60,
        "trace": [],
        "acl": [],
        "agent_sequence": [],
        "db_name": "hospital_agent_test"
    })

    total_proposals = len(state["bids"])
    print(f"  Starting with {total_proposals} proposals.", flush=True)

    cycle_count = 0
    while state.get("outcome") == "awaiting_approval" and state.get("bids"):
        cur_prop = state["bids"][0]
        # Verify why exists on every single cycle
        assert "why" in cur_prop and len(cur_prop["why"]) > 0, f"Missing why in proposal: {cur_prop}"
        print(f"  Cycle {cycle_count + 1}: Proposing {cur_prop['doctor']} at {cur_prop['time']} -> Rejecting...", flush=True)
        state = graph.reject(state)
        cycle_count += 1
        if state.get("stage") == "waitlist":
            # Invoke waitlist node
            state = app.invoke(dict(state, db_name="hospital_agent_test"))
            break

    assert state.get("outcome") == "waitlisted", f"Expected waitlisted outcome, got {state.get('outcome')}"
    print(f"  All proposals rejected. Final State: outcome='{state.get('outcome')}'", flush=True)
    print(f"  Assistant reply: {state.get('reply')}", flush=True)

    # Verify waitlist record in MongoDB
    test_db = db.get_db("hospital_agent_test")
    wl = list(test_db["waitlist"].find({"patient_id": 2, "specialty": "cardiology"}))
    assert len(wl) >= 1, "Patient was not added to waitlist collection in MongoDB!"
    print(f"  Waitlist persistence verified in MongoDB: {wl[-1]}", flush=True)


if __name__ == "__main__":
    test_proposal_standardization()
    test_reject_and_explore_alternatives()
    test_consecutive_rejections_to_waitlist()
    print("\nALL REJECT & RETRY WORKFLOW TESTS PASSED SUCCESSFULLY! [100% OK]", flush=True)
