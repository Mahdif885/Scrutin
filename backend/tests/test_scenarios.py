"""The five mandatory test scenarios from the project specification (Sujet 30)."""
import base64

from app.db import get_db


def events(type_):
    return list(get_db().security_events.find({"type": type_}))


# 1. A correctly authenticated user can perform the operation
def test_authenticated_voter_can_vote(client, open_election):
    r = client.post("/api/vote", json={"candidate_id": 0}, headers=open_election["alice"])
    assert r.status_code == 201, r.text
    receipt = r.json()
    assert receipt["ballot_hash"].startswith("0x") and len(receipt["ballot_hash"]) == 66
    assert receipt["tx_hash"].startswith("0x")
    assert client.get("/api/vote/status", headers=open_election["alice"]).json() == {"has_voted": True}
    # receipt is verifiable against the chain
    v = client.get(f"/api/integrity/receipt/{receipt['receipt_id']}", headers=open_election["alice"])
    assert v.status_code == 200 and v.json()["valid"] is True
    assert events("VOTE_CAST")


# 2. An unauthenticated user is refused
def test_unauthenticated_user_is_refused(client, open_election):
    assert client.post("/api/vote", json={"candidate_id": 0}).status_code == 401
    bad = {"Authorization": "Bearer not-a-real-token"}
    assert client.post("/api/vote", json={"candidate_id": 0}, headers=bad).status_code == 401
    # wrong password is refused too
    r = client.post("/api/auth/login", json={"username": "alice", "password": "wrong"})
    assert r.status_code == 401
    assert events("AUTH_REJECTED") and events("LOGIN_FAILED")


# 3. A second attempt by the same user is blocked (by the smart contract)
def test_double_vote_is_blocked(client, open_election):
    h = open_election["alice"]
    assert client.post("/api/vote", json={"candidate_id": 0}, headers=h).status_code == 201
    r = client.post("/api/vote", json={"candidate_id": 1}, headers=h)
    assert r.status_code == 409
    assert "already voted" in r.json()["detail"]
    assert get_db().receipts.count_documents({}) == 1
    assert events("DOUBLE_VOTE_BLOCKED")


# 4. Modifying a historical transaction triggers an integrity error
def test_tampering_is_detected(client, open_election, admin_headers):
    r1 = client.post("/api/vote", json={"candidate_id": 0}, headers=open_election["alice"]).json()
    r2 = client.post("/api/vote", json={"candidate_id": 1}, headers=open_election["bob"]).json()

    ok = client.get("/api/integrity/verify", headers=admin_headers).json()
    assert ok["valid"] is True and ok["checked"] == 2

    # Attack A: flip a byte of the encrypted ballot stored in MongoDB
    rec = get_db().receipts.find_one({"receipt_id": r1["receipt_id"]})
    ct = bytearray(base64.b64decode(rec["encrypted_ballot"]["ciphertext"]))
    ct[0] ^= 0x01
    get_db().receipts.update_one({"receipt_id": r1["receipt_id"]},
                                 {"$set": {"encrypted_ballot.ciphertext": base64.b64encode(ct).decode()}})
    # Attack B: rewrite the stored hash of another receipt
    get_db().receipts.update_one({"receipt_id": r2["receipt_id"]},
                                 {"$set": {"ballot_hash": "0x" + "ab" * 32}})

    report = client.get("/api/integrity/verify", headers=admin_headers).json()
    assert report["valid"] is False and report["invalid"] == 2
    one = client.get(f"/api/integrity/receipt/{r1['receipt_id']}", headers=admin_headers)
    assert one.status_code == 409
    assert events("INTEGRITY_VIOLATION")


# 5. A user with insufficient rights cannot reach admin features
def test_voter_cannot_access_admin(client, open_election):
    h = open_election["alice"]
    assert client.get("/api/admin/users", headers=h).status_code == 403
    assert client.post("/api/admin/election/close", headers=h).status_code == 403
    assert client.post("/api/admin/users", headers=h,
                       json={"username": "mallory", "password": "Password@123", "role": "admin"}).status_code == 403
    assert client.get("/api/admin/security-events", headers=h).status_code == 403
    assert len(events("ACCESS_DENIED")) == 4
