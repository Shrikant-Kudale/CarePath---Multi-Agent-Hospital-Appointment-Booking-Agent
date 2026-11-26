"""Backwards-compatible facade re-exporting profiler."""
from performance.profiler import *
import performance.profiler as _profiler_mod

for attr in dir(_profiler_mod):
    if not attr.startswith('__'):
        globals()[attr] = getattr(_profiler_mod, attr)
