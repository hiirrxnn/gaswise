// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract VotingSystem {
    address public admin;
    mapping(address => bool) public hasVoted;
    mapping(uint256 => uint256) public proposalVotes;
    uint256 public proposalCount;
    
    constructor(uint256 _initialProposalCount) {
        admin = msg.sender;
        proposalCount = _initialProposalCount;
    }
    
    function vote(uint256 proposalId) external {
        require(proposalId < proposalCount, "Invalid proposal");
        require(!hasVoted[msg.sender], "Already voted");
        
        hasVoted[msg.sender] = true;
        proposalVotes[proposalId]++;
    }
}