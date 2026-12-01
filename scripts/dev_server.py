"""One-command offline demo: no Docker, no MongoDB, no Ethereum node.

Uses an in-memory database (mongomock) and an in-process blockchain (eth-tester),
serves the web client and the API on http://localhost:8000, and seeds demo data.

    cd backend && pip install -r requirements-dev.txt
    python ../scripts/dev_server.py

Data is lost when the process stops.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("MONGO_URI", "mongomock://")
os.environ.setdefault("BLOCKCHAIN_RPC_URL", "eth-tester")
# Offline demo only: keep the well-known demo credentials (the Docker stack forces the change)
os.environ.setdefault("FORCE_ADMIN_PASSWORD_CHANGE", "false")

from contextlib import asynccontextmanager  # noqa: E402

import uvicorn  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from app.main import app  # noqa: E402

app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")


def seed() -> None:
    from fastapi.testclient import TestClient

    if os.environ.get("SEED", "1") != "1":
        return
    c = TestClient(app)  # in-process calls, lifespan already running
    tok = c.post("/api/auth/login", json={"username": "admin", "password": "Admin@12345"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    for name in ("Alice Martin", "Bilal Haddad", "Chloé Dubois"):
        c.post("/api/admin/candidates", json={"name": name}, headers=h)
    for i in range(1, 6):
        c.post("/api/admin/users", headers=h,
               json={"username": f"voter{i}", "password": "Password@123", "full_name": f"Électeur {i}",
                     "must_change_password": False})
    c.post("/api/admin/election/open", headers=h)
    print("Demo ready: admin / Admin@12345  ·  voter1..voter5 / Password@123")


_original_lifespan = app.router.lifespan_context


@asynccontextmanager
async def lifespan_with_seed(a):
    async with _original_lifespan(a):
        seed()
        yield


app.router.lifespan_context = lifespan_with_seed


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", 8000)))
