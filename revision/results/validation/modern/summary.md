# Estimated versus measured saving on real contracts: exp7_modern

300 files; does not compile: 156; error: 1; measured: 134; no finding with a compiling rewrite: 8; no installed compiler for pragma: 1. Contracts: deployment reverts: 1; measured: 134; no finding in its code: 7.

| Pattern | Optimizer | Contracts | Transactions | Measured (gas) | Context-aware / measured | Fixed / measured | Within 10% (context-aware / fixed) | Median error, gas (context-aware / fixed) |
|---|---|---|---|---|---|---|---|---|
| Non-payable constructor | off | 132 | 132 | 27968 | 0.96 | 0.94 | 81% / 77% | 12 / 14 |
| Non-payable constructor | on | 132 | 132 | 36781 | 0.75 | 0.72 | 40% / 37% | 73 / 79 |
| Memory to calldata | off | 56 | 80 | 41375 | 1.00 | 0.70 | 88% / 44% | 5 / 50 |
| Memory to calldata | on | 56 | 80 | 19396 | 0.92 | 1.50 | 25% / 6% | 25 / 135 |
| Post increment | off | 62 | 154 | 22562 | 1.00 | 0.91 | 95% / 88% | 0 / 0 |
| Post increment | on | 62 | 154 | 400 | 25.25 | 51.33 | 74% / 7% | 0 / 15 |
| Bit shifting | off | 7 | 17 | 499627 | 1.00 | 0.01 | 94% / 0% | 0 / 9717 |
| Bit shifting | on | 7 | 17 | 172458 | 1.03 | 0.02 | 82% / 0% | 120 / 3283 |
| Storage-slot packing (deployment) | off | 39 | 39 | 823111 | 1.01 | 1.36 | 67% / 64% | 710 / 3604 |
| Storage-slot packing (deployment) | on | 39 | 39 | 565871 | 1.08 | 1.98 | 33% / 8% | 2759 / 5965 |

| Largest error of a single transaction | Optimizer | Contract, transaction | Executions | Estimated | Measured | Ratio of the totals with / without it |
|---|---|---|---|---|---|---|
| Non-payable constructor | off | KILROYWASHERE, deployment | 1 | 206 | 142 | 0.96 / 0.96 |
| Non-payable constructor | on | BARC, deployment | 1 | 212 | 1863 | 0.75 / 0.79 |
| Memory to calldata | off | BARC, setBaseURI | 1 | 461 | 370 | 1.00 / 1.00 |
| Memory to calldata | on | ERC1155Holder, onERC1155BatchReceived | 3 | 701 | 814 | 0.92 / 0.93 |
| Post increment | off | QR, mintQr | 218 | 1091 | 1099 | 1.00 / 1.00 |
| Post increment | on | _8BitMFers, batchMint | 3000 | 9000 | -1000 | 25.25 / 0.79 |
| Bit shifting | off | EthPowPos, tokenURI | 1 | 239 | 201 | 1.00 / 1.00 |
| Bit shifting | on | QR, mintQr | 763 | 64855 | 62566 | 1.03 / 1.02 |
| Storage-slot packing | off | Rags2Riches, deployment | - | 0 | 3870 | 1.01 / 1.01 |
| Storage-slot packing | on | MEMELAND, deployment | - | 9746 | 14899 | 1.08 / 1.09 |

Constructor saving, optimizer off: 27968 gas = 26964 for the check itself (estimate) + 0 for smaller deployed code + 1004 other. Of 132 contracts, 0 are more than 100 gas above the estimate, 12 more than 10 gas below it, and 0 cost gas.

Constructor saving, optimizer on: 36781 gas = 27648 for the check itself (estimate) + 0 for smaller deployed code + 9133 other. Of 132 contracts, 38 are more than 100 gas above the estimate, 41 more than 10 gas below it, and 24 cost gas.

Packing, code added by the optimizer: median 32 bytes per contract (quartiles 24, 39); 262400 gas in total, estimated 231200. Without this term the estimate would be 1.49 of the measured saving (optimizer on).
First write next to a set neighbour (optimizer off): expected in 12 contracts, observed in 11 of them and in 0 others.
Recurring saving of at least 1,000 gas (optimizer off): expected in 18 contracts, observed in 17 of them.

| Deployment side effect (code size) | Contracts | Median off / on (gas) | Interquartile range off | on | More expensive off / on |
|---|---|---|---|---|---|
| Memory to calldata | 58 | 36120 / 23999 | 10800 .. 55399 | -5184 .. 28332 | 11 / 18 |
| Post increment | 81 | 888 / 0 | 782 .. 2230 | 0 .. 1080 | 0 / 2 |
| Bit shifting | 21 | 1761 / 1728 | 1712 .. 11856 | 1716 .. 6693 | 0 / 1 |

Behaviour (status, return data, logs): conditional rewrites: 2046 transactions, 86 of which ran rewritten code, 0 different; safe rewrites: 17056 transactions, 1316 of which ran rewritten code, 0 different.

Rewrites not measured: inefficient_memory_usage: rewrite does not compile: 47; inefficient_storage_slots: an initial value reads another variable: 11.
