# Secure Blockchain E-Voting — Experimental Prototype (Sujet 30)

> **Academic use only.** This system exists to study authentication, access control,
> transaction integrity and double-vote prevention. It is not meant for real elections.

A 4-layer platform that combines **Blockchain + Smart Contract**, **cryptography**
(SHA-256, HMAC, ECDSA signatures, AES-256-GCM, bcrypt), a **secured FastAPI API** with
role-based access control, **MongoDB** and a **web client** with voter, admin and
integrity interfaces.

```
 Web client (nginx :8080)          index.html · admin.html · verify.html · simulation/
        │  HTTPS/JSON + JWT
 FastAPI server (:8000)            auth · RBAC · crypto · security log · web3
        │                    │
 MongoDB (:27017)            Ethereum node — Anvil (:8545)
 users, encrypted ballots,   Voting.sol: election state, candidates,
 receipts, security events   one-vote-per-identity, SHA-256 ballot hashes
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full design and the vote sequence.

## Project layout

```
blockchain/        Voting.sol, solc-js compile script, build/Voting.json (ABI + bytecode)
backend/app/       FastAPI: config, db, crypto, security (JWT/RBAC), audit, blockchain, routers/
backend/tests/     pytest: the 5 mandatory scenarios + extra security tests
frontend/          static web client (HTML/CSS/JS) + nginx config
frontend/simulation/  3D simulation of the 5 scenarios (see below)
scripts/           generate_keys.py · seed_demo.py · dev_server.py · simulation/ (model baking)
docs/              architecture, crypto notes, work plan
.github/workflows/ CI: compile contract → lint + tests → docker build
```

## Quick start

### Option A — offline demo (no Docker, ~1 minute)
In-memory MongoDB (mongomock) + in-process blockchain (eth-tester), demo data seeded.

```bash
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python ../scripts/dev_server.py
```
Open http://localhost:8000 — `admin / Admin@12345`, voters `voter1`…`voter5 / Password@123`.

### Option B — full stack with Docker
```bash
python scripts/generate_keys.py > .env      # fresh secrets (needs: pip install eth-account)
docker compose up --build
python scripts/seed_demo.py --url http://localhost:8000   # optional demo data (use your BACKEND_PORT)
```
On a fresh database the `admin` account must replace its initial password (`Admin@12345`)
at its first sign-in, in the web page or when `seed_demo.py` asks for it. Demo voters
(`voter1`…`voter5` / `Password@123`) are created without a forced change.
- Web client: http://localhost:8080 (or the FRONTEND_PORT set in .env)
- API docs (Swagger): http://localhost:8000/docs
- Reset everything: `docker compose down -v`

### Recompile the smart contract (after editing Voting.sol)
```bash
cd blockchain && npm install && npm run compile   # writes build/Voting.json
```

## 3D simulation of the five scenarios

`frontend/simulation/` is a self-contained page that plays the five mandatory scenarios in a 3D polling
room: the sign-in desk stands for authentication, the booths for the web client, and the server, the
blockchain, MongoDB and the security log are stations that requests travel between. Each step shows the
matching screenshot of the real application and the values involved (hashes, tokens, responses).

- With either quick start it is served alongside the web client: open the **Simulation 3D** link in the
  navigation, or go to `/simulation/` (http://localhost:8000/simulation/ offline, http://localhost:8080/simulation/ with Docker).
- It needs no account and never calls the API: it is an explanation, not a client. SHA-256, the HMAC
  pseudonym and the JWT signature are computed in the browser with demo keys; signatures, ciphertexts
  and transaction hashes are placeholders.
- It also runs on its own: `python -m http.server --directory frontend 8000`, then http://localhost:8000/simulation/.

Details, controls and how the 3D models are built: [frontend/simulation/README.md](frontend/simulation/README.md).
Model credits (CC0): [CREDITS.md](CREDITS.md).

## Tests

```bash
cd backend && pytest -v
```

| # | Required scenario (spec) | Test | Expected |
|---|---|---|---|
| 1 | Authenticated user performs the operation | `test_authenticated_voter_can_vote` | 201 + signed receipt, verifiable on-chain |
| 2 | Unauthenticated user is refused | `test_unauthenticated_user_is_refused` | 401, `AUTH_REJECTED` logged |
| 3 | Second attempt by the same user is blocked | `test_double_vote_is_blocked` | 409 from the smart contract (`AlreadyVoted`), `DOUBLE_VOTE_BLOCKED` logged |
| 4 | Modifying a historical transaction → integrity error | `test_tampering_is_detected` | verification reports `TAMPERED`, 409, `INTEGRITY_VIOLATION` logged |
| 5 | Insufficient rights → no admin access | `test_voter_cannot_access_admin` | 403, `ACCESS_DENIED` logged |

Extra tests (24 in total, about 94% of the backend code covered):

| File | What it proves |
|---|---|
| `test_security_extras.py` | account lockout after 5 failures, contract rejects unknown candidate / closed election, results hidden while open, security-log hash chain detects edits, crypto primitives |
| `test_accounts.py` | default admin password must be changed, users change the admin-chosen password, password policy, old sessions revoked after a change, per-IP rate limit (429) |
| `test_contract.py` | the smart contract alone (no API): only the owner can write, election stages, one vote per identity, unknown candidate, duplicate ballot, failed vote changes nothing, records / tally / events |

## API overview

| Method | Path | Role |
|---|---|---|
| POST | `/api/auth/login` | public |
| GET | `/api/auth/me` · POST `/api/auth/change-password` | any authenticated |
| GET | `/api/election` | any authenticated (vote counts only for admin or once closed) |
| GET | `/api/vote/status` · POST `/api/vote` | voter |
| GET | `/api/integrity/verify` · `/api/integrity/receipt/{id}` | any authenticated |
| GET/POST | `/api/admin/users` | admin |
| POST | `/api/admin/candidates` · `/election/open` · `/election/close` | admin |
| GET | `/api/admin/results` · `/security-events` · `/security-events/verify` | admin |

## Default credentials & secrets

The defaults in `config.py` / `.env.example` are **for development only**. Always generate
a fresh `.env` with `scripts/generate_keys.py`. The bootstrap admin is forced to replace
`ADMIN_PASSWORD` at its first sign-in (`FORCE_ADMIN_PASSWORD_CHANGE=true`).

Account security summary:
- Passwords: bcrypt (cost 12); policy = 10+ characters, 3 of 4 character types, must not contain the username.
- Accounts created by an admin must change their password at first sign-in (optional per user).
- Changing a password revokes every token issued before (`token_version` in the JWT).
- Brute force: account lockout (5 failures, 15 min) + per-IP rate limit (10 attempts / 5 min, HTTP 429).
