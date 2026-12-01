"""Integrity verification: MongoDB receipts  <->  Blockchain records.

For each receipt we check:
  1. AES-GCM decryption succeeds (ciphertext not modified)
  2. SHA-256(decrypted ballot) == stored ballot_hash
  3. stored ballot_hash == ballot_hash written in the smart contract
  4. stored voter_hash  == voter_hash written in the smart contract
  5. ECDSA signature on ballot_hash is valid and from the server key
Plus a global check: on-chain tally == tally recomputed from MongoDB.
"""
import json
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Request, status

from .. import audit, crypto
from ..blockchain import get_chain
from ..db import get_db
from ..security import client_ip, get_current_user

router = APIRouter(prefix="/api/integrity", tags=["integrity"])


def verify_receipt(rec: dict, chain) -> dict:
    errors: list[str] = []
    checks = {"decrypt": True, "hash": True, "chain": True, "signature": True}
    ballot = None
    onchain_hash = None
    try:
        plaintext = crypto.decrypt(rec["encrypted_ballot"])
        ballot = json.loads(plaintext)
        if crypto.sha256_hex(plaintext) != rec["ballot_hash"]:
            checks["hash"] = False
            errors.append("SHA-256 of decrypted ballot does not match stored ballot_hash")
        if ballot.get("voter_hash") != rec["voter_hash"]:
            checks["hash"] = False
            errors.append("voter_hash inside ballot does not match receipt")
    except Exception:
        checks["decrypt"] = checks["hash"] = False
        errors.append("Encrypted ballot was modified (AES-GCM authentication failed)")

    try:
        onchain = chain.get_record(rec["record_index"])
        onchain_hash = onchain["ballot_hash"]
        if onchain["ballot_hash"] != rec["ballot_hash"]:
            checks["chain"] = False
            errors.append("ballot_hash differs from the value recorded on the blockchain")
        if onchain["voter_hash"] != rec["voter_hash"]:
            checks["chain"] = False
            errors.append("voter_hash differs from the value recorded on the blockchain")
    except Exception:
        checks["chain"] = False
        errors.append("No matching record on the blockchain")

    if not crypto.verify_signature(rec["ballot_hash"], rec["signature"], rec.get("signer")) \
            or rec.get("signer", "").lower() != crypto.signer_address().lower():
        checks["signature"] = False
        errors.append("Invalid digital signature")

    return {
        "receipt_id": rec["receipt_id"],
        "record_index": rec["record_index"],
        "tx_hash": rec["tx_hash"],
        "block_number": rec.get("block_number"),
        "ballot_hash": rec["ballot_hash"],          # copy stored in MongoDB
        "onchain_ballot_hash": onchain_hash,        # copy written in the smart contract
        "valid": not errors,
        "checks": checks,
        "errors": errors,
        "candidate_id": ballot.get("candidate_id") if ballot and not errors else None,
    }


@router.get("/verify")
def verify_all(request: Request, user: dict = Depends(get_current_user)):
    chain = get_chain()
    results = [verify_receipt(r, chain) for r in get_db().receipts.find({}, {"_id": 0})]

    onchain_tally = {c["id"]: c["votes"] for c in chain.candidates()}
    offchain_tally = Counter(r["candidate_id"] for r in results if r["valid"])
    tally_ok = all(offchain_tally.get(cid, 0) == n for cid, n in onchain_tally.items())
    count_ok = chain.record_count() == len(results)

    invalid = [r for r in results if not r["valid"]]
    report = {
        "valid": not invalid and tally_ok and count_ok,
        "checked": len(results),
        "invalid": len(invalid),
        "onchain_records": chain.record_count(),
        "record_count_matches": count_ok,
        "tally_matches": tally_ok,
        "receipts": [{k: v for k, v in r.items() if k != "candidate_id"} for r in results],
    }
    if report["valid"]:
        audit.log_event(audit.INTEGRITY_CHECK, username=user["username"], ip=client_ip(request),
                        details={"checked": len(results)})
    else:
        audit.log_event(audit.INTEGRITY_VIOLATION, severity="CRITICAL", username=user["username"],
                        ip=client_ip(request),
                        details={"invalid_receipts": [r["receipt_id"] for r in invalid],
                                 "tally_matches": tally_ok, "record_count_matches": count_ok})
    return report


@router.get("/receipt/{receipt_id}")
def verify_one(receipt_id: str, request: Request, user: dict = Depends(get_current_user)):
    rec = get_db().receipts.find_one({"receipt_id": receipt_id}, {"_id": 0})
    if not rec:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Receipt not found")
    result = verify_receipt(rec, get_chain())
    result.pop("candidate_id")
    if not result["valid"]:
        audit.log_event(audit.INTEGRITY_VIOLATION, severity="CRITICAL", username=user["username"],
                        ip=client_ip(request), details={"receipt_id": receipt_id, "errors": result["errors"]})
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"message": "Integrity violation", **result})
    return result
