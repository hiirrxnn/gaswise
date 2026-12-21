// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract Counter {
    uint256 public count;
    
    function increment() public {
        count++;  // Post-increment
    }
    
    function batchIncrement(uint256 times) public {
        for (uint256 i = 0; i < times; i++) {
            count++;
        }
    }
}
