// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract TaskManager {
    struct Task {
        string description;
        bool completed;
        uint256 createdAt;
    }
    
    mapping(address => Task[]) private userTasks;
    mapping(address => uint256) public taskCount;
    
    function createTask(string memory description) external {
        userTasks[msg.sender].push(Task({
            description: description,
            completed: false,
            createdAt: block.timestamp
        }));
        
        // Post-increment
        taskCount[msg.sender]++;
    }
    
    function completeTask(uint256 taskId) external {
        require(taskId < taskCount[msg.sender], "Task does not exist");
        userTasks[msg.sender][taskId].completed = true;
    }
    
    function createBatchTasks(string[] memory descriptions) external {
        for (uint256 i = 0; i < descriptions.length; i++) {
            userTasks[msg.sender].push(Task({
                description: descriptions[i],
                completed: false,
                createdAt: block.timestamp
            }));
            
            // Post-increment
            taskCount[msg.sender]++;
        }
    }
}
