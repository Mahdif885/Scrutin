"""Per-IP sliding-window rate limiter for sensitive endpoints (sign-in, password change).

Complements the per-ACCOUNT lockout in routers/auth.py:
  * lockout      -> stops guessing one user's password (5 failures -> 15 min lock)
  * rate limiter -> stops one client from trying many accounts (password spraying)

Kept in memory: fine for this single-instance prototype. With several backend
replicas, the counters would have to move to a shared store (e.g. Redis or MongoDB with a TTL index).
"""
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request, status

from . import audit
from .config import get_settings

_hits: dict[str, deque] = defaultdict(deque)
_lock = Lock()


def reset() -> None:
    """Clear all counters (used by tests)."""
    with _lock:
        _hits.clear()


def check(request: Request, scope: str) -> None:
    """Record one attempt for this client IP; raise 429 if over the limit."""
    s = get_settings()
    ip = request.client.host if request.client else "unknown"
    key = f"{scope}:{ip}"
    now = time.monotonic()
    with _lock:
        q = _hits[key]
        while q and now - q[0] > s.login_rate_window_seconds:
            q.popleft()
        if len(q) >= s.login_rate_limit:
            retry = int(s.login_rate_window_seconds - (now - q[0])) + 1
            blocked = True
        else:
            q.append(now)
            blocked = False
    if blocked:
        audit.log_event(audit.RATE_LIMITED, severity="CRITICAL", ip=ip,
                        details={"scope": scope, "limit": s.login_rate_limit,
                                 "window_seconds": s.login_rate_window_seconds, "retry_after": retry})
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts from this address",
                            headers={"Retry-After": str(retry)})
