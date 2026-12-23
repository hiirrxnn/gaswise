| Pattern | Instances | Unit | Fixed constant (submitted) | Context-aware median, optimizer off | ... on | Range (min..max) | Instances with saving > 0 (off / on) |
|---|---|---|---|---|---|---|---|
| Non-Payable Constructor | 2553 | gas per deployment | 200 | 210 | 198 | 198 .. 222 | 100.0% / 100.0% |
| Memory to Calldata | 28 | gas per call | 320 | 159.8 | 138.8 | -349.4 .. 996.6 | 100.0% / 100.0% |
| Post Increment | 6005 | gas per call | 5 | 5 | 0 | 0 .. 9 | 100.0% / 1.8% |
| Bit Shifting | 1576 | gas per call | 2 | -46 | -1 | -72 .. 239 | 1.6% / 3.2% |
| Bit Shifting - safe only | 1022 | gas per call | 2 | -46 | -1 | -72 .. 169 | 2.3% / 2.3% |
| Bit Shifting - conditional only | 554 | gas per call | 2 | -46 | -52 | -72 .. 239 | 0.4% / 4.9% |
| Storage Reset (Gas Refund) (informational) | 3498 | gas per transaction | 4800 | 1886 | 1888 | -214 .. 1895 | 82.6% / 82.6% |
| Storage Reset (Gas Refund) (informational) - safe only | 3277 | gas per transaction | 4800 | 1886 | 1888 | -214 .. 1895 | 82.4% / 82.4% |
| Storage Reset (Gas Refund) (informational) - conditional only | 221 | gas per transaction | 4800 | 1886 | 1888 | -214 .. 1895 | 86.0% / 86.0% |
| Storage Slot Packing | 1046 | gas per transaction that touches the co-located variables | 20000 | 17050 | 17098 | -52902 .. 22146 | 94.9% / 95.3% |
| Storage Slot Packing - safe only | 1018 | gas per transaction that touches the co-located variables | 20000 | 17050 | 17098 | -52902 .. 22146 | 95.9% / 96.3% |
| Storage Slot Packing - conditional only | 28 | gas per transaction that touches the co-located variables | 20000 | 17050 | 17098 | -18200 .. 22095 | 60.7% / 60.7% |

| Pattern | Share of potential saving: fixed constants | context-aware, off | context-aware, on |
|---|---|---|---|
| Non-Payable Constructor | 2.38% | 2.84% | 2.70% |
| Memory to Calldata | 0.04% | 0.03% | 0.02% |
| Post Increment | 0.14% | 0.17% | 0.00% |
| Bit Shifting | 0.01% | -0.40% | -0.15% |
| Storage Slot Packing | 97.43% | 97.37% | 97.43% |
| **Total potential saving (gas)** | 21472737 | 18805175 | 18903441 |
| Informational, not counted: Storage Reset (Gas Refund) | 16790400 | 5318521 | 5329837 |

| Pattern | One-time saving, median and total (off / on) | Recurring saving per execution, median and total (off / on) |
|---|---|---|
| Non-Payable Constructor | 210 / 198; 533362 / 509658 | 0 / 0; 0 / 0 |
| Memory to Calldata | 0 / 0; 0 / 0 | 159.8 / 138.8; 5189 / 3956 |
| Post Increment | 0 / 0; 0 / 0 | 5 / 0; 31077 / 786 |
| Bit Shifting | 0 / 0; 0 / 0 | -46 / -1; -75403 / -28896 |
| Storage Reset (Gas Refund) (informational) | 0 / 0; 0 / 0 | 1886 / 1888; 5318521 / 5329837 |
| Storage Slot Packing | 17050 / 3098; 18305100 / 3593413 | 0 / 0; 881499 / 941473 |
| **Potential, total** | 18838462 / 4103071 | 842362 / 917319 |
