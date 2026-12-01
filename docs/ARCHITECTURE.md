# Architecture

## 1. Layers

| Layer | Technology | Responsibility |
|---|---|---|
| Client | HTML/CSS/JS served by nginx | Voter UI (login, ballot, receipt), Admin UI (users, candidates, election state, results, security log), Integrity UI (verify one receipt / full audit) |
| Server | FastAPI (Python 3.12) | Authentication (bcrypt + JWT), RBAC (`voter`, `admin`), cryptography, relaying votes to the contract, security event journal |
| Database | MongoDB 7 | `users`, `receipts` (encrypted ballots + proofs), `security_events` (hash-chained), `app_config` (contract address) |
| Blockchain | Ethereum (Anvil locally), Solidity 0.8.26 | `Voting.sol`: election lifecycle, candidates, **one vote per identity**, immutable SHA-256 ballot fingerprints, on-chain tally |

## 2. Vote sequence

```
Voter ──login──▶ FastAPI: bcrypt check, lockout counter ─▶ JWT (30 min)
Voter ──POST /api/vote {candidate_id} + JWT──▶ FastAPI
  1. get_current_user   → token signature/expiry valid?           else 401 + AUTH_REJECTED
  2. require_role(voter) → role allowed?                           else 403 + ACCESS_DENIED
  3. voter_hash = HMAC-SHA256(VOTER_PEPPER, user_id)               (pseudonym, no PII on-chain)
  4. ballot = {contract, candidate_id, voter_hash, nonce, timestamp}  → canonical JSON
  5. ballot_hash = SHA-256(ballot)
  6. Voting.castVote(voter_hash, candidate_id, ballot_hash)
        contract checks: state == Open, candidate exists, !hasVoted[voter_hash]
        revert AlreadyVoted  → 409 + DOUBLE_VOTE_BLOCKED
  7. signature = ECDSA_secp256k1(SIGNING_PRIVATE_KEY, ballot_hash)
  8. encrypted_ballot = AES-256-GCM(BALLOT_ENC_KEY, ballot)
  9. MongoDB.receipts ← {receipt_id, voter_hash, ballot_hash, encrypted_ballot, signature, tx_hash, record_index}
 10. security_events ← VOTE_CAST ; response = receipt
```

## 3. Integrity verification

For each receipt in MongoDB:

1. AES-GCM decryption succeeds (any bit flip in the ciphertext fails the auth tag)
2. `SHA-256(decrypted ballot) == receipt.ballot_hash`
3. `receipt.ballot_hash == Voting.getRecord(record_index).ballotHash` (on-chain, immutable)
4. `receipt.voter_hash == on-chain voterHash`
5. ECDSA signature recovers to the server's published signing address

Global: number of receipts == `recordCount()` and tally recomputed from decrypted ballots ==
on-chain `voteCount` per candidate. Any failure → `TAMPERED`, HTTP 409, `INTEGRITY_VIOLATION`.

## 4. Cryptography map

| Primitive | Where | Purpose |
|---|---|---|
| bcrypt (cost 12) | `security.py` | password storage |
| HMAC-SHA256 (JWT HS256) | `security.py` | stateless session tokens with expiry |
| HMAC-SHA256 (pepper) | `crypto.voter_pseudonym` | unlinkable on-chain identity |
| SHA-256 | `crypto.sha256_hex`, `audit.py` | ballot fingerprint on-chain; hash chain of the security log |
| ECDSA secp256k1 | `crypto.sign_hash` | non-repudiable receipts |
| AES-256-GCM | `crypto.encrypt/decrypt` | confidentiality + integrity of stored ballots |
| Ethereum tx signatures | Anvil account | authorises the backend as sole contract writer (`onlyOwner`) |

### Key management
- All secrets come from environment variables (`.env`, never committed) — generate with `scripts/generate_keys.py`.
- Separate keys per purpose (JWT, pepper, encryption, signing, blockchain account) so one leak does not compromise everything.
- The signing key's **public address** can be published so anyone can verify receipts.
- Improvement ideas for the report: key rotation with key IDs, HSM/Vault storage, splitting the encryption key (Shamir) between election officials.

## 5. Account security

| Threat | Defence |
|---|---|
| Stolen password database | bcrypt hashes (cost 12, salted) |
| Weak or reused passwords | Policy: 10+ characters, 3 of 4 types (lower, upper, digit, symbol), must not contain the username; checked server-side, shown live in the UI |
| Default credentials left in place | At startup, if the bootstrap admin still uses `ADMIN_PASSWORD`, it is flagged `must_change_password`; every endpoint except `/auth/me` and `/auth/change-password` answers 403 until it is changed |
| Admin knows a user's password | Accounts created by an admin must choose their own password at first sign-in |
| Stolen session token | 30 min expiry; changing the password increments `token_version`, revoking all older tokens (checked on every request) |
| Guessing one account's password | Account lockout: 5 failures, then 15 min |
| Password spraying (many accounts from one client) | Per-IP sliding-window rate limit on sign-in and password change: 10 attempts / 5 min, then HTTP 429 + `Retry-After` |

The rate-limit counters live in memory (one backend instance). With several replicas they would
move to a shared store (Redis, or MongoDB with a TTL index).

## 6. Smart contract guarantees (tested directly in `tests/test_contract.py`)
- Only the deployer account (the backend) can write: `NotOwner` otherwise.
- Stage rules: candidates only in Setup, votes only while Open, no going back.
- One vote per pseudonymous identity (`AlreadyVoted`), valid candidate only (`InvalidCandidate`), each ballot hash recorded once (`DuplicateBallot`).
- A rejected transaction changes nothing (atomic revert); every vote emits a `VoteCast` event.

## 7. Security log
Every event (`LOGIN_SUCCESS`, `LOGIN_FAILED`, `ACCOUNT_LOCKED`, `AUTH_REJECTED`, `ACCESS_DENIED`,
`VOTE_CAST`, `DOUBLE_VOTE_BLOCKED`, `VOTE_REJECTED`, `INTEGRITY_CHECK`, `INTEGRITY_VIOLATION`,
`ADMIN_ACTION`, `PASSWORD_CHANGED`, `PASSWORD_CHANGE_FAILED`, `RATE_LIMITED`) stores `prev_hash` and `hash = SHA-256(event)`. `GET /api/admin/security-events/verify`
replays the chain and returns the first broken sequence number.

## 8. Known limitations (to discuss in the report)
- The server sees `user_id → voter_hash`, so it could link a voter to a ballot; real systems use blind signatures, mix-nets or zk-proofs.
- The candidate ID is passed in clear to the contract (needed for the on-chain tally); a homomorphic tally would hide it.
- Single trusted backend account writes to the chain (permissioned model), and a local single-node chain has no real decentralisation.
- No HTTPS in the local compose setup — add TLS termination in nginx for any deployment.
