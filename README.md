# Scrutin: 3D polling-room simulation

An interactive 3D simulation of the five test scenarios of the Scrutin e-voting prototype
(report "Sujet 30: système expérimental de vote électronique sécurisé basé sur Blockchain").
A polling room stands in for the system: sign-in desk (authentication), voting booths (web client),
API server, blockchain wall, MongoDB archive and security log. Data travels between them as paper slips.

| # | Scenario | Outcome shown |
|---|----------|---------------|
| 1 | Normal vote | 201, signed receipt |
| 2 | Unauthenticated user refused | 401, `AUTH_REJECTED` / `LOGIN_FAILED` |
| 3 | Double vote blocked | 409 from the smart contract, `DOUBLE_VOTE_BLOCKED` |
| 4 | Tampering detected | 409, `INTEGRITY_VIOLATION`, 1 falsified receipt out of 3 |
| 5 | Admin access denied | 403, `ACCESS_DENIED` |

## Run it

The page loads its models with `fetch`, so it has to be served over HTTP (opening `index.html`
directly from disk falls back to the hand-built figures and furniture):

```
python -m http.server 8000
```

then open http://localhost:8000/. It opens in French; the EN button switches language.

Controls: Play/Pause (Space), previous/next step (arrow keys), the scrubber, speed, drag to orbit,
scroll to zoom. Each scenario has its own link: `#normal-vote`, `#unauthenticated`, `#double-vote`,
`#tampering`, `#admin-denied`.

## What is real and what is illustrative

- SHA-256, the HMAC pseudonym and the JWT signature are computed in the browser with demo keys.
- ECDSA signatures, AES-GCM ciphertexts and transaction hashes are placeholders.
- Scenario 4 uses the receipt id, fingerprints and check results from the report's figures 8 to 10.
- The screenshots in `shots/` are captures of the real system, shown beside the matching step.

## Files

- `index.html`: the whole simulation (renderer, scenarios, interface). No build step, no dependency
  apart from two web fonts loaded from Google Fonts.
- `models/models.json`: characters and furniture, baked into one file.
- `shots/`: screenshots of the real application.
- `tools/`: the scripts that produce `models/models.json` from the downloaded model packs.

## Rebuilding the models

Needs Python with numpy. Download the two packs (see CREDITS.md), then:

```
python tools/bake.py "<Ultimate Animated Character Pack>/glTF" "<kenney_furniture-kit>/Models/GLTF format" models
```

The lists of characters, animations and furniture are at the top of `tools/bake.py`.

## Branches

- `main`: animated characters and furniture from the downloaded packs.
- `hand-built`: the earlier version in which every model is built in the page, kept for reference.
