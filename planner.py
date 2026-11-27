"""Backwards-compatible facade re-exporting planner service."""
from services.planner import *
import services.planner as _planner_mod

for attr in dir(_planner_mod):
    if not attr.startswith('__'):
        globals()[attr] = getattr(_planner_mod, attr)
