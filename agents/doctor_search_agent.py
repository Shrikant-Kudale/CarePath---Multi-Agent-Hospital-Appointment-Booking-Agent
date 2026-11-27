"""DoctorSearchAgent: Responsible for doctor directory lookup and symptom-based specialty routing (RAG)."""
import time
from typing import List, Dict, Any, Tuple, Optional
import db
import memory
try:
    import profiler
except ImportError:
    profiler = None


class DoctorSearchAgent:
    name = "DoctorSearchAgent"

    def search_by_specialty(self, specialty: str) -> List[Dict[str, Any]]:
        """Search doctors offering the given medical specialty with profiling."""
        t0 = time.perf_counter()
        try:
            return db.search_doctors(specialty)
        finally:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if profiler is not None:
                try:
                    profiler.get_current_profiler().record_stage("doctor_search", elapsed_ms)
                except Exception:
                    pass

    def resolve_symptoms(self, symptoms: str) -> Tuple[Optional[str], float, str]:
        """Map user symptoms to medical specialty using vector RAG / TF-IDF."""
        t0 = time.perf_counter()
        try:
            return memory.retrieve_specialty(symptoms)
        finally:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if profiler is not None:
                try:
                    profiler.get_current_profiler().record_stage("rag_retrieval", elapsed_ms)
                except Exception:
                    pass

    def get_doctor_details(self, doctor_id: int) -> Dict[str, Any]:
        """Fetch doctor record by ID."""
        return db.get_doctor(doctor_id)

