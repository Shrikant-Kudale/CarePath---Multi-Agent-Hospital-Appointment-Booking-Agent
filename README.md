<div align="center">

# 🩺 CarePath - Multi Agent Hospital Appointment Booking Agent

### Multi-agent hospital appointment booking system

*"Book the earliest cardiologist appointment tomorrow after 3 PM."*

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?logo=langchain&logoColor=white)
![MongoDB](https://img.shields.io/badge/MongoDB_Atlas-47A248?logo=mongodb&logoColor=white)
![Vercel](https://img.shields.io/badge/Vercel-000000?logo=vercel&logoColor=white)
![Groq](https://img.shields.io/badge/Groq-F55036)
![Qwen3](https://img.shields.io/badge/Qwen3-6B4FBB)
![Pollinations](https://img.shields.io/badge/Pollinations-8A2BE2)
![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?logo=javascript&logoColor=black)
![HTML5](https://img.shields.io/badge/HTML5-E34F26?logo=html5&logoColor=white)
![CSS3](https://img.shields.io/badge/CSS3-1572B6?logo=css3&logoColor=white)
![bcrypt](https://img.shields.io/badge/bcrypt_+_RBAC-2C5282)

**8 autonomous agents · Contract Net Protocol · FIPA-ACL · Atomic booking · Human-in-the-loop**

</div>

---

## 📑 Contents
[Overview](#-overview) · [Highlights](#-highlights) · [Tech Stack](#-tech-stack) · [Architecture](#-system-architecture) · [Flow](#-flow-diagram) · [Agents](#-the-8-agents) · [Contract Net](#-contract-net-protocol-and-fipa-acl) · [Memory](#-memory-and-feedback-learning) · [Data](#-data) · [Demand Analytics](#-demand-analytics) · [Security](#-security) · [Structure](#-project-structure) · [Deploy](#-setup-and-deployment) · [Use Cases](#-use-cases) · [Results](#-results-and-evaluation) · [Roadmap](#-roadmap)

---

## 🎯 Overview

Scheduling a medical appointment means balancing specialty matching, doctor calendars, patient history, personal preferences and real-time slot conflicts.

**CarePath** solves this with a team of **8 cooperating AI agents**. A patient types a request in plain English, and the agents:

1. understand the request and deflect medical-advice questions,
2. route symptoms to the right specialty,
3. let every matching doctor **bid** for the patient through the **Contract Net Protocol**,
4. rank the bids using the patient's memory and feedback history,
5. ask the patient to **approve or reject** every proposal,
6. reserve the slot **atomically**, so a slot can never be double-booked,
7. recover automatically from conflicts, and
8. send the confirmation.

Dates, filtering, ranking and booking run as deterministic Python. The language model handles language only. That is what makes the system fast and dependable.

---

## ✨ Highlights

| | Feature | Description |
|---|---|---|
| 🗣️ | Natural-language booking | "Earliest cardiologist tomorrow after 3 PM" just works |
| 🛡️ | Safety guardrail | Diagnosis and medical-advice requests are redirected to a clinician |
| 🔎 | Symptom routing | "Chest pain" goes to Cardiology through semantic retrieval |
| 🤝 | Doctor auction | Every doctor agent bids; the manager awards the best slot |
| 🧠 | Patient memory | Preferred doctor and past accept/reject history personalize ranking |
| 👤 | Human-in-the-loop | The patient approves every booking |
| 🔒 | Atomic booking | MongoDB `find_one_and_update` plus read-back verification |
| 🔁 | Smart recovery | Slot taken? The next best bid is offered. None left? Waitlist |
| 🔐 | Enterprise-style access control | bcrypt, session tokens, rate limiting, Patient/Admin roles |
| 📈 | Admin console | Directory, appointments, agent telemetry, evaluation suite |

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
| Caching | TTL caches (`cachetools`) |
| Security | bcrypt, MongoDB-backed sessions, RBAC |
| Hosting | Vercel |

---

## 🏗️ System Architecture

```mermaid
flowchart TB
    subgraph Client["🖥️ Browser"]
        UI["Patient Portal · Admin Console<br/>HTML · CSS · JavaScript"]
    end

    subgraph Vercel["☁️ Vercel - FastAPI Serverless"]
        API["REST API"]
        RBAC["Auth + RBAC"]
        subgraph Graph["🧩 LangGraph Multi-Agent Pipeline"]
            direction LR
            A1["IntentAgent"] --> A2["DoctorSearchAgent"] --> A3["AvailabilityAgent"] --> A4["ManagerAgent"]
            A4 <--> A5["DoctorAgents"]
            A4 --> A6["BookingAgent"]
            A6 --> A7["RetryAgent"]
            A6 --> A8["NotificationAgent"]
        end
        MEM["Memory + Feedback Engine"]
        RAG["Symptom Retrieval (TF-IDF)"]
        CACHE["TTL Cache"]
        GW["LLM Gateway"]
    end

    subgraph Data["🗄️ MongoDB Atlas"]
        C1[("doctors")]
        C2[("slots")]
        C3[("appointments")]
        C4[("patients / users")]
        C5[("memory / feedback")]
        C6[("sessions / chat state")]
    end

    subgraph LLM["🧠 Language Models"]
        P1["Pollinations"]
        P2["Groq · Qwen3"]
    end

    UI <-->|HTTPS / JSON| API
    API --> RBAC
    API --> Graph
    Graph --> MEM
    Graph --> RAG
    Graph --> CACHE
    Graph --> GW
    GW --> P1
    GW --> P2
    Graph <--> Data
    RBAC <--> C6
    MEM <--> C5
```

**Design principles**
- **Stateless compute, durable state:** sessions, chat state and settings live in MongoDB, so any serverless instance can serve any request.
- **Server-side proposals:** the browser never holds a proposal, so a slot cannot be tampered with before booking.
- **Deterministic core:** the model interprets language; Python makes the scheduling decisions.

---

## 🔄 Flow Diagram

### End-to-end booking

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

### Contract Net message sequence

```mermaid
sequenceDiagram
    participant P as 👤 Patient
    participant I as IntentAgent
    participant M as ManagerAgent
    participant D1 as DoctorAgent 1
    participant D2 as DoctorAgent 2
    participant B as BookingAgent
    participant DB as MongoDB
    participant N as NotificationAgent

    P->>I: "Earliest cardiologist tomorrow after 3 PM"
    I->>M: intent (cardiology, tomorrow, 15:00)
    M->>D1: cfp
    M->>D2: cfp
    D1-->>M: propose (15:30)
    D2-->>M: refuse
    M->>M: score bids
    M-->>P: Proposal: Dr. X at 15:30
    P->>B: Approve
    B->>DB: atomic update (free to booked)
    DB-->>B: locked
    B->>DB: read-back verification
    B-->>M: accept-proposal
    M-->>D2: reject-proposal
    B->>N: confirmation
    N-->>P: SMS to masked number
```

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

## 🗃️ Data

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

## 📈 Demand Analytics

CarePath's analytics layer is built on the **Walmart Store Sales Forecasting dataset (Kaggle)**:

| Property | Value |
|---|---|
| Records | **421,570** weekly observations |
| Fields | Store, Department, Date, Weekly Sales, Holiday flag |
| Coverage | 45 stores, 2010 to 2012 |
| Purpose | Demand patterns and forecasting |

**Approach:** the full dataset is aggregated once offline into compact store, department and week summaries, then served instantly, so dashboards load in milliseconds instead of re-scanning 421K rows on every request.

---

## 🔐 Security

- bcrypt password hashing with timing-safe verification and strength validation
- Random session tokens stored in MongoDB with TTL expiry and `HttpOnly` cookies
- Login rate limiting
- Role-based access control (Patient and Admin) with IDOR protection: patients can only reach their own records
- Instant session revocation when a patient or account is deactivated
- Masked phone numbers and a built-in medical-advice guardrail

---

## 📁 Project Structure

```
carepath/
├── api/index.py              # FastAPI backend (all /api routes)
├── public/                   # Frontend: index.html, style.css, app.js, assets/
├── agents/                   # The 8 agents + FIPA-ACL protocol
├── core/                     # LangGraph pipeline + LLM gateway
├── services/                 # Memory, retrieval and planner
├── auth/                     # Authentication, RBAC, sessions
├── database/db.py            # MongoDB layer and atomic booking
├── performance/              # TTL cache and latency profiler
├── tests/                    # Automated test suites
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
| `GROQ_API_KEY` | | Groq API key |
| `POLLINATIONS_API_KEY` | | Pollinations API key |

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

| Role | Email | Password |
|---|---|---|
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
| Evaluation scenarios passed | **8 / 8** |
| Double bookings under concurrent requests | **0** (atomic reservation) |
| Booking confirmed only after database read-back | **100%** |
| Specialty routing from symptoms | 6 specialties, 14 symptom groups |
| Per-stage latency | Profiled per request in the Agent Activity console |

---

## 🗺️ Roadmap

- Live SMS and email delivery
- Doctor-side portal for managing availability
- Multi-hospital and multi-department scheduling
- Learned ranking models trained on feedback history
- EHR integration (HL7/FHIR)

---

<div align="center">

**CarePath** · Multi-agent hospital appointment booking system

Built with LangGraph · Contract Net Protocol · FastAPI · MongoDB · Vercel

</div>
