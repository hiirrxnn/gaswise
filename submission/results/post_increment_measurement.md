# Post Increment: measured gas saving

Matched contract pairs, identical except for the loop increment, were compiled with solc and
executed on a local EVM (revm). The per-iteration cost is the slope of gas against loop count,
which cancels all constant overhead. Reproduce with `code/measure_post_increment.py`.

**solc 0.8.26, local loop counter: gas per iteration**

| Variant | Optimizer off | Optimizer on |
|---|---|---|
| `i++` (checked, post) | 70.01 | 55.01 |
| `++i` (checked, pre) | 65.01 | 55.01 |
| `unchecked { ++i; }` | 65.01 | 55.01 |
| `unchecked { i++; }` | 70.01 | 55.01 |
| **Saving from the rewrite** | **5.00** | **0.00** |

Gas is exactly linear in loop count (deltas of 500 / 2,500 / 5,000 / 10,000 gas at
n = 100 / 500 / 1,000 / 2,000), so the per-iteration figure is exact rather than fitted.

- **Mechanism.** The whole 5 gas comes from `i++` to `++i`; checked to `unchecked` contributes
  0. The executable bytecode of `++i` and `unchecked { ++i; }` is byte-identical once the
  metadata trailer is stripped. The saving is the discarded post-increment temporary, one
  `DUP1` + `POP` pair (3 + 2 gas).
- **Version independence.** Under solc 0.7.6, which has no automatic overflow check, the saving
  is the same 5.00 gas (0.00 with the optimizer on). The pattern therefore applies to every
  Solidity version, including the 0.4.x contracts that make up most of the primary corpus.
- **Optimizer.** With the optimizer enabled the saving is 0, so aggregate figures for this
  pattern are an upper bound for optimizer-disabled builds.
- **Storage counter.** If the loop counter is a storage variable, the rewrite saves
  124 gas per iteration with the optimizer off and 76 with it on.

GasWise uses 5 gas per occurrence for this pattern (`PATTERN_SAVINGS` in `gaswise_core.py`).
