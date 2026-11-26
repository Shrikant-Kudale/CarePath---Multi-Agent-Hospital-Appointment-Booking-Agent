import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
"""Profile optimized execution times for Hospital AI Agent."""
import time
import json
import os
os.environ["MONGODB_DB"] = "hospital_agent_test"

import db
import llm
import graph
import profiler

def test_speed():
    print(f"=== OPTIMIZED PROFILING RUN ===", flush=True)
    print(f"Active Model: {llm.get_model()} | Backend: {llm.backend()}", flush=True)
    db.init_db("hospital_agent_test")
    db.reset("hospital_agent_test")

    app = graph.build()
    user_query = "Book the earliest cardiologist appointment tomorrow after 3 PM"
    print(f"User Query: '{user_query}'", flush=True)

    t0 = time.perf_counter()
    s = app.invoke({
        "user_text": user_query,
        "patient_id": 2,
        "stage": "plan",
        "simulate_conflict": False,
        "window": 60,
        "trace": [],
        "acl": [],
        "agent_sequence": [],
        "db_name": "hospital_agent_test"
    })
    t_plan = time.perf_counter() - t0
    print(f"1. Planning & Recommendation Phase: {t_plan*1000:.2f}ms ({t_plan:.4f}s)", flush=True)
    print(f"   Outcome: {s.get('outcome')}", flush=True)
    if s.get("bids"):
        print(f"   Top Proposal: {s['bids'][0]['doctor']} at {s['bids'][0]['time']}", flush=True)

    t1 = time.perf_counter()
    s_exec = app.invoke(dict(s, stage="execute", db_name="hospital_agent_test"))
    t_exec = time.perf_counter() - t1
    print(f"2. Execution / Booking Phase: {t_exec*1000:.2f}ms ({t_exec:.4f}s)", flush=True)
    print(f"   Booking Outcome: {s_exec.get('outcome')}", flush=True)

    total_time = t_plan + t_exec
    print(f"3. TOTAL REQUEST DURATION: {total_time*1000:.2f}ms ({total_time:.4f}s)", flush=True)

    metrics = s_exec.get("telemetry") or profiler.get_current_profiler().get_metrics()
    print("\n--- DETAILED STAGE TIMINGS ---", flush=True)
    for k, v in metrics.items():
        print(f"  * {k:<25}: {v}", flush=True)

    # Verify correctness
    assert s.get("outcome") == "awaiting_approval"
    assert s_exec.get("outcome") == "booked"
    assert s["bids"][0]["doctor"] == "Dr. Rao"
    appts = list(db.get_db("hospital_agent_test")["appointments"].find({"id": s_exec["appointment"]["appointment_id"]}))
    assert len(appts) == 1, "Appointment not persisted in MongoDB!"
    print("\nCORRECTNESS & PERSISTENCE VERIFIED 100%!", flush=True)

if __name__ == "__main__":
    test_speed()
