| Pattern | Instances | Unit | Fixed constant (submitted) | Context-aware median, optimizer off | ... on | Range (min..max) | Instances with saving > 0 (off / on) |
|---|---|---|---|---|---|---|---|
| Non-Payable Constructor | 2741 | gas per deployment | 200 | 204 | 212 | 198 .. 222 | 100.0% / 100.0% |
| Memory to Calldata | 4535 | gas per call | 320 | 451.8 | 140.8 | -121821 .. 9410.6 | 100.0% / 100.0% |
| Memory to Calldata - safe only | 1839 | gas per call | 320 | 460.8 | 146.8 | -121821 .. 9410.6 | 100.0% / 100.0% |
| Memory to Calldata - conditional only | 2696 | gas per call | 320 | 451.8 | 115.8 | -56413.4 .. 9154.6 | 100.0% / 100.0% |
| Post Increment | 7259 | gas per call | 5 | 5 | 0 | 0 .. 9 | 100.0% / 42.7% |
| Bit Shifting | 2596 | gas per call | 2 | 239 | 85 | -46 .. 239 | 96.5% / 99.3% |
| Bit Shifting - safe only | 608 | gas per call | 2 | 169 | 53 | -46 .. 169 | 85.0% / 97.0% |
| Bit Shifting - conditional only | 1988 | gas per call | 2 | 239 | 85 | 53 .. 239 | 100.0% / 100.0% |
| Storage Reset (Gas Refund) (informational) | 3751 | gas per transaction | 4800 | 1887 | 1895 | -214 .. 1895 | 76.8% / 76.8% |
| Storage Reset (Gas Refund) (informational) - safe only | 3692 | gas per transaction | 4800 | 1887 | 1895 | -214 .. 1895 | 77.2% / 77.2% |
| Storage Reset (Gas Refund) (informational) - conditional only | 59 | gas per transaction | 4800 | 1887 | 1895 | -213 .. 1895 | 54.2% / 54.2% |
| Storage Slot Packing | 1314 | gas per transaction that touches the co-located variables | 20000 | 21850 | 22146 | -18495 .. 22146 | 94.8% / 100.0% |
| Storage Slot Packing - safe only | 1196 | gas per transaction that touches the co-located variables | 20000 | 21850 | 22146 | -18495 .. 22146 | 96.0% / 100.0% |
| Storage Slot Packing - conditional only | 118 | gas per transaction that touches the co-located variables | 20000 | 17050 | 17105 | -9695 .. 22146 | 83.1% / 100.0% |

| Pattern | Share of potential saving: fixed constants | context-aware, off | context-aware, on |
|---|---|---|---|
| Non-Payable Constructor | 1.94% | 2.00% | 2.17% |
| Memory to Calldata | 5.12% | 7.46% | 2.48% |
| Post Increment | 0.13% | 0.13% | 0.07% |
| Bit Shifting | 0.02% | 1.99% | 0.74% |
| Storage Slot Packing | 92.79% | 88.41% | 94.54% |
| **Total potential saving (gas)** | 28320887 | 28007120 | 26458812 |
| Informational, not counted: Storage Reset (Gas Refund) | 18004800 | 5253237 | 5283245 |

| Pattern | One-time saving, median and total (off / on) | Recurring saving per execution, median and total (off / on) |
|---|---|---|
| Non-Payable Constructor | 204 / 212; 560046 / 575160 | 0 / 0; 0 / 0 |
| Memory to Calldata | 0 / 0; 0 / 0 | 451.8 / 140.8; 2089547 / 655884 |
| Post Increment | 0 / 0; 0 / 0 | 5 / 0; 37069 / 17821 |
| Bit Shifting | 0 / 0; 0 / 0 | 239 / 85; 558566 / 195304 |
| Storage Reset (Gas Refund) (informational) | 0 / 0; 0 / 0 | 1887 / 1895; 5253237 / 5283245 |
| Storage Slot Packing | 21850 / 16946; 24746300 / 19424068 | 0 / 12; 1294092 / 1396096 |
| **Potential, total** | 25306346 / 19999228 | 3979274 / 2265105 |
