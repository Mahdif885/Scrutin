"""Authentication (bcrypt + JWT) and role-based access control."""
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import audit
from .config import get_settings
from .db import get_db

ROLE_VOTER = "voter"
ROLE_ADMIN = "admin"
ROLES = {ROLE_VOTER, ROLE_ADMIN}

bearer = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


def password_problems(password: str, username: str = "") -> list[str]:
    """Password policy. Returns the list of unmet rules (empty = acceptable)."""
    s = get_settings()
    problems = []
    if len(password) < s.password_min_length:
        problems.append(f"Password must be at least {s.password_min_length} characters")
    classes = sum([any(c.islower() for c in password), any(c.isupper() for c in password),
                   any(c.isdigit() for c in password), any(not c.isalnum() for c in password)])
    if classes < 3:
        problems.append("Password must mix at least 3 of: lowercase, uppercase, digits, symbols")
    if username and username.lower() in password.lower():
        problems.append("Password must not contain the username")
    return problems


def check_password_policy(password: str, username: str = "") -> None:
    problems = password_problems(password, username)
    if problems:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problems[0])


# ---------------------------------------------------------------------- JWT
def create_access_token(user: dict[str, Any]) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": user["user_id"],
        "username": user["username"],
        "role": user["role"],
        "ver": user.get("token_version", 0),   # bumped on password change -> old tokens revoked
        "iat": now,
        "exp": now + timedelta(minutes=s.jwt_expire_minutes),
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


# ------------------------------------------------------------- dependencies
# Endpoints still reachable while a password change is pending
PASSWORD_CHANGE_ALLOWED = {"/api/auth/me", "/api/auth/change-password"}


def get_current_user(request: Request,
                     creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict[str, Any]:
    """Verifies identity before ANY protected operation."""
    s = get_settings()

    def reject(reason: str):
        audit.log_event(audit.AUTH_REJECTED, severity="WARNING", ip=client_ip(request),
                        details={"reason": reason, "path": request.url.path})
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated",
                            headers={"WWW-Authenticate": "Bearer"})

    if creds is None or creds.scheme.lower() != "bearer":
        reject("missing token")
    try:
        payload = jwt.decode(creds.credentials, s.jwt_secret, algorithms=[s.jwt_algorithm])
    except jwt.ExpiredSignatureError:
        reject("expired token")
    except jwt.InvalidTokenError:
        reject("invalid token")

    user = get_db().users.find_one({"user_id": payload.get("sub")}, {"_id": 0, "password_hash": 0})
    if not user or not user.get("active", True):
        reject("unknown or disabled user")
    if payload.get("ver", 0) != user.get("token_version", 0):
        reject("revoked token")
    if user.get("must_change_password") and request.url.path not in PASSWORD_CHANGE_ALLOWED:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Password change required")
    return user


def require_role(*roles: str) -> Callable:
    """Verifies authorisation (RBAC) after authentication."""
    def checker(request: Request, user: dict = Depends(get_current_user)) -> dict[str, Any]:
        if user["role"] not in roles:
            audit.log_event(audit.ACCESS_DENIED, severity="WARNING", username=user["username"],
                            ip=client_ip(request),
                            details={"path": request.url.path, "role": user["role"], "required": list(roles)})
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
        return user
    return checker
