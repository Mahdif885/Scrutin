// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/// @title  Experimental secure e-voting registry (academic prototype only)
/// @notice The FastAPI server is the only account allowed to write (it relays
///         votes after authenticating the user). The contract enforces the
///         business rules: election state, valid candidate, and ONE operation
///         per identity (pseudonymous voter hash) -> double-vote prevention.
contract Voting {
    enum State { Setup, Open, Closed }

    struct Candidate {
        string name;
        uint256 voteCount;
    }

    struct Record {
        bytes32 voterHash;   // HMAC-SHA256 pseudonym of the user (no PII on-chain)
        bytes32 ballotHash;  // SHA-256 of the canonical ballot stored off-chain
        uint256 timestamp;
    }

    address public immutable owner;
    string public electionName;
    State public state;

    Candidate[] private candidates;
    Record[] private records;
    mapping(bytes32 => bool) public hasVoted;
    mapping(bytes32 => uint256) private recordIndexByBallot; // index + 1

    event CandidateAdded(uint256 indexed candidateId, string name);
    event StateChanged(State newState);
    event VoteCast(uint256 indexed recordIndex, bytes32 indexed voterHash, bytes32 ballotHash, uint256 timestamp);

    error NotOwner();
    error InvalidState(State expected, State actual);
    error AlreadyVoted(bytes32 voterHash);
    error InvalidCandidate(uint256 candidateId);
    error DuplicateBallot(bytes32 ballotHash);

    modifier onlyOwner() {
        if (msg.sender != owner) revert NotOwner();
        _;
    }

    modifier inState(State expected) {
        if (state != expected) revert InvalidState(expected, state);
        _;
    }

    constructor(string memory _electionName) {
        owner = msg.sender;
        electionName = _electionName;
        state = State.Setup;
    }

    // ---------------------------------------------------------------- admin
    function addCandidate(string calldata name) external onlyOwner inState(State.Setup) {
        candidates.push(Candidate(name, 0));
        emit CandidateAdded(candidates.length - 1, name);
    }

    function openElection() external onlyOwner inState(State.Setup) {
        state = State.Open;
        emit StateChanged(State.Open);
    }

    function closeElection() external onlyOwner inState(State.Open) {
        state = State.Closed;
        emit StateChanged(State.Closed);
    }

    // ----------------------------------------------------------------- vote
    function castVote(bytes32 voterHash, uint256 candidateId, bytes32 ballotHash)
        external
        onlyOwner
        inState(State.Open)
        returns (uint256 recordIndex)
    {
        if (hasVoted[voterHash]) revert AlreadyVoted(voterHash);
        if (candidateId >= candidates.length) revert InvalidCandidate(candidateId);
        if (recordIndexByBallot[ballotHash] != 0) revert DuplicateBallot(ballotHash);

        hasVoted[voterHash] = true;
        candidates[candidateId].voteCount += 1;
        records.push(Record(voterHash, ballotHash, block.timestamp));
        recordIndex = records.length - 1;
        recordIndexByBallot[ballotHash] = recordIndex + 1;

        emit VoteCast(recordIndex, voterHash, ballotHash, block.timestamp);
    }

    // ---------------------------------------------------------------- views
    function candidateCount() external view returns (uint256) {
        return candidates.length;
    }

    function getCandidate(uint256 id) external view returns (string memory name, uint256 voteCount) {
        if (id >= candidates.length) revert InvalidCandidate(id);
        Candidate storage c = candidates[id];
        return (c.name, c.voteCount);
    }

    function recordCount() external view returns (uint256) {
        return records.length;
    }

    function getRecord(uint256 index) external view returns (bytes32 voterHash, bytes32 ballotHash, uint256 timestamp) {
        Record storage r = records[index];
        return (r.voterHash, r.ballotHash, r.timestamp);
    }

    /// @return exists, recordIndex
    function findBallot(bytes32 ballotHash) external view returns (bool, uint256) {
        uint256 i = recordIndexByBallot[ballotHash];
        if (i == 0) return (false, 0);
        return (true, i - 1);
    }
}
