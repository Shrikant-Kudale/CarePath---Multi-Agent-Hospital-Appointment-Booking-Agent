# Hospital AI – Multi-Agent Appointment Booking (Vercel edition)

Same 8-agent LangGraph / Contract-Net / FIPA-ACL system, same UI theme and pages, migrated from Streamlit to
**static frontend (`public/`) + Python FastAPI serverless function (`api/index.py`)** on Vercel.

## What changed vs. the Streamlit version
| Before | Now |
|---|---|
| Streamlit UI | `public/index.html` + `style.css` + `app.js` (same colors, pages, dialogs) |
| Ollama (local) | Free routing: **Pollinations → Groq → built-in rules engine** (`core/llm.py`) |
| Chroma + Ollama embeddings + scikit-learn | Pure-Python TF-IDF symptom matcher (`services/memory.py`) |
| In-memory sessions / login limiter | MongoDB-backed with TTL indexes (`auth/session_manager.py`) |
| `st.session_state` (chat, graph state) | `chat_states` collection, server-side (clients cannot tamper with proposals) |
| Local MongoDB | MongoDB Atlas free M0 |

## Environment variables (Vercel → Project Settings → Environment Variables)
| Name | Required | Notes |
|---|---|---|
| `MONGODB_URI` | **Yes** | Atlas M0 connection string. Allow `0.0.0.0/0` in Atlas Network Access (Vercel IPs vary). |
| `MONGODB_DB` | No | default `hospital_agent` |
| `POLLINATIONS_API_KEY` | No | works anonymously; key from enter.pollinations.ai gives better limits |
| `POLLINATIONS_MODEL` | No | default `openai-fast`; set to any model on gen.pollinations.ai |
| `GROQ_API_KEY` | No | free key from console.groq.com |
| `GROQ_MODEL` | No | default `qwen/qwen3-32b` |
| `CACHE_TTL_SLOTS` | No | keep low (5) – serverless instances do not share caches |

With no LLM keys the app still works (rules engine). The LLM is only used for ambiguous intent parsing.

## Deploy
```bash
git init && git add . && git commit -m "Hospital AI on Vercel"
git remote add origin https://github.com/<you>/<repo>.git && git push -u origin main
```
Vercel → **Add New Project** → import the repo → add the env vars → Deploy. No build command needed.

Local dev: `pip install -r requirements.txt && npm i -g vercel && vercel dev`

Demo logins (seeded automatically): `anita@hospital.org` / `Patient123!`, `ravi@hospital.org` / `Patient123!`, `admin@hospital.org` / `Admin123!`.
Change these before any real use.

## Notes
- Evaluation suite uses an isolated DB (`hospital_agent_test`) and needs up to 60 s (Vercel Pro limit config in `vercel.json`; Hobby caps at 10–60 s depending on plan).
- Not HIPAA-certified; academic demo.
