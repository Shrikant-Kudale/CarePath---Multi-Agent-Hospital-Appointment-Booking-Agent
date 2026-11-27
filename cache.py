"""Backwards-compatible facade re-exporting performance cache."""
from performance.cache import *
import performance.cache as _cache_mod

for attr in dir(_cache_mod):
    if not attr.startswith('__'):
        globals()[attr] = getattr(_cache_mod, attr)
