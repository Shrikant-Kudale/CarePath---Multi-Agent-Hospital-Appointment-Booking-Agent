"""Python caching layer using cachetools (TTL-based, in-memory, no Redis required).

Provides caching for:
  - Doctor search queries by specialty (TTL 300s)
  - Doctor info queries by ID (TTL 300s)
  - Slot availability queries by doctor, day, and after-time (TTL 60s)

Maintains cache hit/miss statistics and supports targeted invalidation upon booking or conflict simulation.
Sensitive patient data is strictly excluded from all shared caches.
"""
import os
import threading
from typing import Any, Dict, Optional, Tuple
from cachetools import TTLCache
from dotenv import load_dotenv

load_dotenv()

TTL_DOCTORS = int(os.getenv("CACHE_TTL_DOCTORS", "300"))
TTL_SLOTS = int(os.getenv("CACHE_TTL_SLOTS", "60"))
TTL_SYMPTOMS = int(os.getenv("CACHE_TTL_SYMPTOMS", "600"))

class CacheManager:
    def __init__(self):
        self._lock = threading.RLock()
        # Shared TTLCaches
        self.doctor_search_cache: TTLCache = TTLCache(maxsize=128, ttl=TTL_DOCTORS)
        self.doctor_info_cache: TTLCache = TTLCache(maxsize=128, ttl=TTL_DOCTORS)
        self.availability_cache: TTLCache = TTLCache(maxsize=1024, ttl=TTL_SLOTS)
        self.symptom_cache: TTLCache = TTLCache(maxsize=256, ttl=TTL_SYMPTOMS)

        # Statistics
        self.stats = {
            "doctor_search": {"hits": 0, "misses": 0},
            "doctor_info": {"hits": 0, "misses": 0},
            "availability": {"hits": 0, "misses": 0},
            "symptom": {"hits": 0, "misses": 0},
        }

    def _record_hit(self, category: str):
        with self._lock:
            if category in self.stats:
                self.stats[category]["hits"] += 1

    def _record_miss(self, category: str):
        with self._lock:
            if category in self.stats:
                self.stats[category]["misses"] += 1

    # --- Doctor Search Cache ---
    def get_doctor_search(self, specialty: str) -> Optional[Any]:
        key = specialty.strip().lower()
        with self._lock:
            if key in self.doctor_search_cache:
                self._record_hit("doctor_search")
                return [dict(d) for d in self.doctor_search_cache[key]]
            self._record_miss("doctor_search")
            return None

    def set_doctor_search(self, specialty: str, results: list):
        key = specialty.strip().lower()
        with self._lock:
            self.doctor_search_cache[key] = [dict(d) for d in results]

    # --- Doctor Info Cache ---
    def get_doctor_info(self, doctor_id: int) -> Optional[Dict]:
        with self._lock:
            if doctor_id in self.doctor_info_cache:
                self._record_hit("doctor_info")
                return dict(self.doctor_info_cache[doctor_id])
            self._record_miss("doctor_info")
            return None

    def set_doctor_info(self, doctor_id: int, info: Dict):
        with self._lock:
            self.doctor_info_cache[doctor_id] = dict(info)

    # --- Slot Availability Cache ---
    def get_slots(self, doctor_id: int, day: str, after: str) -> Optional[list]:
        key = (int(doctor_id), str(day), str(after))
        with self._lock:
            if key in self.availability_cache:
                self._record_hit("availability")
                return [dict(s) for s in self.availability_cache[key]]
            self._record_miss("availability")
            return None

    def set_slots(self, doctor_id: int, day: str, after: str, slots: list):
        key = (int(doctor_id), str(day), str(after))
        with self._lock:
            self.availability_cache[key] = [dict(s) for s in slots]

    # --- Symptom Resolution Cache (RAG) ---
    def get_symptom(self, query: str) -> Optional[Tuple[Optional[str], float, str]]:
        key = str(query).strip().lower()
        with self._lock:
            if key in self.symptom_cache:
                self._record_hit("symptom")
                return self.symptom_cache[key]
            self._record_miss("symptom")
            return None

    def set_symptom(self, query: str, result: Tuple[Optional[str], float, str]):
        key = str(query).strip().lower()
        with self._lock:
            self.symptom_cache[key] = result

    # --- Invalidation ---
    def invalidate_availability(self, doctor_id: Optional[int] = None, day: Optional[str] = None):
        """Invalidate affected availability cache entries when a slot is booked or conflict occurs."""
        with self._lock:
            if doctor_id is None and day is None:
                self.availability_cache.clear()
                return

            keys_to_delete = []
            for k in list(self.availability_cache.keys()):
                k_doc, k_day, _ = k
                if (doctor_id is None or k_doc == doctor_id) and (day is None or k_day == day):
                    keys_to_delete.append(k)

            for k in keys_to_delete:
                self.availability_cache.pop(k, None)

    def clear_all(self):
        """Clear all database query caches (e.g., after DB reset)."""
        with self._lock:
            self.doctor_search_cache.clear()
            self.doctor_info_cache.clear()
            self.availability_cache.clear()
            self.symptom_cache.clear()

    def get_stats_summary(self) -> Dict[str, Any]:
        with self._lock:
            total_hits = sum(s["hits"] for s in self.stats.values())
            total_misses = sum(s["misses"] for s in self.stats.values())
            total_lookups = total_hits + total_misses
            hit_rate = (total_hits / total_lookups * 100) if total_lookups > 0 else 0.0

            return {
                "total_hits": total_hits,
                "total_misses": total_misses,
                "total_lookups": total_lookups,
                "hit_rate_pct": round(hit_rate, 1),
                "breakdown": {
                    k: {
                        "hits": v["hits"],
                        "misses": v["misses"],
                        "hit_rate_pct": round((v["hits"] / (v["hits"] + v["misses"]) * 100), 1)
                        if (v["hits"] + v["misses"]) > 0 else 0.0,
                    }
                    for k, v in self.stats.items()
                },
                "cache_sizes": {
                    "doctor_search": len(self.doctor_search_cache),
                    "doctor_info": len(self.doctor_info_cache),
                    "availability": len(self.availability_cache),
                    "symptom": len(self.symptom_cache),
                },
                "ttl_seconds": {
                    "doctors": TTL_DOCTORS,
                    "slots": TTL_SLOTS,
                    "symptoms": TTL_SYMPTOMS,
                }
            }


# Singleton cache manager instance
cache = CacheManager()
