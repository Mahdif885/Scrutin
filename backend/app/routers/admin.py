import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pymongo.errors import DuplicateKeyError

from .. import audit
from ..blockchain import ContractRevert, get_chain
from ..db import get_db
from ..schemas import CandidateIn, UserCreate
from ..security import ROLE_ADMIN, check_password_policy, client_ip, hash_password, require_role

router = APIRouter(prefix="/api/admin", tags=["admin"])
admin_only = require_role(ROLE_ADMIN)


def _log(admin: dict, request: Request, action: str, **details):
    audit.log_event(audit.ADMIN_ACTION, username=admin["username"], ip=client_ip(request),
                    details={"action": action, **details})


def _chain_call(fn, *args):
    try:
        return fn(*args)
    except ContractRevert as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Rejected by smart contract: {exc.error}") from exc


# ---------------------------------------------------------------- users
@router.get("/users")
def list_users(admin: dict = Depends(admin_only)):
    return list(get_db().users.find({}, {"_id": 0, "password_hash": 0}))


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, request: Request, admin: dict = Depends(admin_only)):
    check_password_policy(body.password, body.username)
    user = {
        "user_id": str(uuid.uuid4()),
        "username": body.username,
        "full_name": body.full_name,
        "role": body.role,
        "password_hash": hash_password(body.password),
        "active": True,
        "has_voted": False,
        "must_change_password": body.must_change_password,
        "token_version": 0,
        "failed_logins": 0,
        "locked_until": None,
        "created_at": datetime.now(UTC),
    }
    try:
        get_db().users.insert_one(dict(user))
    except DuplicateKeyError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Username already exists") from None
    _log(admin, request, "create_user", target=body.username, role=body.role,
         must_change_password=body.must_change_password)
    return {k: user[k] for k in ("user_id", "username", "full_name", "role")}


# ------------------------------------------------------------- election
@router.post("/candidates", status_code=status.HTTP_201_CREATED)
def add_candidate(body: CandidateIn, request: Request, admin: dict = Depends(admin_only)):
    tx = _chain_call(get_chain().add_candidate, body.name)
    _log(admin, request, "add_candidate", name=body.name, tx_hash=tx["tx_hash"])
    return {"name": body.name, "tx_hash": tx["tx_hash"]}


@router.post("/election/open")
def open_election(request: Request, admin: dict = Depends(admin_only)):
    tx = _chain_call(get_chain().open_election)
    _log(admin, request, "open_election", tx_hash=tx["tx_hash"])
    return {"state": "Open", "tx_hash": tx["tx_hash"]}


@router.post("/election/close")
def close_election(request: Request, admin: dict = Depends(admin_only)):
    tx = _chain_call(get_chain().close_election)
    _log(admin, request, "close_election", tx_hash=tx["tx_hash"])
    return {"state": "Closed", "tx_hash": tx["tx_hash"]}


@router.get("/results")
def results(admin: dict = Depends(admin_only)):
    chain = get_chain()
    return {"state": chain.state(), "candidates": chain.candidates(), "total_records": chain.record_count()}


# ------------------------------------------------------- security events
@router.get("/security-events")
def security_events(admin: dict = Depends(admin_only), type: str | None = None,
                    limit: int = Query(100, ge=1, le=1000)):
    q = {"type": type} if type else {}
    return list(get_db().security_events.find(q, {"_id": 0}).sort("seq", -1).limit(limit))


@router.get("/security-events/verify")
def verify_security_log(admin: dict = Depends(admin_only)):
    return audit.verify_chain()
