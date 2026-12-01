"""Security event journal stored in MongoDB.

Each event contains the SHA-256 of the previous one (hash chain), so deleting
or editing a past log entry is detectable with `verify_chain()`.
"""
from datetime import UTC, datetime
from threading import Lock
from typing import Any

from .crypto import canonical_json, sha256_hex
from .db import get_db

GENESIS = "0x" + "0" * 64
_lock = Lock()

# Event types (kept as constants so tests and the admin UI can filter on them)
LOGIN_SUCCESS = "LOGIN_SUCCESS"
LOGIN_FAILED = "LOGIN_FAILED"
ACCOUNT_LOCKED = "ACCOUNT_LOCKED"
AUTH_REJECTED = "AUTH_REJECTED"            # missing / invalid / expired token
ACCESS_DENIED = "ACCESS_DENIED"            # authenticated but insufficient role
VOTE_CAST = "VOTE_CAST"
DOUBLE_VOTE_BLOCKED = "DOUBLE_VOTE_BLOCKED"
VOTE_REJECTED = "VOTE_REJECTED"
INTEGRITY_CHECK = "INTEGRITY_CHECK"
INTEGRITY_VIOLATION = "INTEGRITY_VIOLATION"
ADMIN_ACTION = "ADMIN_ACTION"
PASSWORD_CHANGED = "PASSWORD_CHANGED"
PASSWORD_CHANGE_FAILED = "PASSWORD_CHANGE_FAILED"
RATE_LIMITED = "RATE_LIMITED"               # too many attempts from one IP


def _event_hash(ev: dict[str, Any]) -> str:
    body = {k: ev[k] for k in ("seq", "timestamp", "type", "severity", "username", "ip", "details", "prev_hash")}
    return sha256_hex(canonical_json(body))


def log_event(type_: str, *, severity: str = "INFO", username: str | None = None,
              ip: str | None = None, details: dict[str, Any] | None = None) -> dict[str, Any]:
    db = get_db()
    with _lock:
        last = db.security_events.find_one(sort=[("seq", -1)])
        ev = {
            "seq": (last["seq"] + 1) if last else 1,
            "timestamp": datetime.now(UTC).isoformat(),
            "type": type_,
            "severity": severity,
            "username": username,
            "ip": ip,
            "details": details or {},
            "prev_hash": last["hash"] if last else GENESIS,
        }
        ev["hash"] = _event_hash(ev)
        db.security_events.insert_one(dict(ev))
    return ev


def verify_chain() -> dict[str, Any]:
    prev = GENESIS
    count = 0
    for ev in get_db().security_events.find(sort=[("seq", 1)]):
        count += 1
        if ev["prev_hash"] != prev or _event_hash(ev) != ev["hash"]:
            return {"valid": False, "broken_at_seq": ev["seq"], "checked": count}
        prev = ev["hash"]
    return {"valid": True, "checked": count}
