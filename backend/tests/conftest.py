"""Test fixtures: in-memory MongoDB (mongomock) + in-process blockchain (eth-tester).

No Docker, MongoDB or Anvil needed to run `pytest`.
"""
import os

os.environ.update({
    "MONGO_URI": "mongomock://",
    "MONGO_DB": "evoting_test",
    "BLOCKCHAIN_RPC_URL": "eth-tester",
    "CONTRACT_ADDRESS": "",
    "ADMIN_USERNAME": "admin",
    "ADMIN_PASSWORD": "Admin@12345",
    "JWT_SECRET": "test-secret-key-that-is-long-enough-1234567890",
    # most tests skip the forced first-login password change; test_accounts.py turns it on
    "FORCE_ADMIN_PASSWORD_CHANGE": "false",
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db as db_module  # noqa: E402
from app import ratelimit  # noqa: E402
from app.config import get_settings  # noqa: E402

get_settings.cache_clear()


@pytest.fixture()
def client():
    db_module.reset_client()
    ratelimit.reset()
    from app.main import app
    with TestClient(app) as c:
        yield c
    db_module.reset_client()
    ratelimit.reset()


def login(client, username, password):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def admin_headers(client):
    return login(client, "admin", "Admin@12345")


@pytest.fixture()
def open_election(client, admin_headers):
    """Two candidates, election open, two voters (alice, bob)."""
    for name in ("Candidate A", "Candidate B"):
        assert client.post("/api/admin/candidates", json={"name": name}, headers=admin_headers).status_code == 201
    for u in ("alice", "bob"):
        r = client.post("/api/admin/users", headers=admin_headers,
                        json={"username": u, "password": "Password@123", "role": "voter",
                              "must_change_password": False})
        assert r.status_code == 201, r.text
    assert client.post("/api/admin/election/open", headers=admin_headers).status_code == 200
    return {
        "alice": login(client, "alice", "Password@123"),
        "bob": login(client, "bob", "Password@123"),
    }
