# Estimated versus measured saving on real contracts: exp7_historical

300 files; does not compile: 25; measured: 230; no finding with a compiling rewrite: 22; no installed compiler for pragma: 23. Contracts: deployment reverts: 5; measured: 268.

| Pattern | Optimizer | Contracts | Transactions | Measured (gas) | Context-aware / measured | Fixed / measured | Within 10% (context-aware / fixed) | Median error, gas (context-aware / fixed) |
|---|---|---|---|---|---|---|---|---|
| Non-payable constructor | off | 233 | 233 | 70656 | 0.69 | 0.66 | 90% / 71% | 4 / 14 |
| Non-payable constructor | on | 233 | 233 | 122376 | 0.38 | 0.38 | 36% / 35% | 46 / 44 |
| Post increment | off | 65 | 201 | 15132 | 1.00 | 1.00 | 95% / 92% | 0 / 0 |
| Post increment | on | 65 | 201 | 799 | 0.00 | 18.95 | 55% / 0% | 0 / 15 |
| Bit shifting | off | 32 | 90 | -2622357 | 1.00 | -0.04 | 98% / 0% | 0 / 10848 |
| Bit shifting | on | 32 | 90 | -797525 | 1.12 | -0.14 | 2% / 0% | 1356 / 10848 |
| Storage-slot packing (deployment) | off | 82 | 82 | 851273 | 0.90 | 2.28 | 37% / 27% | 1316 / 18039 |
| Storage-slot packing (deployment) | on | 82 | 82 | -678077 | 0.85 | -2.86 | 29% / 1% | 5063 / 33606 |

| Largest error of a single transaction | Optimizer | Contract, transaction | Executions | Estimated | Measured | Ratio of the totals with / without it |
|---|---|---|---|---|---|---|
| Non-payable constructor | off | BlockFollowInitialTokenDistribution, deployment | 1 | 210 | 5786 | 0.69 / 0.75 |
| Non-payable constructor | on | BlockFollowInitialTokenDistribution, deployment | 1 | 198 | 5820 | 0.38 / 0.40 |
| Post increment | off | PlayerBook, addGame | 9 | 46 | 37 | 1.00 / 1.00 |
| Post increment | on | asset, initAsset | 37 | 0 | 184 | 0.00 / 0.00 |
| Bit shifting | off | God, calculateTokensReceived | 106 | -4936 | -4870 | 1.00 / 1.00 |
| Bit shifting | on | FoMo3DLightning, calcKeysReceived | 226 | -11752 | -10396 | 1.12 / 1.12 |
| Storage-slot packing | off | NamiCrowdSale, deployment | - | 0 | 6672 | 0.90 / 0.91 |
| Storage-slot packing | on | TokenLiquidityMarket, deployment | - | -23400 | -60739 | 0.85 / 0.90 |

Constructor saving, optimizer off: 70656 gas = 48756 for the check itself (estimate) + 18800 for smaller deployed code + 3100 other. Of 233 contracts, 7 are more than 100 gas above the estimate, 8 more than 10 gas below it, and 0 cost gas.

Constructor saving, optimizer on: 122376 gas = 46404 for the check itself (estimate) + 19000 for smaller deployed code + 56972 other. Of 233 contracts, 69 are more than 100 gas above the estimate, 10 more than 10 gas below it, and 0 cost gas.

Packing, code added by the optimizer: median 74.0 bytes per contract (quartiles 48, 97); 1444800 gas in total, estimated 1351400. Without this term the estimate would be -1.14 of the measured saving (optimizer on).
First write next to a set neighbour (optimizer off): expected in 51 contracts, observed in 42 of them and in 1 others.
Recurring saving of at least 1,000 gas (optimizer off): expected in 33 contracts, observed in 27 of them.

| Deployment side effect (code size) | Contracts | Median off / on (gas) | Interquartile range off | on | More expensive off / on |
|---|---|---|---|---|---|
| Post increment | 110 | 1716 / 0 | 432 .. 2160 | 0 .. 636 | 4 / 8 |
| Bit shifting | 52 | 1728 / 0 | 854 .. 2604 | -420 .. 1728 | 4 / 18 |

Behaviour (status, return data, logs): conditional rewrites: 3314 transactions, 154 of which ran rewritten code, 0 different; safe rewrites: 16172 transactions, 1967 of which ran rewritten code, 10 different.
Excluded, reads block randomness: 22 transactions, 12 of them with a different result (BREBuy_ERC20, BlockHashRNGFallback, EtheremonRankBattle, Nfties, TokenMomos).
- TokenMomos, inefficient_storage_slots, optimizer off, currentChallenge(): behaviour differs (verdict: safe)
- TokenMomos, inefficient_storage_slots, optimizer on, currentChallenge(): behaviour differs (verdict: safe)
- BlockHashRNGFallback, post_increment, optimizer off, getUncorrelatedRN(uint256): behaviour differs (verdict: safe)
- BlockHashRNGFallback, post_increment, optimizer off, randomNumber(uint256): behaviour differs (verdict: safe)
- BlockHashRNGFallback, post_increment, optimizer on, getUncorrelatedRN(uint256): behaviour differs (verdict: safe)
- BlockHashRNGFallback, post_increment, optimizer on, randomNumber(uint256): behaviour differs (verdict: safe)
- BlockHashRNGFallback, potential_bitshift_optimization, optimizer off, getUncorrelatedRN(uint256): behaviour differs (verdict: safe)
- BlockHashRNGFallback, potential_bitshift_optimization, optimizer off, randomNumber(uint256): behaviour differs (verdict: safe)
- BlockHashRNGFallback, potential_bitshift_optimization, optimizer on, getUncorrelatedRN(uint256): behaviour differs (verdict: safe)
- BlockHashRNGFallback, potential_bitshift_optimization, optimizer on, randomNumber(uint256): behaviour differs (verdict: safe)

Rewrites not measured: inefficient_storage_slots: an initial value reads another variable: 2; non_payable_constructor: rewrite does not compile: 3.
