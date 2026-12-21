// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract TicketSystem {
    struct Ticket {
        address owner;
        bool used;
    }
    
    Ticket[] public tickets;
    uint256 public nextTicketId;
    
    function buyTicket() external {
        tickets.push(Ticket({
            owner: msg.sender,
            used: false
        }));
        
        // Post-increment
        nextTicketId++;
    }
    
    function useTicket(uint256 ticketId) external {
        require(ticketId < nextTicketId, "Invalid ticket ID");
        require(tickets[ticketId].owner == msg.sender, "Not ticket owner");
        require(!tickets[ticketId].used, "Ticket already used");
        
        tickets[ticketId].used = true;
    }
    
    function batchCreateTickets(uint256 quantity, address owner) external {
        uint256 i = 0;
        while (i < quantity) {
            tickets.push(Ticket({
                owner: owner,
                used: false
            }));
            
            // Post-increment
            nextTicketId++;
            i++;
        }
    }
}
