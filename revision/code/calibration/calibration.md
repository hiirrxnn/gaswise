# Measured per-pattern gas savings (anvil, PRAGUE fork)

Each cell: saving with optimizer off / on. `-` = rewrite not expressible in that version.
Fork spread: largest difference between forks (Berlin..Prague) for the same cell.

| Pattern | Scenario | Unit | 0.4.26 | 0.5.17 | 0.6.12 | 0.7.6 | 0.8.20 | 0.8.26 | 0.8.30 | Fork spread |
|---|---|---|---|---|---|---|---|---|---|---|
| non_payable_constructor | standalone | per deployment | 206 / 204 | 198 / 222 | 210 / 210 | 210 / 210 | 204 / 200 | 200 / 200 | 200 / 200 | 2 |
| non_payable_constructor | derived contract made payable | per deployment | 210 / 198 | 208 / 204 | 208 / 204 | 208 / 204 | 206 / 204 | 204 / 212 | 204 / 200 | 2 |
| non_payable_constructor | only base contract made payable | per deployment | 0 / -12 | 0 / 0 | 0 / 12 | 12 / 12 | 0 / 0 | 0 / 0 | 0 / 0 | 0 |
| post_increment | local loop counter | per loop iteration | 5 / 0 | 5 / 0 | 5 / 0 | 5 / 0 | 5 / 5 | 5 / 0 | 5 / 0 | 0 |
| post_increment | local counter, separate statement | per loop iteration | 5 / 0 | 5 / 0 | 5 / 0 | 5 / 0 | 5 / 8 | 5 / 5 | 5 / 5 | 0 |
| post_increment | storage loop counter | per loop iteration | 6 / 0 | 6 / 0 | 6 / 0 | 6 / 0 | 6 / 9 | 6 / 9 | 6 / 10 | 0 |
| potential_bitshift_optimization | x*2 -> x<<1, unchecked/wrapping | per executed operation | -66.42 / 0 | -1.01 / 5.03 | -1.01 / 5.03 | -1.01 / 5.03 | -1 / -1.01 | -1 / 5.03 | -1 / 5.03 | 0.42 |
| potential_bitshift_optimization | x*2 -> x<<1, unchecked/wrapping [evm=constantinople] | per executed operation | -1.01 / 5.03 | - | - | - | - | - | - | 0.03 |
| potential_bitshift_optimization | x/2 -> x>>1, unchecked/wrapping | per executed operation | -46.29 / -1.01 | 16.1 / 4.03 | 16.1 / 4.03 | 16.1 / 4.03 | 16 / -2.01 | 16 / 4.03 | 16 / 4.03 | 0.29 |
| potential_bitshift_optimization | x/2 -> x>>1, unchecked/wrapping [evm=constantinople] | per executed operation | 22.14 / 4.03 | - | - | - | - | - | - | 0.14 |
| potential_bitshift_optimization | x*2 -> x<<1, unchecked/wrapping, operand computed by a call | per executed operation | -66.42 / -72.46 | -1.01 / -1.01 | -1.01 / -1.01 | -1.01 / -1.01 | -1 / -1.01 | -1 / -1.01 | -1 / -1.01 | 0.46 |
| potential_bitshift_optimization | x*2 -> x<<1, unchecked/wrapping, operand computed by a call [evm=constantinople] | per executed operation | -1.01 / -1.01 | - | - | - | - | - | - | 0.01 |
| potential_bitshift_optimization | x/2 -> x>>1, unchecked/wrapping, operand computed by a call | per executed operation | -46.29 / -52.33 | 16.1 / 16.1 | 16.1 / 16.1 | 16.1 / 16.1 | 16 / 16.1 | 16 / 16.1 | 16 / 16.1 | 0.33 |
| potential_bitshift_optimization | x/2 -> x>>1, unchecked/wrapping, operand computed by a call [evm=constantinople] | per executed operation | 22.14 / 22.14 | - | - | - | - | - | - | 0.14 |
| gas_refund | clear a nonzero slot that is already read in the transaction (warm) | per transaction, net of refund | 1886 / 1888 | 1886 / 1888 | 1886 / 1888 | 1886 / 1888 | 1887 / 1895 | 1887 / 1895 | 1888 / 1895 | 10200 |
| gas_refund | clear a nonzero slot that is not otherwise accessed (cold) | per transaction, net of refund | -214 / -206 | -214 / -206 | -214 / -206 | -214 / -206 | -213 / -205 | -213 / -205 | -212 / -205 | 10200 |
| inefficient_storage_slots | initialise both co-located variables (zero->nonzero) | per transaction | 21850 / 22095 | 21850 / 22089 | 21850 / 22089 | 21850 / 22089 | 21850 / 22146 | 21850 / 22146 | 21850 / 22146 | 0 |
| inefficient_storage_slots | update both (nonzero->nonzero) | per transaction | 4750 / 4995 | 4750 / 4989 | 4750 / 4989 | 4750 / 4989 | 4750 / 5046 | 4750 / 5046 | 4750 / 5046 | 0 |
| inefficient_storage_slots | update one variable only | per transaction | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 12 | 0 / 12 | 0 / 12 | 0 |
| inefficient_storage_slots | read both | per transaction | 1950 / 2092 | 1950 / 2086 | 1950 / 2086 | 1950 / 2086 | 1949 / 2095 | 1949 / 2095 | 1950 / 2095 | 0 |
| inefficient_storage_slots | first write of one variable, neighbour already set (zero->nonzero) | per transaction | 17050 / 17098 | 17050 / 17104 | 17050 / 17104 | 17050 / 17104 | 17050 / 17105 | 17050 / 17105 | 17050 / 17105 | 0 |
| inefficient_storage_slots | clear one variable, neighbour stays set (nonzero->zero) | per transaction | -4850 / -4802 | -4850 / -4796 | -4850 / -4796 | -4850 / -4796 | -4850 / -4795 | -4850 / -4795 | -4850 / -4795 | 8457 |
| inefficient_storage_slots | deployment (variables not initialised) | per deployment | 204 / -6548 | 204 / -636 | 204 / -644 | 204 / -644 | -12 / 3260 | -12 / 3260 | 0 / 3260 | 2 |
| inefficient_memory_usage | bytes param, function reads length only | per call: fixed + per 32-byte word | - | - | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 452 |
| inefficient_memory_usage | bytes param, function reads every element | per call: fixed + per 32-byte word | - | - | 41 / 87 | 41 / 87 | 324 / 270 | 324 / 265 | 326 / 266 | 0 |
| inefficient_memory_usage | bytes param, function copies it to storage | per call: fixed + per 32-byte word | - | - | 192 / 172 | 192 / 172 | 461 / 147 | 461 / 141 | 463 / 142 | 0 |
| inefficient_memory_usage | uint[] param, function reads length only | per call: fixed + per 32-byte word | - | - | 0 / 0 | 0 / 0 | 577 / 0 | 577 / 0 | 577 / 0 | 209 |
| inefficient_memory_usage | uint[] param, function reads every element | per call: fixed + per 32-byte word | - | - | 25 / 0 | 25 / 0 | 607 / 198 | 607 / 125 | 609 / 126 | 146 |
| inefficient_memory_usage | uint[] param, function reads every element twice | per call: fixed + per 32-byte word | - | - | 102 / 40 | 102 / 40 | 608 / 208 | 608 / 213 | 610 / 214 | 107 |
| inefficient_memory_usage | address[] param, function reads length only | per call: fixed + per 32-byte word | - | - | 0 / 0 | 0 / 0 | 581 / 0 | 581 / 0 | 581 / 0 | 262 |
| inefficient_memory_usage | address[] param, function reads every element | per call: fixed + per 32-byte word | - | - | 53 / 3 | 53 / 3 | 362 / 158 | 362 / 152 | 364 / 153 | 125 |
| inefficient_memory_usage | address[] param, function reads every element twice | per call: fixed + per 32-byte word | - | - | 136 / 98 | 136 / 98 | 70 / 24 | 70 / 18 | 72 / 19 | 13 |
| post_increment | local counter, unchecked | per loop iteration | - | - | - | - | 5 / 0 | 5 / 0 | 5 / 0 | 0 |
| post_increment | storage counter, unchecked | per loop iteration | - | - | - | - | 6 / 0 | 6 / 0 | 6 / 0 | 0 |
| potential_bitshift_optimization | x*2 -> x<<1, checked | per executed operation | - | - | - | - | 239 / 85.55 | 239 / 85.55 | 239 / 85.55 | 0.55 |
| potential_bitshift_optimization | x/2 -> x>>1, checked | per executed operation | - | - | - | - | 169 / 53.34 | 169 / 53.34 | 169 / 53.34 | 0.34 |
