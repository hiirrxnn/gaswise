// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract RewardDistributor {
    address[] public participants;
    mapping(address => uint256) public rewards;
    
    function addParticipant(address participant) external {
        participants.push(participant);
    }
    
    function distributeRewards(uint256 totalReward) external {
        uint256 rewardPerParticipant = totalReward / participants.length;
        
        // Count-up loop
        for (uint256 i = 0; i < participants.length; i++) {
            rewards[participants[i]] += rewardPerParticipant;
        }
    }
    
    function distributeWeightedRewards(uint256[] memory weights) external payable {
        require(weights.length == participants.length, "Weights must match participants");
        
        uint256 totalWeight = 0;
        // Count-up loop to calculate total weight
        for (uint256 i = 0; i < weights.length; i++) {
            totalWeight += weights[i];
        }
        
        // Count-up loop to distribute rewards
        for (uint256 i = 0; i < participants.length; i++) {
            uint256 participantReward = (msg.value * weights[i]) / totalWeight;
            rewards[participants[i]] += participantReward;
        }
    }
    
    function claimReward() external {
        uint256 reward = rewards[msg.sender];
        require(reward > 0, "No rewards to claim");
        
        rewards[msg.sender] = 0;
        payable(msg.sender).transfer(reward);
    }
}