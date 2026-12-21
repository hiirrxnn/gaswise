### TABLE VIII. Runtime Scalability

Each row is an independent run in a fresh Python process over a random sample of the 2,511 unique contracts (seed 20260806). Peak RSS is ru_maxrss for that process, unit-normalised by platform.

| Number of Contracts | Total Runtime (s) | Avg Runtime per Contract (ms) | Peak RSS (MB) |
| --- | --- | --- | --- |
| 50 | 25.32 | 506.48 | 50.93 |
| 100 | 45.54 | 455.42 | 52.57 |
| 200 | 81.32 | 406.62 | 53.09 |
| 300 | 135.79 | 452.62 | 53.87 |

Scaling from 50 to 300 contracts is a 6.0x increase in input and a 5.4x increase in runtime; per-contract cost stays within [407, 506] ms, consistent with cost linear in the number of contracts.
