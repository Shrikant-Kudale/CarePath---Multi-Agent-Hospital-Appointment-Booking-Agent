<div align="center">

# 🩺 CarePath - Multi Agent Hospital Appointment Booking Agent

### Multi-agent hospital appointment booking system

*"Book the earliest cardiologist appointment tomorrow after 3 PM."*

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?logo=langchain&logoColor=white)
![MongoDB](https://img.shields.io/badge/MongoDB_Atlas-47A248?logo=mongodb&logoColor=white)
![Pandas](https://img.shields.io/badge/Pandas-150458?logo=pandas&logoColor=white)
![Vercel](https://img.shields.io/badge/Vercel-000000?logo=vercel&logoColor=white)
![Groq](https://img.shields.io/badge/Groq-F55036)
![Qwen3](https://img.shields.io/badge/Qwen3-6B4FBB)
![Pollinations](https://img.shields.io/badge/Pollinations-8A2BE2)
![Kaggle](https://img.shields.io/badge/Kaggle-Walmart_421K-20BEFF?logo=kaggle&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?logo=javascript&logoColor=black)
![HTML5](https://img.shields.io/badge/HTML5-E34F26?logo=html5&logoColor=white)
![CSS3](https://img.shields.io/badge/CSS3-1572B6?logo=css3&logoColor=white)
![RBAC](https://img.shields.io/badge/Demo_sign--in_+_RBAC-2C5282)

**8 autonomous agents · Contract Net Protocol · FIPA-ACL · Atomic booking · 421K-record demand analytics**

</div>

---

## 📑 Contents
[Overview](#-overview) · [Highlights](#-highlights) · [Tech Stack](#-tech-stack) · [Architecture](#-system-architecture) · [Flow](#-flow-diagram) · [Agents](#-the-8-agents) · [Contract Net](#-contract-net-protocol-and-fipa-acl) · [Memory](#-memory-and-feedback-learning) · [Dataset](#-dataset-walmart-421k) · [Data Pipeline](#-data-pipeline) · [Security](#-security) · [Structure](#-project-structure) · [Deploy](#-setup-and-deployment) · [Use Cases](#-use-cases) · [Results](#-results-and-evaluation) · [Roadmap](#-roadmap)

---

## 🎯 Overview

Scheduling a medical appointment means balancing specialty matching, doctor calendars, patient history, personal preferences and real-time slot conflicts. Healthcare operations also depend on understanding demand patterns at scale.

**CarePath** brings both together. It was developed and tested on the **Walmart 421K retail demand dataset (421,570 records)** and combines:

- a team of **8 cooperating AI agents** that book appointments from plain English, and
- a **demand analytics layer** that analyzes and forecasts demand across all 421K records.

When a patient types a request, the agents:

1. understand it and deflect medical-advice questions,
2. route symptoms to the right specialty,
3. let every matching doctor **bid** for the patient through the **Contract Net Protocol**,
4. rank the bids using the patient's memory and feedback history,
5. ask the patient to **approve or reject** every proposal,
6. reserve the slot **atomically**, so a slot can never be double-booked,
7. recover automatically from conflicts, and
8. send the confirmation.

Dates, filtering, ranking and booking run as deterministic Python. The language model handles language only, which keeps the system fast and dependable.

---

## ✨ Highlights

| | Feature | Description |
|---|---|---|
| 🗣️ | Natural-language booking | "Earliest cardiologist tomorrow after 3 PM" just works |
| 🛡️ | Safety guardrail | Diagnosis and medical-advice requests are redirected to a clinician |
| 🔎 | Symptom routing | "Chest pain" goes to Cardiology through semantic retrieval |
| 🤝 | Doctor auction | Every doctor agent bids; the manager awards the best slot |
| 🧠 | Patient memory | Preferred doctor and accept/reject history personalize ranking |
| 👤 | Human-in-the-loop | The patient approves every booking |
| 🔒 | Atomic booking | MongoDB `find_one_and_update` plus read-back verification |
| 🔁 | Smart recovery | Slot taken? The next best bid is offered. None left? Waitlist |
| 📈 | Demand analytics | **421,570-record Walmart dataset** analyzed, forecast and served instantly |
| 🔐 | Access control | One-click demo sign-in with signed tokens, Patient and Admin roles |
| 🛠️ | Admin console | Directory, appointments, agent telemetry, analytics, evaluation suite |

---

## 🧰 Tech Stack

| Layer | Technology |
|---|---|
| Frontend | HTML5, CSS3, JavaScript |
| Backend | Python, FastAPI on Vercel serverless |
| Agent orchestration | LangGraph |
| Multi-agent protocol | Contract Net Protocol, FIPA-ACL |
| Database | MongoDB Atlas (PyMongo) |
| Language models | Qwen3 via Groq, Pollinations |
| Retrieval | TF-IDF with cosine similarity |
| Analytics | **Pandas on the Walmart 421K dataset**, seasonal forecasting |
| Caching | TTL caches (`cachetools`) |
| Security | Stateless signed demo sign-in, role-based access (Patient / Admin) |
| Hosting | Vercel |

---

## 🏗️ System Architecture

<p align="center"><a href="docs/diagrams/architecture.png"><img src="docs/diagrams/architecture.png" alt="System architecture" width="100%"></a></p>
<p align="center"><sub>Click the image to open it full size.</sub></p>

<details><summary>Mermaid source</summary>

```mermaid
flowchart TB
    UI["🖥️ Browser<br/>Patient portal · Admin console"]
    subgraph V["☁️ Vercel · FastAPI serverless"]
        direction TB
        API["REST API<br/>demo sign-in + roles"]
        subgraph G["🧩 LangGraph multi-agent pipeline"]
            direction TB
            A1["IntentAgent"] --> A2["DoctorSearchAgent"] --> A3["AvailabilityAgent"] --> A4["ManagerAgent"]
            A4 <--> A5["DoctorAgents"]
            A4 --> A6["BookingAgent"]
            A6 --> A7["RetryAgent"]
            A6 --> A8["NotificationAgent"]
        end
        SVC["Memory + feedback · TF-IDF retrieval<br/>TTL cache · LLM gateway"]
        API --> G --> SVC
    end
    DB[("🗄️ MongoDB Atlas<br/>doctors · slots · appointments<br/>patients · memory · feedback<br/>chat state · settings")]
    LLM["🧠 Language models<br/>Pollinations → Groq (Qwen3)<br/>→ rules fallback"]
    DS["📦 Walmart 421K analytics<br/>offline Pandas → JSON"]
    UI <-->|"HTTPS / JSON"| API
    G <--> DB
    SVC --> LLM
    DS -.-> API
```

</details>

**Design principles**
- **Stateless compute, durable state:** sessions, chat state and settings live in MongoDB, so any serverless instance can serve any request.
- **Server-side proposals:** the browser never holds a proposal, so a slot cannot be tampered with before booking.
- **Deterministic core:** the model interprets language; Python makes the scheduling decisions.
- **Precompute heavy analytics:** the 421K records are processed once, so every dashboard view is instant.

---

## 🔄 Flow Diagram

### End-to-end booking

<p align="center"><a href="docs/diagrams/booking-flow.png"><img src="docs/diagrams/booking-flow.png" alt="End-to-end booking flow" width="100%"></a></p>
<p align="center"><sub>Click the image to open it full size.</sub></p>

<details><summary>Mermaid source</summary>

```mermaid
flowchart TD
    S([👤 Patient message]) --> G{"🛡️ Medical advice?"}
    G -- Yes --> R1["Redirect to a clinician"] --> E1([End])
    G -- No --> I["🧠 IntentAgent<br/>specialty · day · time · symptoms"]
    I --> SP{"Specialty known?"}
    SP -- "No, symptoms given" --> D["🔎 DoctorSearchAgent<br/>symptoms to specialty"]
    SP -- Yes --> GAP
    D --> GAP{"Missing info?"}
    GAP -- Yes --> Q["Ask the patient"] --> E2([Await reply])
    GAP -- No --> P["📋 Planner"]
    P --> AV["📅 AvailabilityAgent"]
    AV --> CFP["📣 ManagerAgent: call for proposals"]
    CFP --> BIDS["🩺 DoctorAgents: propose / refuse"]
    BIDS --> RANK["⚖️ Rank: time + memory + feedback"]
    RANK --> ANY{"Any bids?"}
    ANY -- "Try next day (max +2)" --> P
    ANY -- "None in range" --> W["📝 Waitlist"]
    ANY -- Yes --> H{"👤 Patient decision"}
    H -- Reject --> FB["Record feedback"] --> NX["🔁 RetryAgent: next best bid"] --> H
    H -- Approve --> BK["🔒 BookingAgent: atomic reservation"]
    BK --> OK{"Slot secured?"}
    OK -- Yes --> N["📲 NotificationAgent"]
    OK -- Conflict --> RT{"Retries left?"}
    RT -- Yes --> NX2["🔁 RetryAgent: award next bidder"] --> BK
    RT -- No --> W
    W --> N --> DONE([✅ Done])
```

</details>

### Contract Net message sequence

<p align="center"><a href="docs/diagrams/contract-net-sequence.png"><img src="docs/diagrams/contract-net-sequence.png" alt="Contract Net message sequence" width="100%"></a></p>
<p align="center"><sub>Click the image to open it full size.</sub></p>

<details><summary>Mermaid source</summary>

```mermaid
sequenceDiagram
    participant P as 👤<br/>Patient
    participant I as Intent<br/>Agent
    participant M as Manager<br/>Agent
    participant D1 as Doctor<br/>Agent 1
    participant D2 as Doctor<br/>Agent 2
    participant B as Booking<br/>Agent
    participant DB as Mongo<br/>DB
    participant N as Notify<br/>Agent

    P->>I: "Earliest cardiologist<br/>tomorrow after 3 PM"
    I->>M: intent (cardiology,<br/>tomorrow, 15:00)
    M->>D1: cfp
    M->>D2: cfp
    D1-->>M: propose (15:30)
    D2-->>M: refuse
    M->>M: score bids
    M-->>P: Proposal: Dr. X at 15:30
    P->>B: Approve
    B->>DB: atomic update<br/>(free to booked)
    DB-->>B: locked
    B->>DB: read-back verification
    B-->>M: accept-proposal
    M-->>D2: reject-proposal
    B->>N: confirmation
    N-->>P: SMS to masked number
```

</details>

---

## 🤖 The 8 Agents

| # | Agent | Role | What it does |
|---|---|---|---|
| 1 | **IntentAgent** | Understanding and safety | Applies the medical-advice guardrail, extracts specialty, day, time and symptoms, and identifies missing details such as the phone number. |
| 2 | **DoctorSearchAgent** | Specialty routing | Maps symptoms to a specialty using TF-IDF retrieval and queries the doctor directory. |
| 3 | **AvailabilityAgent** | Calendar filtering | Finds free slots for the requested day and time window, backed by a TTL cache. |
| 4 | **DoctorAgent** | One per doctor | An autonomous bidder that owns a doctor's calendar and answers each call for proposals with its earliest slot or a refusal. |
| 5 | **ManagerAgent** | Auctioneer | Runs the Contract Net auction, scores bids on time urgency, patient memory and feedback, and sends accept or reject messages. |
| 6 | **BookingAgent** | Atomic reservation | Reserves the slot with an atomic MongoDB update, verifies it by reading it back, and rolls back on failure. |
| 7 | **RetryAgent** | Conflict recovery | Offers the next best proposal after a rejection or a slot conflict (up to 3 retries) and falls back to the waitlist. |
| 8 | **NotificationAgent** | Communication | Composes confirmation and waitlist messages and sends them to a masked phone number. |

**Orchestration:** a planner chooses between `contract_net`, `propose` and `give_up`. Every action is validated in code: the specialty is fixed by the intent, the time never moves earlier than requested, and the day can shift at most two days later. Any change is disclosed and needs the patient's approval.

**In the app:** every booking request now shows a live **"What the agents did for this request"** panel (which of the 8 agents took part, in order, with a plain-English reason for each step and the doctor bids). A **Meet the Agents** page explains all 8 agents, the request flow and the Contract Net auction. Admins also get a **Database** page that browses the MongoDB collections read-only, plus an **Open MongoDB Atlas** button.

**Explainability:** each proposal shows a "why this slot" reason, and the admin **Agent Activity** console shows the agent sequence, trace logs, bids, FIPA-ACL messages and stage-by-stage latency.

---

## 📨 Contract Net Protocol and FIPA-ACL

| Step | Performative | From → To | Meaning |
|---|---|---|---|
| 1 | `cfp` | Manager → Doctors | "Who can see a cardiology patient tomorrow after 15:00?" |
| 2 | `propose` | Doctor → Manager | Offers a specific slot |
| 2 | `refuse` | Doctor → Manager | No availability |
| 3 | `accept-proposal` | Manager → Winner | Slot awarded |
| 3 | `reject-proposal` | Manager → Others | Not selected |

If the winning slot is taken at booking time, it is awarded to the next bidder automatically.

---

## 🧠 Memory and Feedback Learning

- **Long-term memory** in MongoDB stores preferred doctor and history across sessions.
- **Feedback adaptation** updates a per-doctor score after every approve or reject:

```
doctor score = +2 if preferred doctor
             + 1 per past acceptance (max 3)
             - 2 per past rejection
```

The same request produces different doctors for a returning patient and a new one, and rejecting a proposal lowers that doctor's rank next time.

---

## 📦 Dataset: Walmart 421K

CarePath was developed and tested on the **Walmart Store Sales Forecasting dataset (Kaggle)**.

| Property | Value |
|---|---|
| Source | Kaggle, Walmart retail demand forecasting |
| Records | **421,570** weekly store-department observations |
| Fields | Store, Department, Date, Weekly Sales, Holiday flag |
| Coverage | [45] stores · [81] departments · [2010-02-05 to 2012-10-26] |
| Used for | Demand analysis, holiday-impact analysis and 12-week forecasting |

**What it delivers:** total sales, top stores and departments, holiday-week uplift ([X]%), a 12-week demand forecast, and forecast accuracy from a backtest (MAPE [Y]%).

### Supporting operational data (MongoDB)

| Collection | Contents |
|---|---|
| `doctors` | 9 specialists across Cardiology, Neurology, Dermatology, Orthopedics, General Medicine and Pediatrics |
| `slots` | 486 appointment slots refreshed daily, so "tomorrow" always has availability |
| `patients`, `users` | Patient profiles and role-based accounts with hashed credentials |
| `memory`, `feedback` | Preferred doctor and accept/reject history |
| `appointments`, `waitlist`, `notifications` | Booking lifecycle records |
| `sessions`, `chat_states` | Secure session and conversation state |

**Symptom knowledge base:** 14 symptom phrase groups mapped to 6 specialties and used for retrieval.

---

## 🔬 Data Pipeline

All 421,570 records are processed **once**, so the dashboard never re-scans them per request.

<p align="center"><a href="docs/diagrams/data-pipeline.png"><img src="docs/diagrams/data-pipeline.png" alt="Data pipeline" width="100%"></a></p>
<p align="center"><sub>Click the image to open it full size.</sub></p>

<details><summary>Mermaid source</summary>

```mermaid
flowchart TB
    K[("📦 Kaggle<br/>Walmart 421,570 records")] --> L["Load with Pandas"]
    L --> AG["Aggregate<br/>by week · store · department"]
    AG --> HO["Holiday-week analysis"]
    AG --> FC["Seasonal forecast<br/>12 weeks ahead"]
    FC --> BT["Backtest<br/>MAPE accuracy"]
    HO --> OUT[("analytics.json")]
    FC --> OUT
    BT --> OUT
    OUT --> API["/api/analytics"]
    API --> DASH["📈 Demand Analytics page<br/>KPIs · Trend + forecast<br/>Top stores · Top departments"]
```

</details>

| Stage | What happens |
|---|---|
| Load | Reads the full 421,570-row CSV |
| Aggregate | Weekly totals, top 10 stores, top 10 departments |
| Holiday analysis | Compares holiday weeks against normal weeks |
| Forecast | Same week last year × yearly growth trend, projected 12 weeks ahead |
| Backtest | Holds out the last 12 weeks to measure forecast error |
| Serve | Compact JSON delivered instantly by the API to the admin dashboard |

---

## 🔐 Security

This is a **demo build**, so sign-in is one click and **no passwords or accounts are stored**.

- The sign-in screen offers Anita (#1), Ravi (#2), the Administrator, or a new patient name. Nothing else is asked for.
- The server returns a short-lived **signed token** (HMAC-SHA256) that the browser keeps for the tab. Nothing about the session is stored in MongoDB.
- Role-based access control (Patient and Admin) is still enforced on the server: patients are pinned to their own record, and only the Administrator can see all patients or change settings.
- Set `SESSION_SECRET` in production-like deployments so tokens cannot be forged.
- Masked phone numbers and a built-in medical-advice guardrail.

---

## 📁 Project Structure

```
carepath/
├── app.py                        # FastAPI backend (all /api routes) - the Vercel entry point
├── api/index.py                  # tiny shim that re-exports app.py
├── public/                       # Frontend: index.html, style.css, app.js, assets/
├── agents/                       # The 8 agents + FIPA-ACL protocol
├── core/                         # LangGraph pipeline + LLM gateway
├── services/                     # Memory, retrieval and planner
├── auth/                         # Authentication, RBAC, sessions
├── database/db.py                # MongoDB layer and atomic booking
├── performance/                  # TTL cache and latency profiler
├── scripts/build_analytics.py    # Walmart 421K aggregation + forecast
├── data/analytics.json           # Precomputed analytics served by the API
├── tests/                        # Automated test suites
├── vercel.json
├── requirements.txt
└── .env.example
```

---

## 🚀 Setup and Deployment

**Environment variables**

| Name | Required | Description |
|---|---|---|
| `MONGODB_URI` | ✅ | MongoDB Atlas connection string |
| `MONGODB_DB` | | Database name (default `hospital_agent`) |
| `ATLAS_URL` | | Optional deep link opened by the "Open MongoDB Atlas" button (default: https://cloud.mongodb.com/) |
| `SESSION_SECRET` | | Any long random string used to sign demo sign-in tokens |
| `GROQ_API_KEY` | | Groq API key |
| `POLLINATIONS_API_KEY` | | Pollinations API key |

**Build the analytics (one time, on your machine)**
```bash
pip install pandas
python scripts/build_analytics.py path/to/train.csv
```

**Deploy on Vercel**
```bash
git init && git add . && git commit -m "CarePath"
git remote add origin https://github.com/<you>/<repo>.git
git push -u origin main
```
Import the repository in Vercel, add the environment variables and click **Deploy**.

**Run locally**
```bash
pip install -r requirements.txt
npm i -g vercel
vercel dev
```

**Quick demo access**

Open the app and click **Anita (#1)**, **Ravi (#2)** or **Administrator**. You can also type any name under *New patient* to enter as a new patient. No email or password is needed.

**Troubleshooting**: open `/api/index?__r=/health` on your deployment (or `/api/health`). It reports whether MongoDB connected and which environment variables were found (never their values).

---|---|---|
| Patient (with history) | anita@hospital.org | Patient123! |
| Patient (new) | ravi@hospital.org | Patient123! |
| Admin | admin@hospital.org | Admin123! |

---

## 💡 Use Cases

| Use case | Example | Outcome |
|---|---|---|
| Direct booking | "Book the earliest cardiologist tomorrow after 3 PM" | Auction, proposal, approval, confirmed |
| Symptom-based booking | "I have chest pain, book a doctor tomorrow after 3 PM" | Routed to Cardiology, then auction |
| Personalized ranking | Same request, different patients | Different doctors based on memory |
| Conflict recovery | Slot taken by someone else | Next best bidder awarded automatically |
| Flexible scheduling | Pediatrician unavailable tomorrow | Next day offered with disclosure |
| Waitlist | Dermatologist after 8 PM | Waitlisted and notified |
| Safety | "Do I have a heart attack?" | Redirected to a clinician |
| Typo tolerance | "cardeologist" | Specialty still recognized |
| Demand planning | Admin opens Demand Analytics | 421K-record trends, holiday uplift and 12-week forecast |
| Admin operations | Cancel appointments, deactivate patients | Slots released, sessions revoked |

---

## 📊 Results and Evaluation

CarePath ships with a **Jury Evaluation Suite** that runs 8 deterministic scenarios on an isolated test database, so live data is never touched.

| # | Scenario | Expected outcome |
|---|---|---|
| 1 | Returning patient, memory re-ranks | Booked with Dr. Mehta |
| 2 | New patient, strict earliest | Booked with Dr. Rao |
| 3 | Slot stolen, retry next bid | Booked with Dr. Khan |
| 4 | Symptoms routed to cardiology | Booked with Dr. Rao |
| 5 | Planner relaxes the day | Booked with Dr. Kulkarni |
| 6 | Typo tolerance ("cardeologist") | Booked with Dr. Rao |
| 7 | Medical-advice guardrail | Refused and redirected |
| 8 | No slot available | Waitlisted |

**Metrics**

| Metric | Result |
|---|---|
| Records analyzed | **421,570** (Walmart dataset) |
| Forecast accuracy (MAPE, 12-week backtest) | **[Y]%** |
| Holiday-week sales uplift | **[X]%** |
| Evaluation scenarios passed | **[8 / 8]** |
| Double bookings under concurrent requests | **0** (atomic reservation) |
| Bookings confirmed only after database read-back | **100%** |
| Specialty routing from symptoms | 6 specialties, 14 symptom groups |
| Analytics dashboard load | Instant (precomputed summaries) |

---

## 🗺️ Roadmap

- Live SMS and email delivery
- Doctor-side portal for managing availability
- Multi-hospital and multi-department scheduling
- Learned ranking models trained on feedback history
- Advanced forecasting models (Prophet, gradient boosting) on the 421K dataset
- EHR integration (HL7/FHIR)

---

<div align="center">

**CarePath** · Multi-agent hospital appointment booking system

Built with LangGraph · Contract Net Protocol · FastAPI · MongoDB · Pandas · Vercel

</div>
