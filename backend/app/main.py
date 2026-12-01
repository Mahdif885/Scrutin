import logging
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .blockchain import BlockchainService, get_chain, set_chain
from .config import get_settings
from .db import get_db, init_indexes
from .routers import admin, auth, integrity, vote
from .security import ROLE_ADMIN, hash_password, verify_password

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("evoting")


def bootstrap() -> None:
    """Create indexes, the initial admin account and the smart contract."""
    s = get_settings()
    db = get_db()
    init_indexes(db)

    if not db.users.find_one({"role": ROLE_ADMIN}):
        db.users.insert_one({
            "user_id": str(uuid.uuid4()), "username": s.admin_username, "full_name": "Administrateur",
            "role": ROLE_ADMIN, "password_hash": hash_password(s.admin_password), "active": True,
            "token_version": 0, "failed_logins": 0, "locked_until": None, "created_at": datetime.now(UTC),
        })
        log.warning("Bootstrap admin '%s' created - change its password!", s.admin_username)

    # Default-credential check: while the bootstrap admin still uses the initial
    # password from the configuration, it must replace it at its next sign-in.
    boot = db.users.find_one({"username": s.admin_username, "role": ROLE_ADMIN})
    if boot and s.force_admin_password_change and verify_password(s.admin_password, boot["password_hash"]):
        db.users.update_one({"_id": boot["_id"]}, {"$set": {"must_change_password": True}})

    chain = BlockchainService.connect()
    stored = db.app_config.find_one({"_id": "contract"}) or {}
    address = chain.attach_or_deploy(s.contract_address or stored.get("address"), s.election_name)
    db.app_config.update_one({"_id": "contract"}, {"$set": {"address": address}}, upsert=True)
    set_chain(chain)


@asynccontextmanager
async def lifespan(app: FastAPI):
    bootstrap()
    yield
    set_chain(None)


app = FastAPI(title=get_settings().app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(auth.router)
app.include_router(vote.router)
app.include_router(admin.router)
app.include_router(integrity.router)


@app.get("/api/health", tags=["health"])
def health():
    try:
        chain = get_chain().info()
    except Exception as exc:  # pragma: no cover
        chain = {"error": str(exc)}
    return {"status": "ok", "blockchain": chain}
