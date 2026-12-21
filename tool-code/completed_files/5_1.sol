// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract ArrayProcessor {
    uint256[] public values;
    
    function addValue(uint256 value) public {
        values.push(value);
    }
    
    function sumValues() public view returns (uint256) {
        uint256 sum = 0;
        for (uint256 i = 0; i < values.length; i++) {
            sum += values[i];
        }
        return sum;
    }
    
    function processValues() public {
        uint256 length = values.length;
        for (uint256 i = 0; i < length; i++) {
            values[i] = values[i] * 2;
        }
    }
}
