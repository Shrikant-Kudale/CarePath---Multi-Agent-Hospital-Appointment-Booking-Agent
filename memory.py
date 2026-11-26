"""Backwards-compatible facade re-exporting memory service."""
from services.memory import *
import services.memory as _memory_mod

# Re-export module-level attributes
for attr in dir(_memory_mod):
    if not attr.startswith('__'):
        globals()[attr] = getattr(_memory_mod, attr)
