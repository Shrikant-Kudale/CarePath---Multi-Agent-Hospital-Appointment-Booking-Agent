import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import graph, db, llm
import sys

print("Python version:", sys.version, flush=True)

llm.CONFIG["use_llm"] = False  # fast deterministic trace first
app = graph.build()
patient_id = 1
query = "Book a pediatrician tomorrow after 3 PM"

print("--- Step 1: Run Planning Stage ---", flush=True)
s = app.invoke({
    "user_text": query,
    "patient_id": patient_id,
    "stage": "plan",
    "simulate_conflict": False,
    "window": 60,
    "trace": [],
    "acl": [],
    "agent_sequence": []
})

print("Outcome after plan:", s.get("outcome"), flush=True)
print("Bids count:", len(s.get("bids", [])), flush=True)
if s.get("bids"):
    print("Top Bid:", s["bids"][0], flush=True)
print("Reply:", s.get("reply"), flush=True)

print("\n--- Step 2: Approve & Book (stage=execute) ---", flush=True)
s_exec = dict(s, stage="execute")
s_out = app.invoke(s_exec)

print("Outcome after execute:", s_out.get("outcome"), flush=True)
print("Appointment in state:", s_out.get("appointment"), flush=True)
print("Reply:", s_out.get("reply"), flush=True)

db_inst = db.get_db()
appts = list(db_inst["appointments"].find({}))
print("\n--- MongoDB Appointments in DB ---", flush=True)
print("Count:", len(appts), flush=True)
for a in appts:
    print("  ->", a, flush=True)

print("\n--- My Appointments Query for Patient 1 ---", flush=True)
my_appts = db.appointments_for(1)
print("Count:", len(my_appts), flush=True)
for a in my_appts:
    print("  ->", a, flush=True)
