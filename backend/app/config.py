"""Application settings, loaded from environment variables / .env file."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Secure Blockchain E-Voting (academic prototype)"
    environment: str = "dev"

    # --- MongoDB ("mongomock://" = in-memory, used by tests) ---
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db: str = "evoting"

    # --- Blockchain ("eth-tester" = in-process chain, used by tests) ---
    blockchain_rpc_url: str = "http://localhost:8545"
    contract_artifact: str = str(ROOT / "blockchain" / "build" / "Voting.json")
    contract_address: str = ""          # empty -> deploy on startup
    election_name: str = "Élection expérimentale 2026"

    # --- Authentication ---
    jwt_secret: str = "CHANGE_ME_jwt_secret_at_least_32_bytes_long!!"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 30
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    # Per-IP rate limit on sign-in / password change (sliding window)
    login_rate_limit: int = 10
    login_rate_window_seconds: int = 300
    # Password policy
    password_min_length: int = 10

    # --- Key management (see scripts/generate_keys.py) ---
    # HMAC key used to derive the pseudonymous on-chain voter identity
    voter_pepper: str = "CHANGE_ME_voter_pepper"
    # AES-256-GCM key (base64, 32 bytes) used to encrypt ballots in MongoDB
    ballot_enc_key: str = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
    # secp256k1 private key used to digitally sign ballot receipts
    signing_private_key: str = "0x" + "11" * 32

    # --- Bootstrap admin ---
    admin_username: str = "admin"
    admin_password: str = "Admin@12345"
    # Force the bootstrap admin to replace this initial password at first sign-in
    force_admin_password_change: bool = True

    cors_origins: str = "http://localhost:8080,http://127.0.0.1:8080"


@lru_cache
def get_settings() -> Settings:
    return Settings()
