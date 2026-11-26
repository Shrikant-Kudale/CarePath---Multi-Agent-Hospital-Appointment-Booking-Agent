"""ManagerAgent: Orchestrator of the Contract Net Protocol.

Announces tasks (cfp), collects DoctorAgent proposals, applies tolerance window
and patient long-term memory ranking, awards contracts, and rejects non-winning bids.
"""
import time
from typing import List, Dict, Any, Tuple, Optional
from agents.protocol import ACL, to_min, standardize_proposal
from agents.doctor_agent import DoctorAgent
import db
import memory
try:
    import profiler
except ImportError:
    profiler = None


class ManagerAgent:
    label = "manager"

    def __init__(self, window: int = 60, db_name: Optional[str] = None):
        self.window = window  # Minutes of tolerance in which memory may re-rank "earliest"
        self.db_name = db_name

    def contract_net(
        self,
        specialty: str,
        day: str,
        after: str,
        patient_id: int,
        strict_after: bool = False
    ) -> Tuple[List[Dict[str, Any]], List[str]]:
        """Run Contract Net Protocol negotiation across doctor agents for the specialty."""
        t_cnp_start = time.perf_counter()
        log = []
        bids = []
        doctors = [DoctorAgent(d, db_name=self.db_name) for d in db.search_doctors(specialty, db_name=self.db_name)]

        # 1. Call for proposals (CFP)
        for ag in doctors:
            cfp = ACL("cfp", self.label, ag.label, {
                "task": "book",
                "day": day,
                "after": after,
                "strict_after": strict_after
            })
            log.append(str(cfp))
            reply = ag.handle(cfp)
            log.append(str(reply))
            if reply.performative == "propose":
                mem_score = memory.doctor_score(patient_id, ag.id, ag.name, db_name=self.db_name)
                bids.append({
                    "doctor_id": ag.id,
                    "doctor_name": ag.name,
                    "doctor": ag.name,
                    "specialty": specialty,
                    "slot_id": reply.content["slot_id"],
                    "time": reply.content["time"],
                    "day": day,
                    "minutes": to_min(reply.content["time"]),
                    "mem": mem_score,
                    "score": mem_score,
                    "label": ag.label
                })

        cnp_elapsed = (time.perf_counter() - t_cnp_start) * 1000.0
        if profiler is not None:
            try:
                profiler.get_current_profiler().record_stage("cnp_negotiation", cnp_elapsed)
            except Exception:
                pass

        if not bids:
            return [], log

        # 2. Evaluate bids & Rank
        t_rank_start = time.perf_counter()
        earliest = min(b["minutes"] for b in bids)
        for b in bids:
            b["in_window"] = b["minutes"] - earliest <= self.window

        # 3. Rank: inside tolerance window, memory score decides; otherwise strictly earliest
        bids.sort(key=lambda b: (0, -b["mem"], b["minutes"]) if b["in_window"] else (1, 0, b["minutes"]))
        top = bids[0]

        if top["minutes"] == earliest:
            top["why"] = (
                f"earliest slot across {len(bids)} cardiology bids"
                if specialty == "cardiology"
                else f"earliest slot across {len(bids)} bids"
            )
        else:
            top["why"] = (
                f"{top['minutes'] - earliest} min after the earliest bid, but preferred by this patient's "
                f"memory (score {top['mem']:+d})"
            )

        # Standardize remaining bids with meaningful alternative explanations
        for b in bids[1:]:
            diff = b["minutes"] - earliest
            diff_text = f" (+{diff} min)" if diff > 0 else " (same time)"
            if b.get("mem", 0) > 0:
                b["why"] = f"Next available {specialty} alternative with {b['doctor']} at {b['time']}{diff_text}, positive patient history (score {b['mem']:+d})."
            elif b.get("mem", 0) < 0:
                b["why"] = f"Next available {specialty} alternative with {b['doctor']} at {b['time']}{diff_text} (previous rejection history, score {b['mem']:+d})."
            else:
                b["why"] = f"Next available {specialty} alternative with {b['doctor']} at {b['time']}{diff_text}."

        standardized_bids = [standardize_proposal(b, specialty=specialty) for b in bids]
        top = standardized_bids[0]

        rank_elapsed = (time.perf_counter() - t_rank_start) * 1000.0
        if profiler is not None:
            try:
                profiler.get_current_profiler().record_stage("appointment_ranking", rank_elapsed)
            except Exception:
                pass

        # 4. Award contract
        log.append(str(ACL("accept-proposal", self.label, top["label"], {"slot_id": top["slot_id"]})))
        for b in standardized_bids[1:]:
            log.append(str(ACL("reject-proposal", self.label, b["label"], {"reason": "not awarded"})))

        return standardized_bids, log
