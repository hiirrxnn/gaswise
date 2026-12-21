# Table III — real measured bytecode (replacement)

## Why the current Table III has to be replaced

The current Table III says the values were "measured … using the Remix IDE."
They were not. Every row comes from `huge_dataset_report.csv`, and the
"After" column is pure arithmetic.

Proof, from the CSV rows you pasted:

| File | Pattern occurrences in CSV | ×3 | CSV `bytecode_size_reduction` |
|---|---|---|---|
| 587.sol   | 4+2+2+0+10 = 18 | 54  | **54** |
| 6534.sol  | 1+3+1+2+0+20 = 27 | 81  | **81** |
| 571.sol   | 4+3+0+13+5 = 25 | 75  | **75** |
| 1263.sol  | 5+1+0+2+52 = 60 | 180 | **180** |
| 31565.sol | 4+4+0+5+27 = 40 | 120 | **120** |
| 1654.sol  | 7+1+0+6+6 = 20 | 60  | **60** |

Six for six. The formula is `reduction_bytes = (total occurrences) × 3`, and
`After_length = Before_length − 2 × reduction_bytes`. No compiler was ever run
on an optimized version. The "Before" lengths are real (solc output via
`gasestimate.py`); the "After" lengths are derived.

A reviewer who requests the optimized sources will find this immediately.

## Replacement: real solc measurements

Compiled from `MTP smart contracts/` with **solc 0.8.26, optimizer disabled**.
Each file contains a matched unoptimized/optimized pair of the same contract.
Sizes are bytes (hex chars ÷ 2).

| Pattern | File | Unoptimized → Optimized | Creation (B) | Δ | Runtime (B) | Δ |
|---|---|---|---|---|---|---|
| 2 — memory → calldata | 7.sol | MemoryExample → CalldataExample | 643 → 422 | **−221** | 615 → 394 | **−221** |
| 3 — `unchecked { ++i; }` | 1.sol | P1 → P1Optimised | 747 → 745 | **−2** | 480 → 478 | **−2** |
| 4 — bitwise vs arithmetic | 6.sol | UnoptimizedMath → OptimizedMath | 617 → 398 | **−219** | 589 → 370 | **−219** |
| 4 — assembly `max` | 8.sol | UnoptimizedMath → OptimizedMath | 356 → 350 | **−6** | 328 → 322 | **−6** |
| 6 — storage slot packing | 2.sol | InefficientStorage → OptimizedStorage | 684 → 686 | **+2** | 656 → 658 | **+2** |

### The +2 on Pattern 6 is a finding, not an error

Slot packing reorders state variables; it does not remove code. It saves
~20,000 gas per eliminated cold `SSTORE` at **runtime**, while adding two bytes
of code. This is worth one sentence in the paper: it shows bytecode size is the
wrong success metric for storage-layout optimizations, and it is a much stronger
argument than a fabricated reduction.

## Two gaps, stated plainly

**Pattern 1 (payable constructor) — 3.sol is not a valid pair.**
`NonPayableConstructor` declares an extra `uint256 public balance;` that
`PayableConstructor` does not. That extra public variable generates a getter,
which accounts for most of the raw 439 → 318 difference. Delete that one line
and recompile to get the true payable-constructor delta (expect roughly 10–20
bytes, since the saving is the `CALLVALUE`/`ISZERO`/`REVERT` guard).

**Pattern 5 (storage reset / gas refund) — no demo pair exists.**
None of the nine files in `MTP smart contracts/` contains a before/after pair
for this pattern. Either write one, or drop Pattern 5 from Table III and note
in the caption that the refund is a runtime-gas effect with no bytecode
component (which is true — `delete x` and `x = 0` compile to the same
`SSTORE`).

## Suggested caption

> Bytecode size before and after applying each optimization, compiled with
> solc 0.8.26 (optimizer disabled). Sizes are the `evm.bytecode.object` and
> `evm.deployedBytecode.object` hex string lengths divided by two. Each pair is
> a minimal edit isolating a single pattern. Pattern 6 increases code size by
> two bytes: slot packing reduces runtime storage cost, not code size.
