| Pattern | Adjudicated | safe | conditional | rejected | not reported |
|---|---|---|---|---|---|
| gas_refund | 40 | 39 | 1 | 0 | 0 |
| inefficient_storage_slots | 31 | 30 | 1 | 0 | 0 |
| non_payable_constructor | 40 | 21 | 0 | 19 | 0 |
| post_increment | 40 | 40 | 0 | 0 | 0 |
| potential_bitshift_optimization | 40 | 33 | 7 | 0 | 0 |
| all | 191 | 163 | 9 | 19 | 0 |

Rejected or not reported:

- non_payable_constructor 1348.sol:9: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 1499.sol:50: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 1553.sol:25: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 2110.sol:56: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 3508.sol:29: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 3508.sol:244: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 3508.sol:457: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 389.sol:93: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 717.sol:430: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 7628.sol:64: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 8766.sol:44: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 905.sol:42: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 9300.sol:102: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 9300.sol:223: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 9300.sol:249: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 9300.sol:319: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 9300.sol:362: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 9378.sol:249: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
- non_payable_constructor 996.sol:88: constructor of a base/abstract contract: the CALLVALUE guard is emitted only for the most-derived contract, so no gas is saved
