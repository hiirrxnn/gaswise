# Recall and agreement against the solc-AST oracle

Sample: 300 contracts that compile as single files (277 further files were skipped because they import sources that are not in the file).

| Pattern | Oracle instances | GasWise instances | Recall [95% CI] | Agreement (GasWise found by oracle) [95% CI] | SAFE agreement | CONDITIONAL agreement |
|---|---|---|---|---|---|---|
| Non-Payable Constructor | 268 | 268 | 100.0% [98.6, 100.0] | 100.0% [98.6, 100.0] | 268/268 | - |
| Memory to Calldata | 236 | 345 | 100.0% [98.4, 100.0] | 68.4% [63.3, 73.1] | 188/188 | 48/157 |
| Post Increment | 658 | 658 | 100.0% [99.4, 100.0] | 100.0% [99.4, 100.0] | 658/658 | - |
| Bit Shifting | 258 | 251 | 96.9% [94.0, 98.4] | 99.6% [97.8, 99.9] | 77/77 | 173/174 |
| Storage Reset (Gas Refund) | 458 | 455 | 99.3% [98.1, 99.8] | 100.0% [99.2, 100.0] | 448/448 | 7/7 |
| Storage Slot Packing | 220 | 220 | 100.0% [98.3, 100.0] | 100.0% [98.3, 100.0] | - | - |

Storage Slot Packing is compared per contract (number of slots saved); the other patterns per source line.
