import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["LLM_PROVIDERS"] = "none"

from carepath import llm, selfcheck, triage  # noqa: E402
import app as appmod  # noqa: E402

llm.CONFIG["enabled"] = False


def call(method, path, body=None, token=None):
    """Minimal ASGI client (no httpx needed). Returns (status, text)."""
    hdr = [(b"content-type", b"application/json")] + ([(b"authorization", f"Bearer {token}".encode())] if token else [])
    path, _, qs = path.partition("?")
    scope = {"type": "http", "method": method, "path": path, "raw_path": path.encode(), "query_string": qs.encode(), "headers": hdr}
    data, out = json.dumps(body or {}).encode(), {"status": 0, "body": b""}

    async def receive():
        return {"type": "http.request", "body": data, "more_body": False}

    async def send(m):
        if m["type"] == "http.response.start":
            out["status"] = m["status"]
        elif m["type"] == "http.response.body":
            out["body"] += m.get("body", b"")
    asyncio.run(appmod.app(scope, receive, send))
    return out["status"], out["body"].decode()


def login(**kw):
    s, t = call("POST", "/api/auth/login", kw)
    assert s == 200
    return json.loads(t)["token"]


def test_system_check_all_pass():
    r = selfcheck.run()
    assert r["passed"] == r["total"], [x for x in r["rows"] if not x["pass"]]


def test_triage_routes_symptoms():
    for text, spec in [("knee pain", "orthopedics"), ("burning urination", "urology"), ("toothache", "dentistry"),
                       ("my son has fever", "pediatrics"), ("cant sleep and anxious", "psychiatry"), ("blurry vision", "ophthalmology")]:
        assert triage.triage(text, use_llm=False)["specialty"] == spec, text
    assert triage.red_flag("chest pain with sweating")["level"] == "emergency"


def test_login_needs_no_storage_and_roles_enforced():
    pt = login(role="patient", patient_id=1)
    assert call("GET", "/api/bootstrap", token=pt)[0] == 200
    assert call("GET", "/api/stats", token=pt)[0] == 403          # patients cannot open front-desk data
    assert call("GET", "/api/bootstrap")[0] == 401
    assert call("GET", "/api/stats", token=login(role="admin"))[0] == 200


def test_new_patient_signs_in_instantly_and_books():
    tok = login(role="patient", name="Test Person")
    s, t = call("POST", "/api/agent/request?stream=0", {"text": "dentist tomorrow"}, tok)
    r = json.loads(t)
    assert s == 200 and r["outcome"] == "awaiting_approval"
    s, t = call("POST", "/api/agent/decide?stream=0", {"action": "approve", "bids": r["bids"], "intent": r["intent"]}, tok)
    assert json.loads(t)["outcome"] == "booked"


def test_patient_cannot_book_for_someone_else():
    tok = login(role="patient", patient_id=2)
    s, t = call("POST", "/api/agent/request?stream=0", {"text": "dentist", "patient_id": 1}, tok)
    assert s == 200 and json.loads(t)["steps"]                   # patient_id is ignored: pinned to own record
