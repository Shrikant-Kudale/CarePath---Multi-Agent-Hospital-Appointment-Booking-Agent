"""Backwards-compatible facade re-exporting database module."""
from database.db import *
import database.db as _db_mod

for attr in dir(_db_mod):
    if not attr.startswith('__'):
        globals()[attr] = getattr(_db_mod, attr)
