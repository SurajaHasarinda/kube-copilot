"""In-memory failed-login lockout.

Tracks failed logins per username and temporarily blocks that username after
too many failures. State lives in this process only, which is fine for a
single-replica deployment; a restart clears the lockout.
"""

import threading
import time

from config.settings import LOGIN_LOCKOUT_SECONDS, LOGIN_MAX_FAILURES

_lock = threading.Lock()
_failures: dict[str, list[float]] = {}
_locked_until: dict[str, float] = {}


def _now() -> float:
    return time.monotonic()


def _purge_expired(now: float) -> None:
    cutoff = now - LOGIN_LOCKOUT_SECONDS
    for username in list(_failures):
        attempts = [ts for ts in _failures[username] if ts >= cutoff]
        if attempts:
            _failures[username] = attempts
        else:
            _failures.pop(username, None)
    for username, until in list(_locked_until.items()):
        if until <= now:
            _locked_until.pop(username, None)
            _failures.pop(username, None)


def is_locked(username: str) -> int:
    """Return seconds remaining on the lockout, or 0 when not locked."""
    now = _now()
    with _lock:
        until = _locked_until.get(username)
        if until is None:
            return 0
        if until <= now:
            _locked_until.pop(username, None)
            _failures.pop(username, None)
            return 0
        return max(1, int(until - now))


def record_failure(username: str) -> None:
    """Record a failed login and lock the username when the limit is hit."""
    if LOGIN_MAX_FAILURES <= 0:
        return

    now = _now()
    with _lock:
        attempts = _failures.setdefault(username, [])
        attempts.append(now)

        cutoff = now - LOGIN_LOCKOUT_SECONDS
        while attempts and attempts[0] < cutoff:
            attempts.pop(0)

        if len(attempts) >= LOGIN_MAX_FAILURES:
            _locked_until[username] = now + LOGIN_LOCKOUT_SECONDS
            attempts.clear()

        _purge_expired(now)


def reset(username: str) -> None:
    """Clear failure history after a successful login."""
    with _lock:
        _failures.pop(username, None)
        _locked_until.pop(username, None)
