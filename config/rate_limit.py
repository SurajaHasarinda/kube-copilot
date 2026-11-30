"""Shared API rate limiter.

One in-memory limiter is enough for a single-replica deployment. If the
deployment is ever scaled out, back slowapi with Redis so the counters are
shared between replicas.
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
