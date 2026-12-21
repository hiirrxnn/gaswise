// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract InventorySystem {
    struct Item {
        string name;
        uint256 quantity;
    }
    
    Item[] public items;
    mapping(string => uint256) private itemIndex;
    uint256 public uniqueItems;
    
    function addNewItem(string memory name, uint256 quantity) external {
        require(itemIndex[name] == 0, "Item already exists");
        
        items.push(Item({
            name: name,
            quantity: quantity
        }));
        
        // Post-increment for unique items counter
        uniqueItems++;
        itemIndex[name] = uniqueItems;
    }
    
    function addQuantity(string memory name, uint256 quantity) external {
        uint256 index = itemIndex[name];
        require(index > 0, "Item does not exist");
        
        items[index - 1].quantity += quantity;
    }
    
    function batchAddItems(string[] memory names, uint256[] memory quantities) external {
        require(names.length == quantities.length, "Arrays must have same length");
        
        for (uint256 i = 0; i < names.length; i++) {
            if (itemIndex[names[i]] == 0) {
                items.push(Item({
                    name: names[i],
                    quantity: quantities[i]
                }));
                
                // Post-increment
                uniqueItems++;
                itemIndex[names[i]] = uniqueItems;
            } else {
                uint256 index = itemIndex[names[i]];
                items[index - 1].quantity += quantities[i];
            }
        }
    }
}
