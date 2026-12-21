### TABLE IX. Severity of Detected Gas-Expensive Patterns

Frequencies are over the 2511 unique contracts. 'Gas Saved per Instance' is a static per-occurrence estimate, not a measured value - see the constants note in gaswise_core.py.

| Pattern | Contracts Affected | Total Instances | Gas Saved per Instance | Aggregate Estimated Saving | Share of Total (%) | Severity |
| --- | --- | --- | --- | --- | --- | --- |
| Storage Reset (Gas Refund) | 1063 | 3354 | 4,800 | 16,099,200 | 50.33 | High |
| Storage Slot Packing | 649 | 774 | 20,000 | 15,480,000 | 48.40 | High |
| Non-Payable Constructor | 853 | 1498 | 200 | 299,600 | 0.94 | Low |
| Post Increment | 971 | 6017 | 17 | 102,289 | 0.32 | Low |
| Bit Shifting | 510 | 1583 | 2 | 3,166 | 0.01 | Low |
| Memory to Calldata | 0 | 0 | 320 | 0 | 0.00 | Not observed |

Severity is assigned by share of total estimated saving, not by frequency. This is the distinction the paper draws: the most frequent pattern is not the most valuable one to fix.
