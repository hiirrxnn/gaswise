// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract TokenMinter {
    uint256 public tokenId;
    mapping(uint256 => address) public tokenOwner;
    
    function mint(address to) public {
        tokenOwner[tokenId] = to;
        tokenId++;  // Post-increment
    }
    
    function batchMint(address to, uint256 quantity) public {
        for (uint256 i = 0; i < quantity; i++) {
            tokenOwner[tokenId] = to;
            tokenId++;
        }
    }
}
