// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract TokenMetadata {
    // Inefficiently packed variables
    uint256 public tokenId;
    bool public forSale;
    uint8 public rarity;
    uint256 public price;
    address public creator;
    bool public isTransferable;
    uint16 public edition;
    uint256 public creationTime;
    
    function setMetadata(
        uint256 _tokenId,
        bool _forSale,
        uint8 _rarity,
        uint256 _price,
        address _creator,
        bool _isTransferable,
        uint16 _edition
    ) public {
        tokenId = _tokenId;
        forSale = _forSale;
        rarity = _rarity;
        price = _price;
        creator = _creator;
        isTransferable = _isTransferable;
        edition = _edition;
        creationTime = block.timestamp;
    }
}
