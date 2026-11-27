"""Centralized Performance Profiler & Telemetry for Hospital Booking Agent."""
import time
from typing import Dict, Any, Optional

_ACTIVE_PROFILER: Optional["RequestProfiler"] = None


class RequestProfiler:
    """Thread-safe request execution timer and telemetry tracker."""

    def __init__(self):
        self.t_start = time.perf_counter()
        self.stages: Dict[str, float] = {}
        self.stage_starts: Dict[str, float] = {}
        self.llm_calls: int = 0
        self.llm_total_time: float = 0.0

    def start_stage(self, name: str):
        self.stage_starts[name] = time.perf_counter()

    def end_stage(self, name: str) -> float:
        start = self.stage_starts.pop(name, None)
        if start is not None:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            self.stages[name] = self.stages.get(name, 0.0) + elapsed_ms
            return elapsed_ms
        return 0.0

    def record_stage(self, name: str, duration_ms: float):
        self.stages[name] = self.stages.get(name, 0.0) + duration_ms

    def record_llm_call(self, duration_ms: float):
        self.llm_calls += 1
        self.llm_total_time += duration_ms

    def get_metrics(self) -> Dict[str, Any]:
        total_ms = (time.perf_counter() - self.t_start) * 1000.0
        return {
            "llm_parsing_ms": round(self.stages.get("llm_parsing", 0.0), 2),
            "specialty_id_ms": round(self.stages.get("specialty_id", 0.0), 2),
            "rag_retrieval_ms": round(self.stages.get("rag_retrieval", 0.0), 2),
            "doctor_search_ms": round(self.stages.get("doctor_search", 0.0), 2),
            "availability_check_ms": round(self.stages.get("availability_check", 0.0), 2),
            "cnp_negotiation_ms": round(self.stages.get("cnp_negotiation", 0.0), 2),
            "appointment_ranking_ms": round(self.stages.get("appointment_ranking", 0.0), 2),
            "booking_ms": round(self.stages.get("booking", 0.0), 2),
            "notification_ms": round(self.stages.get("notification", 0.0), 2),
            "total_request_ms": round(total_ms, 2),
            "llm_calls_count": self.llm_calls,
            "llm_total_time_ms": round(self.llm_total_time, 2)
        }


def get_current_profiler() -> RequestProfiler:
    global _ACTIVE_PROFILER
    if _ACTIVE_PROFILER is None:
        _ACTIVE_PROFILER = RequestProfiler()
    return _ACTIVE_PROFILER


def reset_profiler() -> RequestProfiler:
    global _ACTIVE_PROFILER
    _ACTIVE_PROFILER = RequestProfiler()
    return _ACTIVE_PROFILER
