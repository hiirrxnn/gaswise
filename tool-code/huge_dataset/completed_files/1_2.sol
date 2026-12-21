// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract SimpleNFT {
    string public name;
    mapping(uint256 => address) public ownerOf;
    uint256 public totalSupply;
    
    // Non-payable constructor
    constructor(string memory _name) {
        name = _name;
        totalSupply = 0;
    }
    
    function mint(address _to) external {
        uint256 tokenId = totalSupply;
        ownerOf[tokenId] = _to;
        totalSupply++;
    }
}
