"""Direct tests of the Voting smart contract (blockchain/contracts/Voting.sol).

These talk to the contract with web3 on an in-process Ethereum chain (eth-tester),
without FastAPI or MongoDB, so they prove the rules are enforced ON-CHAIN:
even someone bypassing the API cannot break them.
"""
import hashlib

import pytest
from web3 import EthereumTesterProvider, Web3

from app.blockchain import BlockchainService, ContractRevert
from app.config import get_settings


def h(text: str) -> bytes:
    return hashlib.sha256(text.encode()).digest()


@pytest.fixture()
def chain():
    w3 = Web3(EthereumTesterProvider())
    svc = BlockchainService(w3, get_settings().contract_artifact)
    svc.attach_or_deploy(None, "Test election")
    return svc


@pytest.fixture()
def stranger(chain):
    """Any account other than the deployer (owner)."""
    return chain.w3.eth.accounts[1]


def as_stranger(chain, stranger, fn):
    """Call a contract function from a non-owner account; return the decoded error name."""
    with pytest.raises(ContractRevert) as exc:
        try:
            fn.call({"from": stranger})
        except Exception as e:  # noqa: BLE001 - provider-specific revert types
            raise chain._decode(e) from e
    return exc.value.error


def open_with(chain, *names):
    for n in names:
        chain.add_candidate(n)
    chain.open_election()


# ------------------------------------------------------------ deployment
def test_deployment_initial_state(chain):
    c = chain.contract.functions
    assert c.owner().call() == chain.account
    assert c.electionName().call() == "Test election"
    assert chain.state() == "Setup"
    assert c.candidateCount().call() == 0 and c.recordCount().call() == 0


# ------------------------------------------------------------ access control
def test_only_owner_can_write(chain, stranger):
    f = chain.contract.functions
    assert as_stranger(chain, stranger, f.addCandidate("Mallory")) == "NotOwner"
    assert as_stranger(chain, stranger, f.openElection()) == "NotOwner"
    chain.add_candidate("A"); chain.open_election()  # noqa: E702
    assert as_stranger(chain, stranger, f.castVote(h("v1"), 0, h("b1"))) == "NotOwner"
    assert as_stranger(chain, stranger, f.closeElection()) == "NotOwner"


# ------------------------------------------------------------ election lifecycle
def test_lifecycle_rules(chain):
    chain.add_candidate("A")
    with pytest.raises(ContractRevert) as e:          # cannot vote before opening
        chain.cast_vote("0x" + h("v1").hex(), 0, "0x" + h("b1").hex())
    assert e.value.error == "InvalidState"

    chain.open_election()
    with pytest.raises(ContractRevert) as e:          # cannot add candidates once open
        chain.add_candidate("Late")
    assert e.value.error == "InvalidState"
    with pytest.raises(ContractRevert) as e:          # cannot open twice
        chain.open_election()
    assert e.value.error == "InvalidState"

    chain.close_election()
    assert chain.state() == "Closed"
    with pytest.raises(ContractRevert) as e:          # cannot vote after closing
        chain.cast_vote("0x" + h("v2").hex(), 0, "0x" + h("b2").hex())
    assert e.value.error == "InvalidState"


# ------------------------------------------------------------ voting rules
def test_one_vote_per_identity(chain):
    open_with(chain, "A", "B")
    voter = "0x" + h("alice").hex()
    chain.cast_vote(voter, 0, "0x" + h("ballot-1").hex())
    with pytest.raises(ContractRevert) as e:          # same identity, other candidate, new ballot
        chain.cast_vote(voter, 1, "0x" + h("ballot-2").hex())
    assert e.value.error == "AlreadyVoted"
    assert [c["votes"] for c in chain.candidates()] == [1, 0]


def test_invalid_candidate_and_duplicate_ballot(chain):
    open_with(chain, "A")
    with pytest.raises(ContractRevert) as e:
        chain.cast_vote("0x" + h("v1").hex(), 5, "0x" + h("b1").hex())
    assert e.value.error == "InvalidCandidate"

    chain.cast_vote("0x" + h("v1").hex(), 0, "0x" + h("same-ballot").hex())
    with pytest.raises(ContractRevert) as e:          # a ballot hash can be recorded only once
        chain.cast_vote("0x" + h("v2").hex(), 0, "0x" + h("same-ballot").hex())
    assert e.value.error == "DuplicateBallot"


def test_failed_vote_changes_nothing(chain):
    open_with(chain, "A")
    chain.cast_vote("0x" + h("v1").hex(), 0, "0x" + h("b1").hex())
    before = (chain.record_count(), chain.candidates())
    with pytest.raises(ContractRevert):
        chain.cast_vote("0x" + h("v1").hex(), 0, "0x" + h("b2").hex())
    assert (chain.record_count(), chain.candidates()) == before


# ------------------------------------------------------------ records, tally, events
def test_records_tally_and_events(chain):
    open_with(chain, "A", "B", "C")
    votes = [("v1", 0), ("v2", 1), ("v3", 1), ("v4", 2), ("v5", 1)]
    for i, (v, cand) in enumerate(votes):
        out = chain.cast_vote("0x" + h(v).hex(), cand, "0x" + h(f"ballot-{i}").hex())
        assert out["record_index"] == i

    assert [c["votes"] for c in chain.candidates()] == [1, 3, 1]
    assert chain.record_count() == 5

    rec = chain.get_record(3)
    assert rec["voter_hash"] == "0x" + h("v4").hex() and rec["ballot_hash"] == "0x" + h("ballot-3").hex()
    assert rec["timestamp"] > 0

    found, idx = chain.contract.functions.findBallot(h("ballot-3")).call()
    assert found and idx == 3
    assert chain.contract.functions.findBallot(h("never-cast")).call() == [False, 0]

    logs = chain.contract.events.VoteCast.get_logs(from_block=0)
    assert len(logs) == 5 and logs[4]["args"]["recordIndex"] == 4
    assert chain.contract.functions.hasVoted(h("v1")).call() is True
    assert chain.contract.functions.hasVoted(h("nobody")).call() is False
