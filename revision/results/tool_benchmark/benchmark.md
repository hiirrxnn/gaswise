# Shared-benchmark comparison

Benchmark: 300 held-out modern contracts; ground truth from the solc-AST oracle. Scored per (pattern, source line); packing per contract. P = precision, R = recall, 95% Wilson intervals. n/a = the tool has no rule for the pattern. Every tool had the same 60 s limit per contract.

## A. All 300 contracts (a failed analysis counts as missed instances)

| Pattern | Oracle | GasWise P | GasWise R | GasWise (SAFE only) P | GasWise (SAFE only) R | Slither P | Slither R | solhint P | solhint R | 4naly3er P | 4naly3er R |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Non-Payable Constructor | 268 | 100.0% [98.6, 100.0] | 100.0% [98.6, 100.0] | 100.0% [98.6, 100.0] | 100.0% [98.6, 100.0] | n/a | n/a | n/a | n/a | n/a | n/a |
| Memory to Calldata | 223 | 67.2% [61.9, 72.0] | 100.0% [98.3, 100.0] | 100.0% [97.9, 100.0] | 80.7% [75.0, 85.4] | n/a | n/a | 87.1% [76.6, 93.3] | 24.2% [19.1, 30.2] | 56.2% [50.8, 61.6] | 80.7% [75.0, 85.4] |
| Post Increment | 657 | 100.0% [99.4, 100.0] | 100.0% [99.4, 100.0] | 100.0% [99.4, 100.0] | 100.0% [99.4, 100.0] | n/a | n/a | 90.7% [88.4, 92.6] | 100.0% [99.4, 100.0] | 88.3% [85.6, 90.5] | 87.2% [84.4, 89.6] |
| Bit Shifting | 254 | 99.6% [97.7, 99.9] | 96.9% [93.9, 98.4] | 100.0% [95.0, 100.0] | 28.7% [23.5, 34.6] | n/a | n/a | n/a | n/a | 91.2% [84.6, 95.2] | 40.9% [35.1, 47.1] |
| Storage Reset (Gas Refund) | 458 | 100.0% [99.2, 100.0] | 99.3% [98.1, 99.8] | 100.0% [99.1, 100.0] | 97.8% [96.0, 98.8] | n/a | n/a | n/a | n/a | n/a | n/a |
| Storage Slot Packing | 220 | 100.0% [98.3, 100.0] | 100.0% [98.3, 100.0] | 100.0% [98.2, 100.0] | 95.9% [92.4, 97.8] | n/a | n/a | n/a | n/a | n/a | n/a |

## B. The 284 contracts every tool analysed

| Pattern | Oracle | GasWise P | GasWise R | GasWise (SAFE only) P | GasWise (SAFE only) R | Slither P | Slither R | solhint P | solhint R | 4naly3er P | 4naly3er R |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Non-Payable Constructor | 254 | 100.0% [98.5, 100.0] | 100.0% [98.5, 100.0] | 100.0% [98.5, 100.0] | 100.0% [98.5, 100.0] | n/a | n/a | n/a | n/a | n/a | n/a |
| Memory to Calldata | 194 | 66.7% [61.1, 71.8] | 100.0% [98.1, 100.0] | 100.0% [97.7, 100.0] | 85.1% [79.4, 89.4] | n/a | n/a | 82.6% [69.3, 90.9] | 19.6% [14.6, 25.7] | 56.2% [50.8, 61.6] | 92.8% [88.3, 95.7] |
| Post Increment | 583 | 100.0% [99.3, 100.0] | 100.0% [99.3, 100.0] | 100.0% [99.3, 100.0] | 100.0% [99.3, 100.0] | n/a | n/a | 90.2% [87.7, 92.3] | 100.0% [99.3, 100.0] | 88.3% [85.6, 90.5] | 98.3% [96.9, 99.1] |
| Bit Shifting | 233 | 99.6% [97.5, 99.9] | 96.6% [93.4, 98.3] | 100.0% [94.5, 100.0] | 28.3% [22.9, 34.4] | n/a | n/a | n/a | n/a | 91.1% [84.3, 95.1] | 43.8% [37.6, 50.2] |
| Storage Reset (Gas Refund) | 420 | 100.0% [99.1, 100.0] | 99.3% [97.9, 99.8] | 100.0% [99.1, 100.0] | 99.3% [97.9, 99.8] | n/a | n/a | n/a | n/a | n/a | n/a |
| Storage Slot Packing | 214 | 100.0% [98.2, 100.0] | 100.0% [98.2, 100.0] | 100.0% [98.2, 100.0] | 97.2% [94.0, 98.7] | n/a | n/a | n/a | n/a | n/a | n/a |

## C. Coverage, efficiency and optimisation impact (all contracts)

Impact: measured saving of the tool's correct findings, optimizer off / on, in gas and as a share of the benchmark's potential. One-time savings are earned at deployment or when a variable is first set, recurring ones by every execution.

| Tool | Patterns covered (of 6) | Contracts analysed | Failures | Mean / median runtime (s/contract) | Other gas findings | One-time impact (off / on) | Recurring impact (off / on) |
|---|---|---|---|---|---|---|---|
| GasWise | 6 | 300/300 | - | 0.74 / 0.71 | 0 | 4282770 / 3474626 (100.0% / 100.0%) | 401075 / 318428 (99.6% / 99.8%) |
| GasWise (SAFE only) | 6 | 300/300 | - | 0.74 / 0.71 | 0 | 4197520 / 3411501 (98.0% / 98.2%) | 329082 / 289092 (81.7% / 90.6%) |
| Slither | 0 | 298/300 | error: 2 | 0.93 / 0.85 | 999 | 0 / 0 (0.0% / 0.0%) | 0 / 0 (0.0% / 0.0%) |
| solhint | 2 | 300/300 | - | 0.67 / 0.66 | 27893 | 0 / 0 (0.0% / 0.0%) | 29997 / 10136 (7.4% / 3.2%) |
| 4naly3er | 3 | 285/300 | error: 14; timeout: 1 | 2.42 / 2.40 | 27479 | 0 / 0 (0.0% / 0.0%) | 104364 / 36850 (25.9% / 11.6%) |

## D. Measured saving of correct findings per pattern (all contracts; one-time off / on; recurring off / on, gas)

| Pattern | Benchmark potential | GasWise | GasWise (SAFE only) | Slither | solhint | 4naly3er |
|---|---|---|---|---|---|---|
| Non-Payable Constructor | 54770 / 56164; 0 / 0 | 54770 / 56164; 0 / 0 | 54770 / 56164; 0 / 0 | n/a | n/a | n/a |
| Memory to Calldata | 0 / 0; 100373 / 35280 | 0 / 0; 100373 / 35280 | 0 / 0; 76356 / 27842 | n/a | 0 / 0; 26642 / 8687 | 0 / 0; 80812 / 28676 |
| Post Increment | 0 / 0; 3355 / 1449 | 0 / 0; 3355 / 1449 | 0 / 0; 3355 / 1449 | n/a | 0 / 0; 3355 / 1449 | 0 / 0; 2917 / 1269 |
| Bit Shifting | 0 / 0; 54722 / 18933 | 0 / 0; 52998 / 18336 | 0 / 0; 11721 / 3663 | n/a | n/a | 0 / 0; 20634 / 6905 |
| Storage Slot Packing | 4228000 / 3418462; 244349 / 263363 | 4228000 / 3418462; 244349 / 263363 | 4142750 / 3355337; 237650 / 256138 | n/a | n/a | n/a |

On the three patterns that some other tool also covers (memory to calldata, post increment, bit shifting; recurring potential 158451 / 55662 gas), the correct findings capture: GasWise 156726 / 55065 (98.9% / 98.9%); GasWise (SAFE only) 91432 / 32954 (57.7% / 59.2%); Slither 0 / 0 (0.0% / 0.0%); solhint 29997 / 10136 (18.9% / 18.2%); 4naly3er 104364 / 36850 (65.9% / 66.2%).

Measured potential saving of the benchmark (every oracle instance, valued by the context-aware estimator, Cancun; Storage Reset excluded as informational): one-time 4282770 gas with the optimizer off and 3474626 with it on; recurring 402800 and 319025 gas per execution of every instance. An instance is valued from GasWise's context features for it; an instance GasWise did not detect, and every packed slot of a contract where GasWise found none, at the benchmark mean for its pattern. GasWise (SAFE only) runtime is the same run as GasWise.

"Other gas findings" are gas findings outside the six patterns (Slither: its Optimization detectors; solhint: other gas-* rules; 4naly3er: other GAS issues). They were not adjudicated, so no precision is claimed for them.
