// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract ResourceManager {
    struct Resource {
        uint256 wood;
        uint256 stone;
        uint256 food;
        uint256 gold;
    }
    
    mapping(address => Resource) public resources;
    
    function collectResources() external {
        resources[msg.sender].wood += 10;
        resources[msg.sender].stone += 5;
        resources[msg.sender].food += 15;
        resources[msg.sender].gold += 2;
    }
    
    function upgradeWoodProduction() external {
        require(resources[msg.sender].wood >= 100, "Not enough wood");
        resources[msg.sender].wood -= 100;
        
        // Double wood production (could use bitshift)
        resources[msg.sender].wood *= 2;
    }
    
    function upgradeStoneProduction() external {
        require(resources[msg.sender].stone >= 50, "Not enough stone");
        resources[msg.sender].stone -= 50;
        
        // Double stone production (could use bitshift)
        resources[msg.sender].stone *= 2;
    }
    
    function buildHouse() external {
        require(resources[msg.sender].wood >= 50, "Not enough wood");
        require(resources[msg.sender].stone >= 30, "Not enough stone");
        
        resources[msg.sender].wood -= 50;
        resources[msg.sender].stone -= 30;
        
        // Quadruple food production (could use bitshift)
        resources[msg.sender].food *= 4;
    }
    
    function divideResources(uint8 parts) external {
        // Could use bitshift for powers of 2
        if (parts == 2) {
            resources[msg.sender].wood /= 2;
            resources[msg.sender].stone /= 2;
            resources[msg.sender].food /= 2;
            resources[msg.sender].gold /= 2;
        } else if (parts == 4) {
            resources[msg.sender].wood /= 4;
            resources[msg.sender].stone /= 4;
            resources[msg.sender].food /= 4;
            resources[msg.sender].gold /= 4;
        } else if (parts == 8) {
            resources[msg.sender].wood /= 8;
            resources[msg.sender].stone /= 8;
            resources[msg.sender].food /= 8;
            resources[msg.sender].gold /= 8;
        }
    }
}
