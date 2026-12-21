// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract DataProcessor {
    function processData(string memory data) public pure returns (uint256) {
        // Process data and return a hash
        return uint256(keccak256(abi.encodePacked(data)));
    }
    
    function processMultipleData(string[] memory dataArray) public pure returns (uint256[] memory) {
        uint256[] memory results = new uint256[](dataArray.length);
        for (uint i = 0; i < dataArray.length; i++) {
            results[i] = uint256(keccak256(abi.encodePacked(dataArray[i])));
        }
        return results;
    }
}
