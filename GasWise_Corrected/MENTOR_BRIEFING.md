# GasWise — Change Log for Mentor Review

Prepared 6 August 2026. Every number below is reproducible from `GasWise_Corrected/`.

---

## 1. Summary in one paragraph

The analyser had nine defects that changed reported results. All nine are fixed, the full
analysis was re-run from scratch, and all five experiments in `Experiments-hiren.docx` were
executed with measured data. The headline prevalence figures fell (94.90% → 68.74%) and the
most-cited finding in the conclusion was wrong by 94% (bit-shift occurrences 33,249 → 1,583).
Detection precision, now measured properly on held-out samples, is 100% (95% CI [98.0, 100.0],
n = 191). The paper's core thesis — that pattern frequency does not predict gas impact — is
better supported by the corrected data than by the original.

---

## 2. Experiment status: all five complete

| # | Experiment | Table | Status | Evidence |
|---|---|---|---|---|
| 1 | Detection accuracy | V | Run — 3 sampling rounds, 591 detections hand-adjudicated | `validation/*_ADJUDICATED.csv` |
| 2 | Comparison with existing tools | VI | Run — GasWise vs Slither 0.11.6, same 100 contracts | `results/exp2_checkpoint.json` |
| 3 | Compiler version study | VII | Run — real solc 0.8.20 vs 0.8.26 compilation | `results/exp3_raw.json` |
| 4 | Runtime scalability | VIII | Run — 4 batch sizes, fresh process each | `results/exp4_raw.json` |
| — | Severity analysis | IX | Computed from corrected full-corpus run | `results/aggregate_stats.json` |

---

## 3. The nine defects

Each is pinned by a regression test in `code/test_detection.py` (19 cases, all passing). Every
test fails against the original `main5.py`.

| # | Defect | Effect on results |
|---|---|---|
| D0 | Every script collected files with `endswith('.sol')`, which matched macOS AppleDouble stubs (`._NAME.sol`). 664 of 1,354 directory entries — 49% — were binary junk, not Solidity | All dataset sizes wrong; "1,354 contracts" was never 1,354 contracts |
| D1 | Non-payable-constructor check looked for `ModifierInvocationContext[text()='payable']`, but `payable` on a constructor parses as `StateMutabilityContext`. The test never matched | `constructor() public payable` was reported as non-payable — every constructor flagged |
| D2 | Bit-shift detector counted every `ExpressionContext` containing `*` or `/`: non-powers-of-two (not optimisable) and nested/parenthesised duplicates of the same operation | 3 real operations → count of 6. Corpus-wide: 33,249 reported vs 1,583 actual (**94% overcount**) |
| D3 | Gas-refund used substring `contains(text(),'=0')`, matching `h = 0x1F` and `m = 007`; and had no storage/local distinction, so `uint256 localVar = 0` earned a 15,000-gas "refund" | ~31% of refund instances were false |
| D4 | Memory→calldata accepted any non-`internal`/`private` function, i.e. including `public`. `calldata` is illegal for `public` parameters before Solidity 0.6.9 | Every suggestion would have failed to compile. Corrected count: **0 instances corpus-wide** |
| D5 | Storage packing: (a) `=` instead of `+=` inside a per-contract loop, so only the last contract in a file counted; (b) key missing from the initialiser; (c) `wasted_bytes // 32` is not the number of slots a reorder saves | Undercounted, and `uint8, uint256, uint8` (a real 1-slot saving) reported nothing |
| D6 | Storage-packing detections printed no `Line:` field, and the sampler only recorded a detection when `Line:` followed | Pattern was **silently absent from every manual-validation sample** — that is why it was blank in both existing CSVs |
| D7 | Printed savings contradicted the constants used: "~3 gas" printed vs 2 used; "~5 gas" printed vs 17 used | Internal inconsistency a reviewer would catch |
| D8 | `i++` → `++i` proposed even where the value is used (`uint z = i++`, `a[k++]`) | Behaviour-changing rewrites recommended |
| D9 | `XMLGenerator` called `ctx.getText()` on every node; `getText()` re-walks the whole subtree | IR construction quadratic — contradicts the paper's O(n) claim. Fixed; 22% faster |

Four further false-positive classes were found *during* the manual validation and fixed:
compile-time constant folding (`2 * 32` is folded by solc — no runtime opcode to optimise),
zero-writes inside constructors (storage is already zero — no refund), the same for pre-0.5.0
constructors, and mapping types being sized as 20-byte addresses in the packing analysis
(a descendant XPath search was reaching into the mapping's *key* type).

---

## 4. Numbers that change in the paper

### Abstract and conclusion

| Draft | Corrected |
|---|---|
| 1,354 contracts analysed | **2,511** unique contracts |
| 94.90% have ≥1 pattern | **68.74%** (all) / **76.91%** (clean-parse subset, n=1,676) |
| 37.59% with savings > 5,000 gas | **42.45%** |
| Bit Shifting: 1,093 contracts, 33,249 occurrences, "most frequently encountered" | **510 contracts, 1,583 occurrences — and not the most frequent.** Post Increment is (971 contracts, 6,017 occurrences) |
| Storage Slots: 509 contracts, 757 occurrences | **649 contracts, 774 occurrences** |
| "six gas-expensive patterns" | Only **five** occur in this corpus; Memory→Calldata has 0 |

**Where 1,354 came from.** `generate_charts_data.py` deduplicates on
`['estimated_gas','bytecode_length'] + pattern_cols` — an *analysis-result signature*, not a
contract identity. It merges distinct contracts that happen to share a signature. Deduplicating
by SHA-256 of file content, the defensible definition, gives 2,511.

### Figures 9 and 10 — must be redrawn

| Pattern | Contracts (draft → corrected) | Occurrences (draft → corrected) |
|---|---|---|
| Bit Shifting | 1,093 → **510** | 33,249 → **1,583** |
| Storage Reset / Gas Refund | 862 → **1,063** | 3,252 → **3,354** |
| Post Increment | 602 → **971** | 3,754 → **6,017** |
| Non-Payable Constructor | 594 → **853** | 1,146 → **1,498** |
| Storage Slot Packing | 509 → **649** | 757 → **774** |
| Memory → Calldata | 12 → **0** | 24 → **0** |
| **Total** | | 42,182 → **13,226** |

---

## 5. New results, ready to quote

### Table V — detection accuracy

**100.0% precision, 95% CI [98.0, 100.0], n = 191 adjudicated detections.**

Method matters here and is worth presenting: three sampling rounds were run, because measuring
precision on the same sample used to find bugs is optimistically biased.

| Round | Seed | Role | Adjudicated | FPs |
|---|---|---|---|---|
| R1 | 20260806 | Discovery — found 4 FP classes | 200 | — (not a valid estimate) |
| R2 | 99991 | Held-out after R1 fixes — found 1 more FP class | 200 | 1 (99.5%) |
| R3 | 424242 | Held-out after R2 fix — clean | 191 | 0 (**100.0%**) |

Recall is **not** reported and is declared a limitation.

### Table VI — tool comparison (measured, not cited)

| Tool | Contracts analysed | Gas findings | Avg runtime |
|---|---|---|---|
| GasWise | **100 / 100** | 638 | 0.777 s |
| Slither 0.11.6 | **87 / 100** | 290 (impact "Optimization") | 3.670 s |

The applicability gap is itself a result: Slither requires successful compilation and failed on
13 of 100 contracts; GasWise works on the parse tree and needs no compiler. Slither returned
6,894 findings in total, only 290 of them gas-related.

SmartCheck is **excluded** — it is an unmaintained JVM artifact that could not be installed. No
numbers are given for it rather than fabricated ones.

### Table VII — compiler study (real compilation)

| Compiler | Optimizer | Mean deploy bytecode | Mean GasWise patterns |
|---|---|---|---|
| solc 0.8.20 | off | 1,159.0 B | 0.89 |
| solc 0.8.20 | on | 669.6 B | 0.89 |
| solc 0.8.26 | off | 1,148.8 B | 0.89 |
| solc 0.8.26 | on | 658.9 B | 0.89 |

**Version effect: −0.88% (optimizer off), −1.59% (on). Optimizer effect: −42.64%.**

The finding: upgrading the compiler does not remove source-level inefficiencies. The version
change is second-order next to both the optimizer and the source patterns GasWise targets — so
compiler upgrades and source-level optimisation are complementary, not substitutes. The GasWise
column is constant **by construction**, and the table says so explicitly rather than presenting
it as a discovery.

*Corpus caveat to state aloud:* run on the 9 pattern-demo contracts in `MTP smart contracts/`,
the only 0.8.x Solidity in the project. The main corpus is 93.5% 0.4.x with exactly **1**
contract at ≥0.8, and 0.4.x does not compile under 0.8.x.

### Table VIII — scalability

| Contracts | Runtime (s) | ms/contract | Peak RSS (MB) |
|---|---|---|---|
| 50 | 25.32 | 506.48 | 50.93 |
| 100 | 45.54 | 455.42 | 52.57 |
| 200 | 81.32 | 406.62 | 53.09 |
| 300 | 135.79 | 452.62 | 53.87 |

6× input → 5.4× runtime; per-contract cost flat in [407, 506] ms. Memory flat at ~53 MB.

### Table IX — severity

| Pattern | Contracts | Instances | Gas/instance | Aggregate | Share | Severity |
|---|---|---|---|---|---|---|
| Storage Reset (Gas Refund) | 1,063 | 3,354 | 4,800 | 16,099,200 | 50.33% | High |
| Storage Slot Packing | 649 | 774 | 20,000 | 15,480,000 | 48.40% | High |
| Non-Payable Constructor | 853 | 1,498 | 200 | 299,600 | 0.94% | Low |
| Post Increment | 971 | 6,017 | 17 | 102,289 | 0.32% | Low |
| Bit Shifting | 510 | 1,583 | 2 | 3,166 | 0.01% | Low |
| Memory → Calldata | 0 | 0 | 320 | 0 | 0.00% | Not observed |

**This is the paper's thesis, cleanly demonstrated:** the most *frequent* pattern (Post
Increment, 6,017 instances) carries 0.32% of the value; two patterns carry 98.7%.

---

## 6. Two decisions for you

Both change Table IX's totals. Neither is a bug — they are modelling parameters inherited from
`main5.py` that need a supervisor's call.

1. **Storage refund: 15,000 → 4,800.** The 15,000 figure is the *pre-London* SSTORE refund.
   EIP-3529 (August 2021) cut it to 4,800. 15,000 is factually wrong for current mainnet.
   Currently set to 4,800; both constants are in `code/gaswise_core.py`.

2. **Post-increment: 17 gas.** Unsourced, and contradicted by the tool's own printed text
   ("~5 gas"). The commonly cited value is ~5 gas for *local* loop counters; for storage
   variables the SLOAD/SSTORE dominates and the difference is near zero. Needs a citation or a
   measurement.

---

## 7. Remaining risks — say these before you're asked

- **Precision is 100% on 191 sampled detections, not all 13,226.** The upper bound on the true
  false-positive rate is about 2%. Quote the CI, never a bare 100%.
- **Recall is entirely unmeasured.** We do not know what the tool misses.
- **835 of 2,511 contracts parse with syntax errors** and are included in totals. Results are
  reported over both the full set and the 1,676 clean-parse subset.
- **No type inference.** A contract doing `int x; x / 2` would be a false positive we cannot
  currently detect. None appeared in the samples, but the tool cannot rule it out.
- **Tables II and III are unverified.** They are manual Remix measurements outside the pipeline.
  Note also that `generate_charts_data.py` clamped values post hoc
  (`gas_savings = min(gas_savings, estimated_gas)`) — if those clamped numbers reached Tables
  II/III, they are not raw tool output and must be labelled.
- **Experiment 3 rests on 9 contracts.** Small. Honest, but small.
- **Non-payable constructors are counted per contract definition, not per deployed contract**,
  so inherited base constructors are counted separately.
- **The adjudication was performed by one reviewer.** A second pass over
  `validation/*_ADJUDICATED.csv` would strengthen the claim.

---

## 8. Before submission

1. Redraw Figures 9 and 10 from `results/aggregate_stats.json`.
2. Update the abstract, Section IV.A, and the conclusion with the corrected numbers (draft
   replacement text in `PAPER_REVISED_SECTIONS.md`).
3. Soften the O(n) claim in Section IV.D — ANTLR's ALL(\*) parsing is not linear in the worst
   case, and profiling shows 97% of runtime in `adaptivePredict`. The measured *per-contract*
   cost is flat, which is the claim the data supports.
4. Verify Tables II and III independently.
5. **Remove the hardcoded Alchemy API key** at `Tool Code/gasestimate.py:109` before submitting
   any artifact.
6. Delete `MTP/generate_task1_csv.py` (repo root) — a stub whose `main()` does nothing. The
   working copy is in `Tool Code/`.

---

## 9. Reproducing

```bash
cd GasWise_Corrected/code
pip install antlr4-python3-runtime==4.13.2 lxml
python3 test_detection.py        # 19 ground-truth cases
python3 build_dataset.py         # 4,294 files -> 2,511 unique
python3 run_full_analysis.py     # full corpus, resumable
python3 exp1_build_sample.py && python3 exp1_adjudicate.py
python3 exp2_tool_comparison.py --contracts 100     # needs slither + solc
python3 exp3_compiler_study.py                      # needs solc 0.8.20 + 0.8.26
python3 exp4_scalability.py --batch 50              # repeat per size
python3 exp4_scalability.py
```

Experiments 2 and 3 were run here against the npm (Emscripten) solc builds via
`code/solc_shim.js`, a CLI shim exposing `--version`, `--standard-json` and `--combined-json`.
It performs no analysis itself — it forwards sources to the real compiler. On a machine with
`solc-select` and native binaries, the shim is unnecessary.
