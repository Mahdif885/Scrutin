import secrets
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pymongo.errors import DuplicateKeyError

from .. import audit, crypto
from ..blockchain import ContractRevert, get_chain
from ..db import get_db
from ..schemas import VoteIn, VoteReceipt
from ..security import ROLE_ADMIN, ROLE_VOTER, client_ip, get_current_user, require_role

router = APIRouter(prefix="/api", tags=["vote"])


@router.get("/election")
def election(user: dict = Depends(get_current_user)):
    chain = get_chain()
    info = chain.info()
    cands = chain.candidates()
    if info["state"] != "Closed" and user["role"] != ROLE_ADMIN:
        for c in cands:
            c.pop("votes")  # no partial results while voting is open
    return {**info, "candidates": cands}


@router.get("/vote/status")
def vote_status(user: dict = Depends(require_role(ROLE_VOTER))):
    return {"has_voted": get_chain().has_voted(crypto.voter_pseudonym(user["user_id"]))}


@router.post("/vote", response_model=VoteReceipt, status_code=status.HTTP_201_CREATED)
def cast_vote(body: VoteIn, request: Request, user: dict = Depends(require_role(ROLE_VOTER))):
    chain = get_chain()
    ip = client_ip(request)
    voter_hash = crypto.voter_pseudonym(user["user_id"])

    # 1. Build the canonical ballot and its SHA-256 fingerprint
    ballot = {
        "contract": chain.contract.address,
        "candidate_id": body.candidate_id,
        "voter_hash": voter_hash,
        "nonce": secrets.token_hex(16),        # makes every ballot hash unique
        "timestamp": datetime.now(UTC).isoformat(),
    }
    plaintext = crypto.canonical_json(ballot)
    ballot_hash = crypto.sha256_hex(plaintext)

    # 2. Smart contract applies the rules (state, candidate, ONE vote per identity)
    try:
        tx = chain.cast_vote(voter_hash, body.candidate_id, ballot_hash)
    except ContractRevert as exc:
        if exc.error == "AlreadyVoted":
            audit.log_event(audit.DOUBLE_VOTE_BLOCKED, severity="CRITICAL", username=user["username"], ip=ip,
                            details={"voter_hash": voter_hash})
            raise HTTPException(status.HTTP_409_CONFLICT, "This identity has already voted") from None
        audit.log_event(audit.VOTE_REJECTED, severity="WARNING", username=user["username"], ip=ip,
                        details={"reason": exc.error})
        code = status.HTTP_400_BAD_REQUEST if exc.error == "InvalidCandidate" else status.HTTP_409_CONFLICT
        raise HTTPException(code, f"Vote rejected by smart contract: {exc.error}") from exc

    # 3. Sign + encrypt, then store the receipt off-chain (MongoDB)
    receipt = {
        "receipt_id": str(uuid.uuid4()),
        "voter_hash": voter_hash,
        "ballot_hash": ballot_hash,
        "encrypted_ballot": crypto.encrypt(plaintext),
        "signature": crypto.sign_hash(ballot_hash),
        "signer": crypto.signer_address(),
        "tx_hash": tx["tx_hash"],
        "block_number": tx["block_number"],
        "record_index": tx["record_index"],
        "created_at": datetime.now(UTC),
    }
    try:
        get_db().receipts.insert_one(dict(receipt))
    except DuplicateKeyError:  # second barrier, should never happen after the contract check
        raise HTTPException(status.HTTP_409_CONFLICT, "This identity has already voted") from None
    get_db().users.update_one({"user_id": user["user_id"]}, {"$set": {"has_voted": True}})

    audit.log_event(audit.VOTE_CAST, username=user["username"], ip=ip,
                    details={"receipt_id": receipt["receipt_id"], "tx_hash": tx["tx_hash"]})
    return VoteReceipt(**receipt)
