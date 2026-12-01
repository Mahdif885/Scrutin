"""Additional checks: lockout, contract rules, audit-log hash chain, crypto helpers."""
from app import crypto
from app.db import get_db


def test_account_lockout_after_failed_logins(client, open_election):
    for _ in range(5):
        client.post("/api/auth/login", json={"username": "bob", "password": "nope"})
    r = client.post("/api/auth/login", json={"username": "bob", "password": "Password@123"})
    assert r.status_code == 423
    assert get_db().security_events.find_one({"type": "ACCOUNT_LOCKED"})


def test_contract_rejects_invalid_candidate_and_closed_election(client, open_election, admin_headers):
    assert client.post("/api/vote", json={"candidate_id": 99}, headers=open_election["alice"]).status_code == 400
    assert client.post("/api/admin/election/close", headers=admin_headers).status_code == 200
    r = client.post("/api/vote", json={"candidate_id": 0}, headers=open_election["bob"])
    assert r.status_code == 409 and "InvalidState" in r.json()["detail"]


def test_results_hidden_while_open(client, open_election, admin_headers):
    voter_view = client.get("/api/election", headers=open_election["alice"]).json()
    assert all("votes" not in c for c in voter_view["candidates"])
    admin_view = client.get("/api/election", headers=admin_headers).json()
    assert all("votes" in c for c in admin_view["candidates"])


def test_security_log_hash_chain_detects_edits(client, open_election, admin_headers):
    assert client.get("/api/admin/security-events/verify", headers=admin_headers).json()["valid"] is True
    get_db().security_events.update_one({"seq": 2}, {"$set": {"username": "someone-else"}})
    res = client.get("/api/admin/security-events/verify", headers=admin_headers).json()
    assert res["valid"] is False and res["broken_at_seq"] == 2


def test_crypto_primitives():
    h = crypto.sha256_hex(b"abc")
    assert h == "0xba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    sig = crypto.sign_hash(h)
    assert crypto.verify_signature(h, sig)
    assert not crypto.verify_signature("0x" + "00" * 32, sig)
    blob = crypto.encrypt(b"secret ballot")
    assert crypto.decrypt(blob) == b"secret ballot"
    assert crypto.voter_pseudonym("u1") == crypto.voter_pseudonym("u1") != crypto.voter_pseudonym("u2")
