// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

contract FinancialCalculator {
    // Constants that could use bitshifts
    uint256 public constant HALF_PERCENT = 5000;  // 0.5% = 5000/1000000
    uint256 public constant QUARTER_PERCENT = 2500;  // 0.25% = 2500/1000000
    
    function calculateCompoundInterest(uint256 principal, uint256 periods) external pure returns (uint256) {
        // Simple compound interest calculation with 1% interest rate
        uint256 result = principal;
        for (uint256 i = 0; i < periods; i++) {
            result = result + (result / 100);  // Add 1% interest
        }
        return result;
    }
    
    function calculateLoanPayment(uint256 amount, uint8 term) external pure returns (uint256) {
        // Calculate monthly payment for a loan
        // For simplicity, using simple division
        return amount / term;
    }
    
    function applyDiscount(uint256 price, uint8 discountPercent) external pure returns (uint256) {
        uint256 discount = (price * discountPercent) / 100;
        return price - discount;
    }
    
    function doubleInvestment(uint256 amount) external pure returns (uint256) {
        // Could use bitshift
        return amount * 2;
    }
    
    function halveValue(uint256 amount) external pure returns (uint256) {
        // Could use bitshift
        return amount / 2;
    }
    
    function quarterValue(uint256 amount) external pure returns (uint256) {
        // Could use bitshift
        return amount / 4;
    }
}

