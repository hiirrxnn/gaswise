| Pattern | Instances | Unit | Fixed constant (submitted) | Context-aware median, optimizer off | ... on | Range (min..max) | Instances with saving > 0 (off / on) |
|---|---|---|---|---|---|---|---|
| Non-Payable Constructor | 2741 | gas per deployment | 200 | 204 | 212 | 198 .. 222 | 100.0% / 100.0% |
| Memory to Calldata | 4535 | gas per call | 320 | 451.8 | 115.8 | -3456.4 .. 7618.6 | 100.0% / 100.0% |
| Memory to Calldata - safe only | 2031 | gas per call | 320 | 606.8 | 206.8 | -3456.4 .. 7618.6 | 100.0% / 100.0% |
| Memory to Calldata - conditional only | 2504 | gas per call | 320 | 451.8 | 115.8 | -3456.4 .. 7618.6 | 100.0% / 100.0% |
| Post Increment | 7259 | gas per call | 5 | 5 | 0 | 0 .. 9 | 100.0% / 23.7% |
| Bit Shifting | 2596 | gas per call | 2 | 239 | 85 | -46 .. 239 | 96.5% / 99.3% |
| Bit Shifting - safe only | 608 | gas per call | 2 | 169 | 53 | -46 .. 169 | 85.0% / 97.0% |
| Bit Shifting - conditional only | 1988 | gas per call | 2 | 239 | 85 | 53 .. 239 | 100.0% / 100.0% |
| Storage Reset (Gas Refund) (informational) | 3751 | gas per transaction | 4800 | 1887 | 1895 | -214 .. 1895 | 64.3% / 64.3% |
| Storage Reset (Gas Refund) (informational) - safe only | 3692 | gas per transaction | 4800 | 1887 | 1895 | -214 .. 1895 | 64.8% / 64.8% |
| Storage Reset (Gas Refund) (informational) - conditional only | 59 | gas per transaction | 4800 | -213 | -205 | -213 .. 1895 | 30.5% / 30.5% |
| Storage Slot Packing | 1314 | gas per transaction that touches the co-located variables | 20000 | 1949 | 2095 | 0 .. 22146 | 58.7% / 99.9% |
| Storage Slot Packing - safe only | 1250 | gas per transaction that touches the co-located variables | 20000 | 1949 | 2095 | 0 .. 22146 | 59.2% / 99.9% |
| Storage Slot Packing - conditional only | 64 | gas per transaction that touches the co-located variables | 20000 | 0 | 12 | 0 .. 22146 | 48.4% / 100.0% |

| Pattern | Share of potential saving: fixed constants | context-aware, off | context-aware, on |
|---|---|---|---|
| Non-Payable Constructor | 1.94% | 8.80% | 12.80% |
| Memory to Calldata | 5.12% | 36.69% | 15.55% |
| Post Increment | 0.13% | 0.58% | 0.26% |
| Bit Shifting | 0.02% | 8.78% | 4.34% |
| Storage Slot Packing | 92.79% | 45.14% | 67.05% |
| **Total potential saving (gas)** | 28320887 | 6361480 | 4495032 |
| Informational, not counted: Storage Reset (Gas Refund) | 18004800 | 4266237 | 4296245 |
