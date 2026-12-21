// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract AuctionHouse {
    struct Auction {
        address highestBidder;
        uint256 highestBid;
        uint256 endTime;
        bool ended;
    }
    
    mapping(uint256 => Auction) public auctions;
    address public owner;
    
    constructor() {
        owner = msg.sender;
    }
    
    function createAuction(uint256 auctionId, uint256 duration) external {
        require(msg.sender == owner, "Only owner can create auctions");
        require(auctions[auctionId].endTime == 0, "Auction already exists");
        
        auctions[auctionId] = Auction({
            highestBidder: address(0),
            highestBid: 0,
            endTime: block.timestamp + duration,
            ended: false
        });
    }
    
    function bid(uint256 auctionId) external payable {
        Auction storage auction = auctions[auctionId];
        require(block.timestamp < auction.endTime, "Auction ended");
        require(msg.value > auction.highestBid, "Bid too low");
        
        if (auction.highestBidder != address(0)) {
            payable(auction.highestBidder).transfer(auction.highestBid);
        }
        
        auction.highestBidder = msg.sender;
        auction.highestBid = msg.value;
    }
}