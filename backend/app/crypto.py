"""Cryptographic primitives studied in the project.

* SHA-256          -> ballot fingerprint written on-chain, audit-log hash chain
* HMAC-SHA256      -> pseudonymous voter identity (no personal data on-chain)
* ECDSA secp256k1  -> server digital signature on every ballot receipt
* AES-256-GCM      -> authenticated encryption of ballots stored in MongoDB
* bcrypt           -> password hashing (see security.py)
"""
import base64
import hashlib
import hmac
import json
import os
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from eth_account import Account
from eth_account.messages import encode_defunct

from .config import get_settings


# ------------------------------------------------------------------ hashing
def canonical_json(data: dict[str, Any]) -> bytes:
    """Deterministic serialisation so the same ballot always gives the same hash."""
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def sha256_hex(data: bytes) -> str:
    return "0x" + hashlib.sha256(data).hexdigest()


def voter_pseudonym(user_id: str) -> str:
    """bytes32 identity used on-chain: HMAC-SHA256(pepper, user_id)."""
    key = get_settings().voter_pepper.encode()
    return "0x" + hmac.new(key, user_id.encode(), hashlib.sha256).hexdigest()


# --------------------------------------------------------------- encryption
def _aes_key() -> bytes:
    key = base64.b64decode(get_settings().ballot_enc_key)
    if len(key) != 32:
        raise ValueError("BALLOT_ENC_KEY must be 32 bytes (base64)")
    return key


def encrypt(plaintext: bytes, aad: bytes = b"evoting-ballot-v1") -> dict[str, str]:
    nonce = os.urandom(12)
    ct = AESGCM(_aes_key()).encrypt(nonce, plaintext, aad)
    return {
        "alg": "AES-256-GCM",
        "nonce": base64.b64encode(nonce).decode(),
        "ciphertext": base64.b64encode(ct).decode(),
    }


def decrypt(blob: dict[str, str], aad: bytes = b"evoting-ballot-v1") -> bytes:
    """Raises cryptography.exceptions.InvalidTag if the ciphertext was modified."""
    return AESGCM(_aes_key()).decrypt(base64.b64decode(blob["nonce"]), base64.b64decode(blob["ciphertext"]), aad)


# --------------------------------------------------------------- signatures
def signer_address() -> str:
    return Account.from_key(get_settings().signing_private_key).address


def sign_hash(hex_hash: str) -> str:
    msg = encode_defunct(hexstr=hex_hash)
    return "0x" + Account.sign_message(msg, get_settings().signing_private_key).signature.hex().removeprefix("0x")


def verify_signature(hex_hash: str, signature: str, expected_address: str | None = None) -> bool:
    try:
        recovered = Account.recover_message(encode_defunct(hexstr=hex_hash), signature=signature)
    except Exception:
        return False
    return recovered.lower() == (expected_address or signer_address()).lower()
