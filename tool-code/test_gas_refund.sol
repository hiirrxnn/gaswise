pragma solidity ^0.8.0;

contract Test {
    uint256 x;
    function refund() public {
        x = 0;
        delete x;
    }
}
