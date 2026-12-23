# Bytecode size before and after each rewrite, solc 0.8.26

| Pattern | Transformation | Optimizer | Creation (B) | Change | Runtime (B) | Change |
|---|---|---|---|---|---|---|
| 1 | non-payable -> payable constructor | off | 275 -> 264 | -11 | 185 -> 185 | +0 |
| 1 | non-payable -> payable constructor | on | 130 -> 119 | -11 | 87 -> 87 | +0 |
| 2 | memory -> calldata | off | 589 -> 368 | -221 | 561 -> 340 | -221 |
| 2 | memory -> calldata | on | 308 -> 207 | -101 | 280 -> 181 | -99 |
| 3 | i++ -> ++i | off | 693 -> 691 | -2 | 426 -> 424 | -2 |
| 3 | i++ -> ++i | on | 475 -> 475 | +0 | 281 -> 281 | +0 |
| 4 | x*2, x/2 -> x<<1, x>>1 | off | 563 -> 344 | -219 | 535 -> 316 | -219 |
| 4 | x*2, x/2 -> x<<1, x>>1 | on | 238 -> 152 | -86 | 212 -> 126 | -86 |
| 5 | x = 0 -> delete x | off | 224 -> 221 | -3 | 198 -> 195 | -3 |
| 5 | x = 0 -> delete x | on | 173 -> 173 | +0 | 147 -> 147 | +0 |
| 6 | storage-slot packing | off | 701 -> 704 | +3 | 673 -> 676 | +3 |
| 6 | storage-slot packing | on | 355 -> 332 | -23 | 327 -> 304 | -23 |
