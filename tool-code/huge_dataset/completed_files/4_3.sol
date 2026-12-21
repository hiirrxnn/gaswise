// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract GameMechanics {
    struct Player {
        uint256 experience;
        uint256 level;
        uint256 gold;
    }
    
    mapping(address => Player) public players;
    
    function registerPlayer() external {
        players[msg.sender] = Player({
            experience: 0,
            level: 1,
            gold: 100
        });
    }
    
    function gainExperience(uint256 amount) external {
        players[msg.sender].experience += amount;
        
        // Level up if enough experience
        if (players[msg.sender].experience >= players[msg.sender].level * 1000) {
            players[msg.sender].level += 1;
            // Double gold on level up (could use bitshift)
            players[msg.sender].gold = players[msg.sender].gold * 2;
        }
    }
    
    function purchaseItem(uint256 itemCost) external {
        require(players[msg.sender].gold >= itemCost, "Not enough gold");
        players[msg.sender].gold -= itemCost;
    }
    
    function calculateDamage(uint256 baseDamage, uint8 multiplier) public pure returns (uint256) {
        // Could use bitshift for powers of 2
        if (multiplier == 1) return baseDamage * 2;
        if (multiplier == 2) return baseDamage * 4;
        if (multiplier == 3) return baseDamage * 8;
        return baseDamage;
    }
    
    function splitRewards(uint256 totalReward, uint8 players) public pure returns (uint256) {
        // Could use bitshift for division by powers of 2
        if (players == 2) return totalReward / 2;
        if (players == 4) return totalReward / 4;
        if (players == 8) return totalReward / 8;
        return totalReward / players;
    }
}
