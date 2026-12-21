// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract StakingContract {
    mapping(address => uint256) public stakedAmount;
    uint256 public totalStaked;
    uint256 public rewardRate;
    
    constructor(uint256 _rewardRate) {
        rewardRate = _rewardRate;
    }
    
    function stake() external payable {
        require(msg.value > 0, "Cannot stake 0");
        stakedAmount[msg.sender] += msg.value;
        totalStaked += msg.value;
    }
    
    function withdraw() external {
        uint256 amount = stakedAmount[msg.sender];
        require(amount > 0, "No staked amount");
        
        uint256 reward = (amount * rewardRate) / 100;
        stakedAmount[msg.sender] = 0;
        totalStaked -= amount;
        
        payable(msg.sender).transfer(amount + reward);
    }
}
