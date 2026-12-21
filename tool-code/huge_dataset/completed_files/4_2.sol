// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract PowerCalculator {
    function calculatePowerOf2(uint256 value, uint8 power) public pure returns (uint256) {
        // Using multiplication instead of bitshift
        if (power == 1) return value * 2;
        if (power == 2) return value * 4;
        if (power == 3) return value * 8;
        if (power == 4) return value * 16;
        if (power == 5) return value * 32;
        return value;
    }
    
    function divideByPowerOf2(uint256 value, uint8 power) public pure returns (uint256) {
        // Using division instead of bitshift
        if (power == 1) return value / 2;
        if (power == 2) return value / 4;
        if (power == 3) return value / 8;
        if (power == 4) return value / 16;
        if (power == 5) return value / 32;
        return value;
    }
}
