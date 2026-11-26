"""Multi-agent system module for Hospital Appointment AI Agent.

Agents:
  - ManagerAgent: Contract Net Protocol coordinator and bid ranker
  - DoctorAgent: Autonomous calendar owner per doctor
  - IntentAgent: Guardrails, intent parser, gap detector
  - DoctorSearchAgent: Directory lookup and vector RAG specialty resolver
  - AvailabilityAgent: Slot and calendar availability querying
  - BookingAgent: Atomic booking executor and double-booking preventer
  - RetryAgent: Conflict recovery and waitlist management
  - NotificationAgent: Privacy-preserving patient notifications and SMS
"""
from agents.protocol import ACL, to_min
from agents.doctor_agent import DoctorAgent
from agents.manager_agent import ManagerAgent
from agents.intent_agent import IntentAgent
from agents.doctor_search_agent import DoctorSearchAgent
from agents.availability_agent import AvailabilityAgent
from agents.booking_agent import BookingAgent
from agents.retry_agent import RetryAgent
from agents.notification_agent import NotificationAgent

__all__ = [
    "ACL",
    "to_min",
    "DoctorAgent",
    "ManagerAgent",
    "IntentAgent",
    "DoctorSearchAgent",
    "AvailabilityAgent",
    "BookingAgent",
    "RetryAgent",
    "NotificationAgent",
]
