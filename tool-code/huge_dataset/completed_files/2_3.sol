// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract MessageBoard {
    struct Message {
        address sender;
        string content;
        uint256 timestamp;
    }
    
    Message[] public messages;
    
    function postMessage(string memory content) external {
        messages.push(Message({
            sender: msg.sender,
            content: content,
            timestamp: block.timestamp
        }));
    }
    
    function getMessagesByUser(address user) external view returns (string[] memory) {
        uint256 count = 0;
        for (uint256 i = 0; i < messages.length; i++) {
            if (messages[i].sender == user) {
                count++;
            }
        }
        
        string[] memory userMessages = new string[](count);
        uint256 index = 0;
        
        for (uint256 i = 0; i < messages.length; i++) {
            if (messages[i].sender == user) {
                userMessages[index] = messages[i].content;
                index++;
            }
        }
        
        return userMessages;
    }
    
    function searchMessages(string memory keyword) public view returns (Message[] memory) {
        // Inefficient memory usage for keyword search
        uint256 count = 0;
        for (uint256 i = 0; i < messages.length; i++) {
            if (containsKeyword(messages[i].content, keyword)) {
                count++;
            }
        }
        
        Message[] memory results = new Message[](count);
        uint256 index = 0;
        
        for (uint256 i = 0; i < messages.length; i++) {
            if (containsKeyword(messages[i].content, keyword)) {
                results[index] = messages[i];
                index++;
            }
        }
        
        return results;
    }
    
    function containsKeyword(string memory content, string memory keyword) internal pure returns (bool) {
        // Simplified implementation for example purposes
        return keccak256(abi.encodePacked(content)) == keccak256(abi.encodePacked(keyword));
    }
}
