# Recall and agreement against the solc-AST oracle

Sample: 300 contracts that compile as single files (259 further files were skipped because they import sources that are not in the file).

| Pattern | Oracle instances | GasWise instances | Recall [95% CI] | Agreement (GasWise found by oracle) [95% CI] | SAFE agreement | CONDITIONAL agreement |
|---|---|---|---|---|---|---|
| Non-Payable Constructor | 287 | 287 | 100.0% [98.7, 100.0] | 100.0% [98.7, 100.0] | 287/287 | - |
| Memory to Calldata | 327 | 456 | 100.0% [98.8, 100.0] | 71.7% [67.4, 75.6] | 222/222 | 105/234 |
| Post Increment | 715 | 715 | 100.0% [99.5, 100.0] | 100.0% [99.5, 100.0] | 715/715 | - |
| Bit Shifting | 235 | 228 | 97.0% [94.0, 98.5] | 100.0% [98.3, 100.0] | 54/54 | 174/174 |
| Storage Reset (Gas Refund) | 508 | 508 | 100.0% [99.2, 100.0] | 100.0% [99.2, 100.0] | 508/508 | - |
| Storage Slot Packing | 204 | 204 | 100.0% [98.2, 100.0] | 100.0% [98.2, 100.0] | - | - |

Storage Slot Packing is compared per contract (number of slots saved); the other patterns per source line.
