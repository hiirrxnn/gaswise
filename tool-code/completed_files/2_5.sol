// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract MerkleTreeVerifier {
    bytes32 public root;
    
    constructor(bytes32 _root) {
        root = _root;
    }
    
    function verify(bytes32[] memory proof, bytes32 leaf) public view returns (bool) {
        bytes32 computedHash = leaf;
        
        for (uint256 i = 0; i < proof.length; i++) {
            bytes32 proofElement = proof[i];
            
            if (computedHash < proofElement) {
                computedHash = keccak256(abi.encodePacked(computedHash, proofElement));
            } else {
                computedHash = keccak256(abi.encodePacked(proofElement, computedHash));
            }
        }
        
        return computedHash == root;
    }
    
    function verifyMultiple(bytes32[][] memory proofs, bytes32[] memory leaves) public view returns (bool[] memory) {
        require(proofs.length == leaves.length, "Array lengths must match");
        
        bool[] memory results = new bool[](leaves.length);
        
        for (uint256 i = 0; i < leaves.length; i++) {
            results[i] = verify(proofs[i], leaves[i]);
        }
        
        return results;
    }
}
