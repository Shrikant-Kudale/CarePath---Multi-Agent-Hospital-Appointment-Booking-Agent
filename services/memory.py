"""UNIT 3 MODULE: memory + vector retrieval + feedback-based adaptation.

- Short-term memory : the LangGraph state for the current request (graph.py)
- Long-term memory  : MongoDB collections `memory` and `feedback`, persisted across sessions
- Vector retrieval  : symptom -> specialty lookup in a Chroma vector store (LangChain + Ollama embeddings), TF-IDF fallback
- Feedback adaptation: accepted/rejected proposals change future ranking
"""
import math
import re
import time
from collections import Counter

import cache
import db
try:
    import profiler
except ImportError:
    profiler = None

# ---------------------------------------------------------------- vector store (RAG)
# Short documents (one per symptom group) so short patient phrases match well.
KB = [
    ("cardiology", "chest pain"), ("cardiology", "palpitations, racing or irregular heartbeat"),
    ("cardiology", "shortness of breath, high blood pressure, angina, heart problems"),
    ("neurology", "headache, migraine, dizziness"), ("neurology", "seizures, numbness, tingling, tremor"),
    ("neurology", "memory loss, stroke symptoms"),
    ("dermatology", "skin rash, itching, eczema"), ("dermatology", "acne, hair loss, psoriasis, skin allergy"),
    ("orthopedics", "bone fracture, joint pain, knee pain"), ("orthopedics", "back pain, sprain, shoulder, arthritis, spine"),
    ("pediatrics", "child, baby, infant, newborn, toddler"), ("pediatrics", "vaccination, growth check, fever in children"),
    ("general", "fever, cold, cough, flu"), ("general", "weakness, body ache, stomach infection, general checkup"),
]

CONFIG = {"min_sim": 0.5}


def _tok(text):
    words = re.findall(r"[a-z]+", text.lower())
    return words + [a + " " + b for a, b in zip(words, words[1:])]


class VectorStore:
    """Pure-Python TF-IDF + cosine similarity (no scikit-learn / Chroma: keeps the serverless bundle tiny)."""

    def __init__(self, docs):
        self.docs = docs
        toks = [_tok(d[1]) for d in docs]
        n = len(docs)
        df = Counter(t for ts in toks for t in set(ts))
        self.idf = {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}
        self.vecs = [self._vec(ts) for ts in toks]

    def _vec(self, ts):
        tf = Counter(t for t in ts if t in self.idf)
        v = {t: c * self.idf[t] for t, c in tf.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / norm for t, x in v.items()}

    def search(self, query, k=1):
        q = self._vec(_tok(query))
        sims = [sum(w * d.get(t, 0.0) for t, w in q.items()) for d in self.vecs]
        order = sorted(range(len(sims)), key=lambda i: -sims[i])[:k]
        return [(self.docs[i][0], float(sims[i])) for i in order]


_tfidf = None


def retrieve_specialty(symptoms, threshold=0.08):
    """TTL-cached symptom -> specialty retrieval. Returns (specialty or None, similarity, backend)."""
    global _tfidf
    cached = cache.cache.get_symptom(symptoms)
    if cached is not None:
        return cached
    t0 = time.perf_counter()
    try:
        if _tfidf is None:
            _tfidf = VectorStore(KB)
        spec, score = _tfidf.search(symptoms)[0]
        res = (spec, score, "tfidf") if score >= threshold else (None, score, "tfidf")
        cache.cache.set_symptom(symptoms, res)
        return res
    finally:
        if profiler is not None:
            try:
                profiler.get_current_profiler().record_stage("rag_retrieval", (time.perf_counter() - t0) * 1000.0)
            except Exception:
                pass


# ---------------------------------------------------------------- long-term memory (via MongoDB)
def get_memory(pid, db_name=None):
    return db.get_patient_memory(pid, db_name=db_name)


def set_memory(pid, key, value, db_name=None):
    db.set_patient_memory(pid, key, value, db_name=db_name)


def feedback_counts(pid, doctor_id, db_name=None):
    counts = db.get_feedback_counts(pid, doctor_id, db_name=db_name)
    return counts.get("accepted", 0), counts.get("rejected", 0)


# ---------------------------------------------------------------- feedback-based adaptation
def record_feedback(pid, doctor_id, event, db_name=None):
    db.record_patient_feedback(pid, doctor_id, event, db_name=db_name)


def doctor_score(pid, doctor_id, doctor_name, db_name=None):
    """+2 preferred doctor, +1 per past acceptance (max 3), -2 per past rejection."""
    acc, rej = feedback_counts(pid, doctor_id, db_name=db_name)
    score = min(acc, 3) - 2 * rej
    if get_memory(pid, db_name=db_name).get("preferred_doctor") == doctor_name:
        score += 2
    return score
