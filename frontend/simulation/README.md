# 3D simulation of the five scenarios

An interactive 3D explanation of the five test scenarios of the Scrutin prototype (report, sections 3 and 8).
A polling room stands in for the system: sign-in desk (authentication), voting booths (web client),
API server, blockchain wall, MongoDB archive and security log. Data travels between them as paper slips.

| # | Scenario | Outcome shown | Link |
|---|----------|---------------|------|
| 1 | Normal vote | 201, signed receipt | `#normal-vote` |
| 2 | Unauthenticated user refused | 401, `AUTH_REJECTED` / `LOGIN_FAILED` | `#unauthenticated` |
| 3 | Double vote blocked | 409 from the smart contract, `DOUBLE_VOTE_BLOCKED` | `#double-vote` |
| 4 | Tampering detected | 409, `INTEGRITY_VIOLATION`, 1 falsified receipt out of 3 | `#tampering` |
| 5 | Admin access denied | 403, `ACCESS_DENIED` | `#admin-denied` |

## Run it

It is part of the web client, so both quick starts in the root README serve it at `/simulation/`.
On its own, from the repository root:

```
python -m http.server --directory frontend 8000
```

then open http://localhost:8000/simulation/. It has to be served over HTTP: opened straight from disk,
the browser will not load the model file and the room falls back to hand-built figures and furniture.

The page opens in French; the EN button switches language.

## Controls

- Play/Pause (Space), previous/next step (left/right arrow keys or the Étape buttons), the scrubber, speed.
- Drag to orbit, scroll to zoom, "Recentrer la vue" to reset.
- Click the screenshot in the side panel to enlarge it; Escape closes it.

## What is real and what is illustrative

- SHA-256, the HMAC pseudonym and the JWT signature are computed in the browser with demo keys.
- ECDSA signatures, AES-GCM ciphertexts and transaction hashes are placeholders.
- Scenario 4 uses the receipt id, fingerprints and check results from the report's figures 8 to 10.
- Scenario 1 ends with the administrator closing the election and publishing results; that closing
  sequence is an addition, not part of section 8.1 of the report.
- The page never calls the API. Nothing it shows comes from a running election.

## Files

- `index.html`: the whole simulation (WebGL renderer, scenarios, interface). No build step and no
  third-party request: fonts come from `../fonts`, in line with the project's content security policy.
- `models/models.json`: characters and furniture, baked into one file (about 3.9 MB).
- `shots/`: screenshots of the real application, shown beside the matching step.

## Rebuilding the models

Needs Python with numpy. Download the packs listed in `CREDITS.md`, then from the repository root:

```
python scripts/simulation/bake.py "<Animated Men Characters>/FBX" "<Animated Women Characters>/FBX" "<kenney_furniture-kit>/Models/GLTF format" frontend/simulation/models
```

The lists of characters, animations and furniture are at the top of `scripts/simulation/bake.py`.
The character packs ship as FBX; `fbxio.py` reads them directly, so no converter is needed.

## Earlier version

The `hand-built` branch keeps the first version, in which every 3D model is built in the page from
boxes, cylinders and spheres.
