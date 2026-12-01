"""Step 2 security features: forced password change, password policy,
session revocation and per-IP rate limiting on sign-in."""
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import get_db


def events(type_):
    return list(get_db().security_events.find({"type": type_}))


def change(client, headers, current, new):
    return client.post("/api/auth/change-password", headers=headers,
                       json={"current_password": current, "new_password": new})


@pytest.fixture()
def forced(monkeypatch):
    monkeypatch.setattr(get_settings(), "force_admin_password_change", True)


# ---------------------------------------------------------- forced change
def test_default_admin_password_must_be_changed(forced, client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@12345"})
    assert r.status_code == 200 and r.json()["must_change_password"] is True
    old = {"Authorization": f"Bearer {r.json()['access_token']}"}

    # every other endpoint is blocked until the password is replaced
    blocked = client.get("/api/admin/users", headers=old)
    assert blocked.status_code == 403 and blocked.json()["detail"] == "Password change required"
    assert client.get("/api/auth/me", headers=old).json()["must_change_password"] is True

    r = change(client, old, "Admin@12345", "N3w-Adm1n-Passw0rd")
    assert r.status_code == 200 and r.json()["must_change_password"] is False
    new = {"Authorization": f"Bearer {r.json()['access_token']}"}

    assert client.get("/api/admin/users", headers=new).status_code == 200
    # the token issued before the change is revoked
    assert client.get("/api/admin/users", headers=old).status_code == 401
    assert events("PASSWORD_CHANGED")

    # a restart does not force the change again: the default password is gone
    from app.main import app
    with TestClient(app) as again:
        r = again.post("/api/auth/login", json={"username": "admin", "password": "N3w-Adm1n-Passw0rd"})
        assert r.json()["must_change_password"] is False


def test_new_user_changes_admin_chosen_password(client, admin_headers):
    client.post("/api/admin/candidates", json={"name": "A"}, headers=admin_headers)
    client.post("/api/admin/election/open", headers=admin_headers)
    r = client.post("/api/admin/users", headers=admin_headers,
                    json={"username": "carol", "password": "Initial-Pass1"})
    assert r.status_code == 201

    r = client.post("/api/auth/login", json={"username": "carol", "password": "Initial-Pass1"})
    assert r.json()["must_change_password"] is True
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.post("/api/vote", json={"candidate_id": 0}, headers=h).status_code == 403

    h = {"Authorization": f"Bearer {change(client, h, 'Initial-Pass1', 'My-Own-Pass9!').json()['access_token']}"}
    assert client.post("/api/vote", json={"candidate_id": 0}, headers=h).status_code == 201


# ---------------------------------------------------------- password rules
@pytest.mark.parametrize("bad, message", [
    ("Sh0rt!", "at least 10 characters"),
    ("alllowercaseletters", "at least 3 of"),
    ("dave-Password1", "must not contain the username"),
])
def test_password_policy_on_user_creation(client, admin_headers, bad, message):
    r = client.post("/api/admin/users", headers=admin_headers, json={"username": "dave", "password": bad})
    assert r.status_code == 422 and message in r.json()["detail"]


def test_change_password_rejections(client, open_election):
    h = open_election["alice"]
    assert change(client, h, "wrong-current", "Another-Pass9").status_code == 401
    assert change(client, h, "Password@123", "Password@123").status_code == 422
    assert change(client, h, "Password@123", "weakpassword").status_code == 422
    assert len(events("PASSWORD_CHANGE_FAILED")) == 3


# ---------------------------------------------------------- rate limiting
def test_login_rate_limited_per_ip(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "login_rate_limit", 3)
    for _ in range(3):
        assert client.post("/api/auth/login", json={"username": "ghost", "password": "x"}).status_code == 401
    r = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@12345"})
    assert r.status_code == 429                      # even correct credentials wait
    assert int(r.headers["Retry-After"]) > 0
    assert events("RATE_LIMITED")
