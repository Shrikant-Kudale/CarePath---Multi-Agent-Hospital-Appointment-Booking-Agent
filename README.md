# CarePath

Multi-agent hospital appointment booking, rebuilt as a fast, database-free demo for front-desk and patient use.

## Run it
```bash
pip install -r requirements.txt
python app.py            # http://127.0.0.1:8000
python -m pytest tests   # needs requirements-dev.txt
```
Sign in with one click: **Anita Sharma** (returning patient), **Ravi Kumar** (patient), **Front desk** (administrator), or register any new name. Nothing is stored or checked anywhere: the session is a signed token held by the browser.

## What changed from the MongoDB version
| Before | Now |
|---|---|
| MongoDB on every request, seeding on cold start, login wrote to the database | In-memory store seeded in ~20 ms; sign-in is stateless (2 ms) |
| LangGraph + FastAPI + PyMongo + cachetools | Plain Python generator pipeline on Starlette (2 dependencies) |
| All agents listed, then the used ones highlighted | Agents appear one by one as they run, with a progress bar, then collapse to a summary |
| 9 doctors, 6 specialties, 14 symptom groups | 30 doctors, 15 specialties, ~450 symptom phrases + red-flag safety rules |
| Chat only | Booking assistant plus front-desk tools (below) |

## The 8 agents (unchanged roles)
IntentAgent, DoctorSearchAgent, AvailabilityAgent (now genuinely in the pipeline), DoctorAgent (one per doctor, Contract Net bids over FIPA-ACL), ManagerAgent (ranking with patient memory), BookingAgent (atomic, read-back verified), RetryAgent (conflict recovery, waitlist), NotificationAgent.

## Features
**Patients:** natural-language booking (weekdays, dates, morning/evening, "Dr. Rao", "female dermatologist", "Tamil speaking"), symptom guide with emergency warnings, doctor directory with live slots, reschedule, cancel, add to calendar (.ics), printable slip, waitlist, "book again", learned doctor preference.
**Front desk:** live queue with check-in, start, complete and no-show; schedule board for every doctor; walk-in registration; patient records and notes; waitlist that auto-books freed slots; analytics; agent trace with FIPA-ACL messages; built-in 15-scenario system check; demo switch to simulate a slot conflict.

## Free AI keys (all optional)
The rule engine handles almost everything. AI is only asked when symptoms are ambiguous, tried in order and skipped for 60 s after a failure. Set any of `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY` (see `.env.example`). Pollinations works with no key. Note that this is **Groq** (gsk_ keys), not xAI Grok.

## Deploy
Vercel: import the repo, deploy (entry `api/index.py`). Data is in memory and resets on cold start, which suits a demo; patients are recreated from their token. For a long-running host (Render, Railway, Fly) run `python app.py`.
