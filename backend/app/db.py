"""MongoDB access: users, ballot receipts, security events, app config."""
from pymongo import ASCENDING, MongoClient
from pymongo.database import Database

from .config import get_settings

_client = None


def get_client():
    global _client
    if _client is None:
        uri = get_settings().mongo_uri
        if uri.startswith("mongomock://"):
            import mongomock  # test / offline mode
            _client = mongomock.MongoClient()
        else:
            _client = MongoClient(uri, serverSelectionTimeoutMS=5000, tz_aware=True)
    return _client


def get_db() -> Database:
    return get_client()[get_settings().mongo_db]


def reset_client() -> None:
    """Used by tests to start from an empty database."""
    global _client
    _client = None


def init_indexes(db: Database) -> None:
    db.users.create_index([("username", ASCENDING)], unique=True)
    db.receipts.create_index([("receipt_id", ASCENDING)], unique=True)
    db.receipts.create_index([("voter_hash", ASCENDING)], unique=True)
    db.security_events.create_index([("seq", ASCENDING)], unique=True)
