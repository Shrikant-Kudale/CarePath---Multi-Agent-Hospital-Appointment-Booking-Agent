"""Backwards-compatible facade re-exporting llm core."""
from core.llm import *
import core.llm as _llm_mod

for attr in dir(_llm_mod):
    if not attr.startswith('__'):
        globals()[attr] = getattr(_llm_mod, attr)
