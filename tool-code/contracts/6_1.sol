// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract UserProfile {
    // Inefficiently packed variables
    uint256 public userId;
    bool public isActive;
    uint256 public reputation;
    address public userAddress;
    bool public isVerified;
    uint8 public age;
    uint256 public lastLogin;
    
    function setProfile(
        uint256 _userId,
        bool _isActive,
        uint256 _reputation,
        address _userAddress,
        bool _isVerified,
        uint8 _age
    ) public {
        userId = _userId;
        isActive = _isActive;
        reputation = _reputation;
        userAddress = _userAddress;
        isVerified = _isVerified;
        age = _age;
        lastLogin = block.timestamp;
    }
}
