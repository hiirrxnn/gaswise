// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract NFTCollection {
    struct NFT {
        uint256 id;
        string metadata;
        address owner;
    }
    
    NFT[] public nfts;
    mapping(address => uint256[]) public ownedNFTs;
    
    function mint(string memory metadata) external {
        uint256 tokenId = nfts.length;
        nfts.push(NFT({
            id: tokenId,
            metadata: metadata,
            owner: msg.sender
        }));
        ownedNFTs[msg.sender].push(tokenId);
    }
    
    function transfer(address to, uint256 tokenId) external {
        require(nfts[tokenId].owner == msg.sender, "Not the owner");
        
        // Remove from sender's owned NFTs
        uint256[] storage senderNFTs = ownedNFTs[msg.sender];
        uint256 indexToRemove;
        bool found = false;
        
        // Count-up loop to find the NFT in sender's collection
        for (uint256 i = 0; i < senderNFTs.length; i++) {
            if (senderNFTs[i] == tokenId) {
                indexToRemove = i;
                found = true;
                break;
            }
        }
        
        require(found, "NFT not found in sender's collection");
        
        // Remove by swapping with the last element and popping
        senderNFTs[indexToRemove] = senderNFTs[senderNFTs.length - 1];
        senderNFTs.pop();
        
        // Update ownership and add to recipient's collection
        nfts[tokenId].owner = to;
        ownedNFTs[to].push(tokenId);
    }
    
    function getOwnedNFTs(address owner) external view returns (string[] memory) {
        uint256[] storage ownedTokenIds = ownedNFTs[owner];
        string[] memory metadata = new string[](ownedTokenIds.length);
        
        // Count-up loop to get metadata
        for (uint256 i = 0; i < ownedTokenIds.length; i++) {
            metadata[i] = nfts[ownedTokenIds[i]].metadata;
        }
        
        return metadata;
    }
    
    function batchTransfer(address to, uint256[] memory tokenIds) external {
        // Count-up loop for batch transfer
        for (uint256 i = 0; i < tokenIds.length; i++) {
            require(nfts[tokenIds[i]].owner == msg.sender, "Not the owner of all NFTs");
            nfts[tokenIds[i]].owner = to;
            ownedNFTs[to].push(tokenIds[i]);
        }
        
        // Remove from sender's owned NFTs (simplified implementation)
        delete ownedNFTs[msg.sender];
    }
}
