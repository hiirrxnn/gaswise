// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract BatchProcessor {
    struct Task {
        bool completed;
        uint256 value;
    }
    
    Task[] public tasks;
    
    function addTask(uint256 value) public {
        tasks.push(Task(false, value));
    }
    
    function processTasks() public {
        uint256 i = 0;
        while (i < tasks.length) {
            if (!tasks[i].completed) {
                tasks[i].value *= 2;
                tasks[i].completed = true;
            }
            i++;
        }
    }
    
    function batchComplete(uint256[] memory taskIds) public {
        for (uint256 i = 0; i < taskIds.length; i++) {
            if (taskIds[i] < tasks.length) {
                tasks[taskIds[i]].completed = true;
            }
        }
    }
}
