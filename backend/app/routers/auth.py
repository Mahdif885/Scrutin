from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status

from .. import audit, ratelimit
from ..config import get_settings
from ..db import get_db
from ..schemas import ChangePasswordIn, LoginIn, TokenOut
from ..security import (
    check_password_policy,
    client_ip,
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Dummy hash so unknown usernames take the same time as wrong passwords
_DUMMY_HASH = "$2b$12$OKWMClYRHa9UHm4DfaXV9OSR6.iz4s6mUARA65RAS0xbvU64Z93Tq"


def _as_utc(dt):
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, request: Request):
    s = get_settings()
    db = get_db()
    ip = client_ip(request)
    ratelimit.check(request, "login")
    now = datetime.now(UTC)
    user = db.users.find_one({"username": body.username})

    locked_until = _as_utc(user.get("locked_until")) if user else None
    if locked_until and locked_until > now:
        audit.log_event(audit.LOGIN_FAILED, severity="WARNING", username=body.username, ip=ip,
                        details={"reason": "account locked"})
        raise HTTPException(status.HTTP_423_LOCKED, "Account temporarily locked")

    if not user or not verify_password(body.password, user["password_hash"] if user else _DUMMY_HASH) \
            or not user.get("active", True):
        if user:
            failed = user.get("failed_logins", 0) + 1
            update = {"failed_logins": failed}
            if failed >= s.max_failed_logins:
                update["locked_until"] = now + timedelta(minutes=s.lockout_minutes)
                update["failed_logins"] = 0
                audit.log_event(audit.ACCOUNT_LOCKED, severity="CRITICAL", username=body.username, ip=ip,
                                details={"minutes": s.lockout_minutes})
            db.users.update_one({"_id": user["_id"]}, {"$set": update})
        audit.log_event(audit.LOGIN_FAILED, severity="WARNING", username=body.username, ip=ip,
                        details={"reason": "bad credentials"})
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")

    db.users.update_one({"_id": user["_id"]},
                        {"$set": {"failed_logins": 0, "locked_until": None, "last_login": now}})
    audit.log_event(audit.LOGIN_SUCCESS, username=user["username"], ip=ip, details={"role": user["role"]})
    return TokenOut(access_token=create_access_token(user), role=user["role"], username=user["username"],
                    must_change_password=bool(user.get("must_change_password")))


@router.post("/change-password", response_model=TokenOut)
def change_password(body: ChangePasswordIn, request: Request, user: dict = Depends(get_current_user)):
    """Replace the password, then revoke every token issued before (token_version + 1)."""
    ip = client_ip(request)
    ratelimit.check(request, "change-password")
    db = get_db()
    full = db.users.find_one({"user_id": user["user_id"]})

    def fail(code: int, message: str, reason: str):
        audit.log_event(audit.PASSWORD_CHANGE_FAILED, severity="WARNING", username=user["username"], ip=ip,
                        details={"reason": reason})
        raise HTTPException(code, message)

    if not verify_password(body.current_password, full["password_hash"]):
        fail(status.HTTP_401_UNAUTHORIZED, "Current password is incorrect", "wrong current password")
    if body.new_password == body.current_password:
        fail(status.HTTP_422_UNPROCESSABLE_CONTENT, "New password must differ from the current one", "same password")
    try:
        check_password_policy(body.new_password, user["username"])
    except HTTPException as exc:
        fail(exc.status_code, exc.detail, "weak password")

    version = full.get("token_version", 0) + 1
    db.users.update_one({"user_id": user["user_id"]}, {"$set": {
        "password_hash": hash_password(body.new_password), "must_change_password": False,
        "token_version": version, "password_changed_at": datetime.now(UTC)}})
    audit.log_event(audit.PASSWORD_CHANGED, username=user["username"], ip=ip,
                    details={"sessions_revoked": True})
    full.update(token_version=version, must_change_password=False)
    return TokenOut(access_token=create_access_token(full), role=full["role"], username=full["username"])


@router.get("/me")
def me(user: dict = Depends(get_current_user)):
    out = {k: user.get(k) for k in ("user_id", "username", "full_name", "role")}
    out["must_change_password"] = bool(user.get("must_change_password"))
    return out
