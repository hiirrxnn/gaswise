# Measured per-pattern gas savings (anvil, PRAGUE fork)

Each cell: saving with optimizer off / on. `-` = rewrite not expressible in that version.
Fork spread: largest difference between forks (Berlin..Prague) for the same cell.

| Pattern | Scenario | Unit | 0.4.26 | 0.5.17 | 0.6.12 | 0.7.6 | 0.8.20 | 0.8.26 | 0.8.30 | Fork spread |
|---|---|---|---|---|---|---|---|---|---|---|
| non_payable_constructor | standalone | per deployment | 206 / 204 | 198 / 222 | 210 / 210 | 210 / 210 | 204 / 200 | 200 / 200 | 200 / 200 | 2 |
| non_payable_constructor | derived contract made payable | per deployment | 210 / 198 | 208 / 204 | 208 / 204 | 208 / 204 | 206 / 204 | 204 / 212 | 204 / 200 | 2 |
| non_payable_constructor | only base contract made payable | per deployment | 0 / -12 | 0 / 0 | 0 / 12 | 12 / 12 | 0 / 0 | 0 / 0 | 0 / 0 | 0 |
| post_increment | local loop counter | per loop iteration | 5 / 0 | 5 / 0 | 5 / 0 | 5 / 0 | 5 / 5 | 5 / 0 | 5 / 0 | 0 |
| post_increment | storage loop counter | per loop iteration | 6 / 0 | 6 / 0 | 6 / 0 | 6 / 0 | 6 / 9 | 6 / 9 | 6 / 10 | 0 |
| potential_bitshift_optimization | x*2 -> x<<1, unchecked/wrapping | per executed operation | -66.42 / 0 | -1.01 / 5.03 | -1.01 / 5.03 | -1.01 / 5.03 | -1 / -1.01 | -1 / 5.03 | -1 / 5.03 | 0.42 |
| potential_bitshift_optimization | x*2 -> x<<1, unchecked/wrapping [evm=constantinople] | per executed operation | -1.01 / 5.03 | - | - | - | - | - | - | 0.03 |
| potential_bitshift_optimization | x/2 -> x>>1, unchecked/wrapping | per executed operation | -46.29 / -1.01 | 16.1 / 4.03 | 16.1 / 4.03 | 16.1 / 4.03 | 16 / -2.01 | 16 / 4.03 | 16 / 4.03 | 0.29 |
| potential_bitshift_optimization | x/2 -> x>>1, unchecked/wrapping [evm=constantinople] | per executed operation | 22.14 / 4.03 | - | - | - | - | - | - | 0.14 |
| gas_refund | clear a nonzero slot that is already read in the transaction (warm) | per transaction, net of refund | 1886 / 1888 | 1886 / 1888 | 1886 / 1888 | 1886 / 1888 | 1887 / 1895 | 1887 / 1895 | 1888 / 1895 | 10200 |
| gas_refund | clear a nonzero slot that is not otherwise accessed (cold) | per transaction, net of refund | -214 / -206 | -214 / -206 | -214 / -206 | -214 / -206 | -213 / -205 | -213 / -205 | -212 / -205 | 10200 |
| inefficient_storage_slots | initialise both co-located variables (zero->nonzero) | per transaction | 21850 / 22095 | 21850 / 22089 | 21850 / 22089 | 21850 / 22089 | 21850 / 22146 | 21850 / 22146 | 21850 / 22146 | 0 |
| inefficient_storage_slots | update both (nonzero->nonzero) | per transaction | 4750 / 4995 | 4750 / 4989 | 4750 / 4989 | 4750 / 4989 | 4750 / 5046 | 4750 / 5046 | 4750 / 5046 | 0 |
| inefficient_storage_slots | update one variable only | per transaction | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 12 | 0 / 12 | 0 / 12 | 0 |
| inefficient_storage_slots | read both | per transaction | 1950 / 2092 | 1950 / 2086 | 1950 / 2086 | 1950 / 2086 | 1949 / 2095 | 1949 / 2095 | 1950 / 2095 | 0 |
| inefficient_storage_slots | deployment (variables not initialised) | per deployment | 204 / -6536 | 204 / -1296 | 192 / -1296 | 204 / -1296 | 0 / 2376 | 0 / 2376 | 0 / 2376 | 2 |
| inefficient_memory_usage | bytes param, function reads length only | per call: fixed + per 32-byte word | - | - | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 452 |
| inefficient_memory_usage | bytes param, function reads every element | per call: fixed + per 32-byte word | - | - | 41 / 87 | 41 / 87 | 324 / 258 | 324 / 253 | 326 / 254 | 0 |
| inefficient_memory_usage | uint[] param, function reads length only | per call: fixed + per 32-byte word | - | - | 0 / 0 | 0 / 0 | 555 / 0 | 555 / 0 | 555 / 0 | 209 |
| inefficient_memory_usage | uint[] param, function reads every element | per call: fixed + per 32-byte word | - | - | 25 / 0 | 25 / 0 | 607 / 198 | 607 / 125 | 609 / 126 | 146 |
| potential_bitshift_optimization | x*2 -> x<<1, checked | per executed operation | - | - | - | - | 239 / 85.55 | 239 / 85.55 | 239 / 85.55 | 0.55 |
| potential_bitshift_optimization | x/2 -> x>>1, checked | per executed operation | - | - | - | - | 169 / 53.34 | 169 / 53.34 | 169 / 53.34 | 0.34 |
