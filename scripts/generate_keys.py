"""Key management helper: generates fresh secrets for the .env file.

    python scripts/generate_keys.py > .env

Keys produced:
  JWT_SECRET           HMAC key for JWT access tokens (HS256)
  VOTER_PEPPER         HMAC-SHA256 key that turns user IDs into on-chain pseudonyms
  BALLOT_ENC_KEY       AES-256-GCM key encrypting ballots stored in MongoDB
  SIGNING_PRIVATE_KEY  secp256k1 key signing every ballot receipt (ECDSA)
"""
import base64
import secrets
from pathlib import Path

from eth_account import Account

template = (Path(__file__).resolve().parents[1] / ".env.example").read_text()
acct = Account.create()
values = {
    "JWT_SECRET": secrets.token_urlsafe(48),
    "VOTER_PEPPER": secrets.token_urlsafe(32),
    "BALLOT_ENC_KEY": base64.b64encode(secrets.token_bytes(32)).decode(),
    "SIGNING_PRIVATE_KEY": "0x" + acct.key.hex().removeprefix("0x"),
}
out = []
for line in template.splitlines():
    key = line.split("=", 1)[0]
    out.append(f"{key}={values[key]}" if key in values and not line.startswith("#") else line)
print("\n".join(out))
print(f"# Signing key public address (publish it so anyone can verify receipts): {acct.address}")
