// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract DocumentValidator {
    mapping(bytes32 => bool) public validDocuments;
    
    function addDocument(string memory documentHash) public {
        validDocuments[keccak256(abi.encodePacked(documentHash))] = true;
    }
    
    function validateDocument(string memory documentHash) public view returns (bool) {
        return validDocuments[keccak256(abi.encodePacked(documentHash))];
    }
    
    function validateMultipleDocuments(string[] memory hashes) public view returns (bool[] memory) {
        bool[] memory results = new bool[](hashes.length);
        for (uint i = 0; i < hashes.length; i++) {
            results[i] = validDocuments[keccak256(abi.encodePacked(hashes[i]))];
        }
        return results;
    }
}
