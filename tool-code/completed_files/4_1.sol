// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract RewardCalculator {
    function calculateReward(uint256 baseAmount) public pure returns (uint256) {
        // Multiply by 2 instead of using bitshift
        return baseAmount * 2;
    }
    
    function halveFees(uint256 amount) public pure returns (uint256) {
        // Divide by 2 instead of using bitshift
        return amount / 2;
    }
    
    function multiplyBy4(uint256 value) public pure returns (uint256) {
        // Multiply by 4 instead of using bitshift
        return value * 4;
    }
}
