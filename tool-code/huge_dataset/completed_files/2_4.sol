// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract DataRegistry {
    struct DataEntry {
        bytes32 id;
        bytes data;
        uint256 timestamp;
    }
    
    mapping(bytes32 => DataEntry) public entries;
    bytes32[] public entryIds;
    
    function storeData(bytes32 id, bytes memory data) external {
        entries[id] = DataEntry({
            id: id,
            data: data,
            timestamp: block.timestamp
        });
        entryIds.push(id);
    }
    
    function processEntries(bytes32[] memory ids) external view returns (bytes[] memory) {
        bytes[] memory processedData = new bytes[](ids.length);
        
        for (uint256 i = 0; i < ids.length; i++) {
            if (entries[ids[i]].timestamp > 0) {
                processedData[i] = entries[ids[i]].data;
            }
        }
        
        return processedData;
    }
    
    function getRecentEntries(uint256 count) external view returns (DataEntry[] memory) {
        uint256 resultCount = count < entryIds.length ? count : entryIds.length;
        DataEntry[] memory results = new DataEntry[](resultCount);
        
        for (uint256 i = 0; i < resultCount; i++) {
            bytes32 id = entryIds[entryIds.length - 1 - i];
            results[i] = entries[id];
        }
        
        return results;
    }
}
