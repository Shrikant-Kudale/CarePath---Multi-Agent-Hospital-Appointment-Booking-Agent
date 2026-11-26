"""Profile baseline execution times for Hospital AI Agent with Ollama."""
import time
import json
import os
os.environ["MONGODB_DB"] = "hospital_agent_test"

import db
import llm
import graph
import memory

def profile_run():
    print(f"=== BASELINE PROFILING WITH MODEL: {llm.CONFIG.get('model')} ===", flush=True)
    db.init_db("hospital_agent_test")
    db.reset("hospital_agent_test")
    
    t_start = time.perf_counter()
    app = graph.build()
    t_build = time.perf_counter() - t_start
    print(f"Graph build time: {t_build*1000:.1f}ms", flush=True)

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
    print(f"Planning & Recommendation Phase Duration: {t_plan:.2f}s ({t_plan*1000:.1f}ms)", flush=True)
    print(f"Outcome: {s.get('outcome')}", flush=True)
    if s.get("bids"):
        print(f"Top Proposal: {s['bids'][0]['doctor']} at {s['bids'][0]['time']}", flush=True)

    t1 = time.perf_counter()
    s_exec = app.invoke(dict(s, stage="execute", db_name="hospital_agent_test"))
    t_exec = time.perf_counter() - t1
    print(f"Execution / Booking Phase Duration: {t_exec:.2f}s ({t_exec*1000:.1f}ms)", flush=True)
    print(f"Booking Outcome: {s_exec.get('outcome')}", flush=True)
    total_time = t_plan + t_exec
    print(f"TOTAL REQUEST DURATION: {total_time:.2f}s", flush=True)

if __name__ == "__main__":
    profile_run()
