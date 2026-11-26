"""Backwards-compatible facade re-exporting graph core."""
from core.graph import *
import core.graph as _graph_mod

for attr in dir(_graph_mod):
    if not attr.startswith('__'):
        globals()[attr] = getattr(_graph_mod, attr)
