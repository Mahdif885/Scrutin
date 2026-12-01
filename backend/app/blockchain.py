"""Web3 bridge between FastAPI and the Voting smart contract."""
import ast
import json
import logging
import re
from pathlib import Path
from typing import Any

from eth_utils import keccak
from web3 import Web3
from web3.exceptions import ContractCustomError, ContractLogicError

from .config import get_settings

try:  # only present when the eth-tester extra is installed (tests / offline mode)
    from eth_tester.exceptions import TransactionFailed
except ImportError:  # pragma: no cover
    class TransactionFailed(Exception):
        pass

log = logging.getLogger(__name__)
STATES = ["Setup", "Open", "Closed"]


class ContractRevert(Exception):
    """Raised when the smart contract rejects an operation (business rule)."""

    def __init__(self, error: str, raw: str | None = None):
        super().__init__(error)
        self.error = error
        self.raw = raw


class BlockchainService:
    def __init__(self, w3: Web3, artifact_path: str):
        self.w3 = w3
        artifact = json.loads(Path(artifact_path).read_text())
        self.abi = artifact["abi"]
        self.bytecode = artifact["bytecode"]
        self.account = w3.eth.accounts[0]  # unlocked dev account (Anvil / eth-tester)
        self.contract = None
        # selector -> error name, to translate custom-error reverts
        self._errors = {}
        for item in self.abi:
            if item["type"] == "error":
                sig = f'{item["name"]}({",".join(i["type"] for i in item["inputs"])})'
                self._errors["0x" + keccak(text=sig)[:4].hex()] = item["name"]

    # ------------------------------------------------------------ lifecycle
    @classmethod
    def connect(cls) -> "BlockchainService":
        s = get_settings()
        if s.blockchain_rpc_url == "eth-tester":
            from web3 import EthereumTesterProvider
            w3 = Web3(EthereumTesterProvider())
        else:
            w3 = Web3(Web3.HTTPProvider(s.blockchain_rpc_url, request_kwargs={"timeout": 10}))
        if not w3.is_connected():
            raise RuntimeError(f"Cannot reach blockchain node at {s.blockchain_rpc_url}")
        return cls(w3, s.contract_artifact)

    def attach_or_deploy(self, address: str | None, election_name: str) -> str:
        if address and self.w3.eth.get_code(Web3.to_checksum_address(address)) not in (b"", b"\x00"):
            self.contract = self.w3.eth.contract(address=Web3.to_checksum_address(address), abi=self.abi)
            log.info("Attached to Voting contract at %s", address)
            return self.contract.address
        factory = self.w3.eth.contract(abi=self.abi, bytecode=self.bytecode)
        tx = factory.constructor(election_name).transact({"from": self.account})
        receipt = self.w3.eth.wait_for_transaction_receipt(tx)
        self.contract = self.w3.eth.contract(address=receipt.contractAddress, abi=self.abi)
        log.info("Deployed Voting contract at %s", receipt.contractAddress)
        return receipt.contractAddress

    # -------------------------------------------------------------- helpers
    def _decode(self, exc: Exception) -> ContractRevert:
        """Map revert data (custom error selector) to the Solidity error name."""
        data = getattr(exc, "data", None)
        if not isinstance(data, str):
            # eth-tester reports reverts as "execution reverted: b'...'"
            m = re.search(r"b(['\"]).*\1", str(exc), re.S)
            try:
                data = "0x" + ast.literal_eval(m.group(0)).hex() if m else str(exc)
            except (ValueError, SyntaxError):
                data = str(exc)
        if data[:10] in self._errors:
            return ContractRevert(self._errors[data[:10]], data)
        return ContractRevert(str(exc))

    def _send(self, fn) -> dict[str, Any]:
        """Simulate first (to get a clean revert reason), then transact."""
        try:
            result = fn.call({"from": self.account})
        except (ContractCustomError, ContractLogicError, TransactionFailed) as exc:
            raise self._decode(exc) from exc
        tx_hash = fn.transact({"from": self.account})
        rcpt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        if rcpt.status != 1:
            raise ContractRevert("TransactionFailed")
        return {"tx_hash": "0x" + tx_hash.hex().removeprefix("0x"), "block_number": rcpt.blockNumber, "result": result}

    # ---------------------------------------------------------------- admin
    def add_candidate(self, name: str):
        return self._send(self.contract.functions.addCandidate(name))

    def open_election(self):
        return self._send(self.contract.functions.openElection())

    def close_election(self):
        return self._send(self.contract.functions.closeElection())

    # ----------------------------------------------------------------- vote
    def cast_vote(self, voter_hash: str, candidate_id: int, ballot_hash: str) -> dict[str, Any]:
        out = self._send(self.contract.functions.castVote(
            Web3.to_bytes(hexstr=voter_hash), candidate_id, Web3.to_bytes(hexstr=ballot_hash)))
        out["record_index"] = out.pop("result")
        return out

    # ---------------------------------------------------------------- views
    def state(self) -> str:
        return STATES[self.contract.functions.state().call()]

    def has_voted(self, voter_hash: str) -> bool:
        return self.contract.functions.hasVoted(Web3.to_bytes(hexstr=voter_hash)).call()

    def candidates(self) -> list[dict[str, Any]]:
        n = self.contract.functions.candidateCount().call()
        out = []
        for i in range(n):
            name, votes = self.contract.functions.getCandidate(i).call()
            out.append({"id": i, "name": name, "votes": votes})
        return out

    def record_count(self) -> int:
        return self.contract.functions.recordCount().call()

    def get_record(self, index: int) -> dict[str, Any]:
        voter, ballot, ts = self.contract.functions.getRecord(index).call()
        return {"index": index, "voter_hash": "0x" + voter.hex(), "ballot_hash": "0x" + ballot.hex(), "timestamp": ts}

    def info(self) -> dict[str, Any]:
        return {
            "contract_address": self.contract.address,
            "election_name": self.contract.functions.electionName().call(),
            "state": self.state(),
            "chain_id": self.w3.eth.chain_id,
            "block_number": self.w3.eth.block_number,
            "records": self.record_count(),
        }


_service: BlockchainService | None = None


def get_chain() -> BlockchainService:
    if _service is None:
        raise RuntimeError("Blockchain service not initialised")
    return _service


def set_chain(service: BlockchainService | None) -> None:
    global _service
    _service = service
