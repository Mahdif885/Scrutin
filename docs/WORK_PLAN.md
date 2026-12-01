# Work plan

## Done: initial preparation
- [x] Repository structure, Docker Compose (MongoDB, Anvil, FastAPI, nginx), CI pipeline
- [x] `Voting.sol` smart contract + compile script + committed ABI/bytecode
- [x] FastAPI: login with lockout, JWT, RBAC, vote relay, admin endpoints, integrity endpoints
- [x] Cryptography module: SHA-256, HMAC pseudonyms, ECDSA receipts, AES-256-GCM, bcrypt
- [x] Hash-chained security event journal
- [x] Web client: voter, admin and integrity interfaces
- [x] pytest suite covering the 5 required scenarios (+ 5 extra tests)

## Done: UI and environment
- [x] Redesigned interface ("Scrutin"), self-hosted fonts, light/dark, mobile
- [x] Interface fully in French (API stays in English; errors translated in the client)
- [x] Visual hash fingerprints on receipt / verify / audit pages (avalanche: 1 changed character = different strip)
- [x] Sign-in redirect with reason + return to the requested page (expired session, admin-only page)
- [x] Real client IP in the security log (uvicorn `--proxy-headers` behind nginx)
- [x] Windows fixes: no C++ build tools needed (`requirements-dev.txt`), configurable host ports in `.env`
- [x] `seed_demo.py` waits for the backend to be ready

## Done: step 1, evidence of the 5 scenarios (2 Nov 2026)
Screenshots taken on the full Docker stack (MongoDB 7 + Anvil + FastAPI + nginx):

| # | Scenario | Evidence |
|---|---|---|
| 1 | Authenticated voter votes | 01-connexion, 02-bulletin, 03-recu, 04-verification-valide |
| 2 | Unauthenticated user refused | 05-non-authentifie-401, 06-mauvais-mot-de-passe |
| 3 | Second vote blocked by the smart contract | 07-double-vote-409, 08-deja-vote |
| 4 | Tampering detected (receipt `830bc7a2…` edited in MongoDB Compass) | 10-compass-avant, 11-compass-modification, 12-falsification-detectee, 13-audit-complet |
| 5 | Voter refused from admin features | 09-acces-refuse-403 |
| — | Admin view, security log, tests, containers | 14-admin-tableau, 15-journal-critiques, 16-journal-integre, 17-pytest (10/10), 18-docker |

Optional polish before the report: retake 12/13 after the fingerprint fix so the two strips visibly differ,
15 with the "Critiques" filter, and crop 05/07/09 to include the `POST /api/vote` / padlock line.

## Done: step 2, security improvements (3 Nov 2026)
- [x] Password change (`POST /api/auth/change-password`) with a server-side policy and live rule checklist in the UI
- [x] Default admin password must be changed at first sign-in; admin-created users choose their own password
- [x] Changing a password revokes all older sessions (`token_version` in the JWT)
- [x] Per-IP rate limit on sign-in and password change (10 / 5 min, HTTP 429), logged as `RATE_LIMITED`
- [x] Direct smart-contract tests (`tests/test_contract.py`, 7 tests)
- [x] Tests: 24 passing, about 94% backend coverage

## Next steps
- [ ] Step 3: report in French (architecture, vote flow, crypto study, threat model, tests, DevOps, limits)
- [ ] Step 4: presentation + 5-minute demo script
- [ ] Step 5: push to GitHub, check the CI pipeline runs, `.env` never committed
