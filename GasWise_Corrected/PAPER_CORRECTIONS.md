# GasWise — Corrections Required Before IEEE Submission

Scope: every experiment in `Experiments-hiren.docx` (Experiments 1–4 + severity analysis) and
every quantitative claim in `HIren_2026_Smart_Contract_Gas_Optimizer_IEEE__Copy_ (3).pdf` that
derives from the tool.

**Headline: the draft cannot be submitted as-is.** Nine defects in the analyser produced the
numbers in the abstract, Fig. 9, Fig. 10, the conclusion and Tables VI–IX. Every one has been
fixed, the analysis re-run end to end, and each table regenerated from measured data. The
corrected numbers differ substantially — the most-cited finding in the conclusion falls by 94%.

Everything below is reproducible from `GasWise_Corrected/`. Nothing is estimated or carried
over from the old run.

---

## Part 1 — Numbers in the paper that must change

### Abstract and Conclusion

| Claim in draft | Status | Corrected value |
|---|---|---|
| "1,354 analyzed smart contracts" | **Wrong** | **2,511** unique contracts |
| "94.90% exhibit at least one gas-expensive pattern" | **Wrong** | **68.74%** (all) / **76.91%** (clean-parse subset, N=1,676) |
| "37.59% exhibiting estimated aggregate gas savings exceeding 5,000 gas" | **Wrong** | **42.45%** exceed 5,000 gas |
| "Bit Shifting … observed in 1,093 contracts with 33,249 occurrences, making it the most frequently encountered" | **Wrong** | **510 contracts, 1,583 occurrences** — and it is *not* the most frequent. Post Increment is (971 contracts, 6,017 occurrences) |
| "Inefficient Storage Slots … 509 contracts with 757 occurrences" | **Wrong** | **649 contracts, 774 occurrences** |
| "six common gas-expensive patterns" | **Unsupported** | Only **five** occur in this corpus. Memory→Calldata has **0** instances (see D4) |

Where 1,354 came from: `generate_charts_data.py` line 12 runs
`df.drop_duplicates(subset=['estimated_gas','bytecode_length'] + pattern_cols)` over
8,314 CSV rows. That deduplicates by *analysis-result signature*, not by contract. It collapses
distinct contracts that happen to share a signature, and it silently absorbed the 4,285 junk
rows (see D0). It is not a count of contracts. Deduplicating by SHA-256 of file content — the
defensible definition — gives 2,511.

### Fig. 9 (occurrences per pattern) and Fig. 10 (contracts per pattern)

Both figures must be redrawn. Full comparison:

| Pattern | Fig. 10 contracts (draft) | Corrected | Fig. 9 occurrences (draft) | Corrected |
|---|---|---|---|---|
| Bit Shifting | 1,093 | **510** | 33,249 | **1,583** |
| Storage Reset / Gas Refund | 862 | **1,063** | 3,252 | **3,354** |
| Post Increment | 602 | **971** | 3,754 | **6,017** |
| Non-Payable Constructor | 594 | **853** | 1,146 | **1,498** |
| Storage Slot Packing | 509 | **649** | 757 | **774** |
| Memory → Calldata | 12 | **0** | 24 | **0** |
| **Total instances** | | | **42,182** | **13,226** |

Note the two figures are drawn on different denominators (1,354 vs 2,511 contracts), so the
"contracts affected" columns are not directly comparable as counts — but the *shares* also move:
Bit Shifting falls from 80.7% of contracts to 20.3%, and Post Increment rises from 44.5% to
38.7% while becoming the most frequent pattern by instance count.

### Section IV.A — Experiment Setup

> "we analyzed 1,354 unique smart contracts … Only contracts with verified Solidity source code
> and successful compilation were included."

Both halves are unsupported. The count is wrong (above), and **no compilation filter was ever
applied** — the pipeline never compiled anything for inclusion purposes. Of the 2,511 unique
contracts, **1,676 (66.8%) parse without a single ANTLR syntax error**; the remaining 835 parse
with errors and were previously included silently.

Suggested replacement:

> We analysed 2,511 unique smart contracts, obtained by taking the 4,294 Solidity files in the
> repository and deduplicating by SHA-256 of file content. Of these, 1,676 (66.8%) parse without
> syntax errors under our Solidity grammar; we report results over both the full set and this
> subset.

### Section IV.D — Complexity Analysis

> "T(n) = O(n) … This linear complexity ensures that the tool scales efficiently"

The O(n) claim does not hold for the implementation as written, for two independent reasons:

1. `XMLGenerator.enterEveryRule` called `ctx.getText()` on **every** node. `getText()` re-walks
   the whole subtree, so IR construction cost Σ(subtree sizes) — quadratic in tree depth.
   **Fixed** (F8): text is now assembled bottom-up in one pass, producing identical strings.
2. ANTLR's ALL(*) parsing strategy is not O(n) in the worst case. Profiling shows **97% of
   runtime is in `adaptivePredict`**, dominated by the ambiguous `expression` rule.

The measured per-contract cost is flat across batch sizes (Table VIII), which supports linear
scaling *in the number of contracts*. Recommend rewording the claim to that, and citing ALL(*)
complexity honestly rather than asserting O(n) for parsing.

### Tables II and III (Remix gas / bytecode measurements)

**Not verified.** These are manual Remix IDE measurements on hand-picked contracts and are the
only numbers in the paper not produced by the pipeline, so they could not be checked here. Two
things to confirm before submission:

- The contracts named in Tables II/III were selected by `generate_charts_data.py`, which applied
  post-hoc clamping (`gas_savings = min(gas_savings, estimated_gas)` and a bytecode clamp). If
  the reported "GasWise estimated saving" column came from that clamped data, it is not the
  tool's raw output and must be labelled.
- All pattern-count-derived values in those tables inherit the defects below.

---

## Part 2 — Defects found and fixed

Each is pinned by a test in `code/test_detection.py` (19 cases, all passing). Every test fails
against the original `main5.py` logic.

### D0 — 49% of the "dataset" was not Solidity

The dataset directory was unzipped from a macOS archive and contains an AppleDouble resource
fork (`._NAME.sol`) beside every real file, plus a full `__MACOSX/` mirror. Every script
collected files with `[f for f in os.listdir(d) if f.endswith('.sol')]`, which matches these
binary stubs. In `gaswise_official_dataset/`, `os.listdir` returns 1,354 entries of which
**664 (49%) are junk**. In `huge_dataset_report.csv`, **4,285 of 8,314 rows** are junk files.
They failed to parse and were swallowed by `except Exception: pass`.

Fixed in `build_dataset.py`: excludes `._*` and `__MACOSX/`, then deduplicates by content hash.

### D1 — Every constructor was flagged, including payable ones

XPath looked for `ModifierInvocationContext[text()='payable']`. On a constructor, `payable`
parses as `ModifierListContext/StateMutabilityContext`. So the "not payable" test never matched
anything and **`constructor() public payable` was reported as non-payable**.

### D2 — "Bit Shifting" counted every multiplication and division in the codebase

The XPath was `//ExpressionContext[contains(text(),'*') or contains(text(),'/')]`. It counted:

- operations by non-powers-of-two, which cannot become shifts at all;
- the same operation many times, because ANTLR nests `ExpressionContext` (parenthesised and
  enclosing nodes each match).

Measured: a contract with **3** mul/div operations, only **1** optimisable, produced a count of
**6**. Separately, `handle_bitshift_optimization` only *printed* power-of-two cases, so the
count feeding Fig. 9 / Table IX never matched what the tool actually reported to a user.

This single defect is why the draft claims 33,249 bit-shift occurrences. The true figure is
1,583 — a **94% overcount**, and it inverts the conclusion's claim about which pattern is most
frequent.

Also fixed (S3): expressions solc constant-folds (`2 * 32`, `TOTAL_SUPPLY * 16` where
`TOTAL_SUPPLY` is `constant`) emit no runtime opcode and were being reported as savings.

### D3 — "Gas refund" matched hex literals and local variables

`contains(text(),'=0')` is a substring test. It matched `h = 0x1F` and `m = 007`. It also had no
storage/local distinction, so `uint256 localVar = 0` — which touches no storage slot — was
credited a full 15,000-gas refund.

Fixed: exact zero-assignment match, plus symbol resolution against the enclosing contract's
state variables and the enclosing function's locals/parameters (S2). Removed ~31% of instances.

Two further false-positive classes found during validation and fixed:
- **S5**: zero-writes inside a constructor. Storage is already zero during construction, so the
  write clears nothing and earns no refund.
- **S5b**: the same for pre-0.5.0 constructors (a function named after its contract). Found in
  the *held-out* validation round — see Part 3.

### D4 — Memory→Calldata proposed code that does not compile

The filter accepted any function that was not `internal`/`private`, i.e. including `public`.
`calldata` is only a legal storage location for **`external`** parameters in Solidity < 0.6.9,
and the corpus is 93.5% Solidity 0.4.x. Sampling the functions this rule fired on found
**161 public, 0 external** — every suggestion would have been rejected by the compiler.

Restricted to `external`. **Result: 0 instances in the entire corpus.** This is an honest
finding and needs to be stated: the paper's sixth pattern does not occur in the evaluation data.

### D5 — Storage-slot packing was computed three different wrong ways

1. `self.pattern_occurrences['inefficient_storage_slots'] = wasted_space // 32` — plain
   assignment inside a per-contract loop, so in a multi-contract file **only the last contract
   survived**.
2. The key was missing from the `pattern_occurrences` initialiser, so it was absent entirely
   from some CSV rows.
3. `wasted_bytes // 32` is not the number of slots a reordering saves. A contract with
   `uint8, uint256, uint8` needs 3 slots and can be reordered to 2 — a real saving of 1 — but
   `31 // 32 = 0`, so it reported nothing.

Replaced with a direct computation: slots in declaration order minus slots after first-fit-
decreasing reordering, which is exactly reproducible by hand.

A further defect was found here **during manual validation** (see Part 3): a descendant search
for `ElementaryTypeNameContext` reached inside mapping *key* types, so
`mapping(address => uint256)` was sized as a 20-byte address and packed with small variables.
Mappings always occupy a full slot and never pack. The same search returned the *type* name
instead of the variable name for declarations like `Guess[] public guesses`.

### D6 — Storage packing could never appear in Experiment 1

`detect_inefficient_packing` printed a detection header but no `Line:` field, and
`generate_task1_csv.py` only recorded a detection when it saw `Line:` immediately after. So this
pattern was **silently dropped from every manual-validation sample**, which is why "Storage Slot
Packing" was blank in both existing validation CSVs.

### D7 — Reported savings contradicted the savings actually used

The tool printed "Potential savings: ~3 gas per operation" for bit shifting while computing with
a constant of 2, and "~5 gas" for post-increment while computing with 17. Single-sourced now.

### D8 — Post-increment rewrites that change behaviour

`i++` → `++i` is only safe where the value is discarded. In `uint z = i++;` or `a[k++]` the
post-increment value is *used*. Now restricted to statement and for-loop-update positions.

### D9 — Quadratic IR construction

See Complexity Analysis above. Fixed; measured 22% faster.

---

## Part 3 — Experiment 1 (Table V): how precision was actually established

The methodology asks for manual inspection of every detection in 100 random contracts. That is
several hundred detections, so adjudication used a stratified random sample of up to 40 per
pattern, and precision is reported with Wilson 95% confidence intervals.

Critically, **three rounds** were run, because measuring precision on the same sample used to
find the bugs is optimistically biased:

| Round | Seed | Role | Adjudicated | FPs | Precision |
|---|---|---|---|---|---|
| R1 | 20260806 | Discovery — found 4 FP classes (constant folding, constructor zero-init, mapping mis-sizing, public-calldata) | 200 | — | not a valid estimate |
| R2 | 99991 | Held-out after R1 fixes — found 1 new FP class (pre-0.5.0 constructors) | 200 | 1 | 99.5% |
| R3 | 424242 | Held-out after R2 fix — no new FPs | 191 | 0 | **100.0%** |

**Reported: 100.0% precision, 95% CI [98.0, 100.0], n = 191.**

The three FP classes found in R1 and the one in R2 are exactly the D2/D3/D4/D5 items above —
they were found by reading source, not by inspection of the code. Every adjudicated detection is
in `validation/*_ADJUDICATED.csv` with file, line, matched expression, source context and
verdict, so any reviewer can re-check them.

**Report the CI, not the bare 100%.** A reviewer will not believe an unqualified 100%, and the
honest reading is "no false positives in 191 adjudicated detections, upper bound on FP rate
about 2%".

**Recall is not reported** and should be declared a limitation. Establishing it needs exhaustive
hand-annotation of every gas-expensive construct in the sampled contracts, which was not done.
Do not estimate it.

---

## Part 4 — Status of each experiment

| Experiment | Table | Status |
|---|---|---|
| 1. Detection accuracy | V | **Done, measured.** 3 rounds, 591 adjudications total |
| 2. Tool comparison | VI | **Partial.** GasWise measured (100 contracts, 0.7059 s/contract). Slither and SmartCheck could not run — the authoring sandbox has no access to `binaries.soliditylang.org`, so solc could not be installed. Script is correct and ready; run it on your machine |
| 3. Compiler version study | VII | **Cannot be done on this corpus, and this is the finding.** Only **1 of 2,511** contracts declares Solidity ≥0.8; 93.5% are 0.4.x, which does not compile under 0.8.x at all |
| 4. Runtime scalability | VIII | **Done, measured.** 50/100/200/300 contracts, fresh process per batch |
| Severity analysis | IX | **Done, computed** from the corrected full-corpus run |

### What you must do before submitting

1. **Run Experiment 2 on your machine.** `pip install slither-analyzer solc-select`, then
   `solc-select install 0.4.25 && solc-select use 0.4.25`, then
   `python3 code/exp2_tool_comparison.py --contracts 100`. It will fill in the two rows it
   currently marks "not run". Do not fill them by hand.

2. **Decide Experiment 3.** Either state the design property (GasWise is compiler-invariant by
   construction — true, needs no experiment) and record the corpus limitation, or assemble a
   second ≥0.8.20 corpus and run `code/exp3_compiler_study.py`. The current draft's Table VII
   must not be submitted; it reports a tautology as a measurement.

3. **Confirm two gas constants with your advisor.** Both change the totals in Table IX:
   - **Storage refund: 15,000 → 4,800.** The 15,000 figure is the *pre-London* SSTORE refund.
     EIP-3529 (Aug 2021) reduced it to 4,800. 15,000 is factually wrong for current mainnet.
     Both are defined in `gaswise_core.py`; flip `SSTORE_REFUND` if you disagree.
   - **Post-increment: 17 gas.** Unsourced, inherited from `main5.py`, and contradicted by the
     tool's own printed text ("~5 gas"). The commonly cited figure is ~5 gas for *local* loop
     counters; for storage variables the SLOAD/SSTORE dominates and the difference is near zero.
     This one needs a citation or a measurement.

4. **Redraw Figures 9 and 10** from `results/aggregate_stats.json`.

5. **Verify Tables II and III** independently — they are the only numbers not regenerated here.

6. **Housekeeping:** `Tool Code/gasestimate.py` line 109 contains a live Alchemy API key in
   plaintext. Remove it before any artifact submission. `MTP/generate_task1_csv.py` (repo root)
   is a broken stub whose `main()` does nothing — delete it; the working copy is in `Tool Code/`.

---

## Part 5 — What is honestly strong here

Do not undersell the corrected result. After the fixes:

- **100% precision on 191 held-out adjudicated detections**, CI [98.0, 100.0]. That is a better
  headline than an unverified 94.90% prevalence claim.
- **A clean severity finding that supports the paper's actual thesis.** Storage Reset (50.3% of
  total estimated saving) and Storage Slot Packing (48.4%) account for 98.7% of the value, while
  Post Increment is the most *frequent* pattern (6,017 instances) at 0.32% of the value. The
  conclusion already argues "frequency does not correlate with impact" — the corrected data
  supports that claim far more cleanly than the old data did, where the mis-counted Bit Shifting
  pattern dominated the frequency axis for spurious reasons.
- **Flat per-contract runtime** across a 6× input range (407–506 ms), which is the scalability
  claim you wanted.
- **A reproducible artifact**: content-hash-deduplicated manifest, 19 ground-truth unit tests,
  seeded sampling, and per-detection adjudication sheets.

---

## Reproducing everything

```bash
cd GasWise_Corrected/code
pip install antlr4-python3-runtime==4.13.2 lxml

python3 test_detection.py           # 19 ground-truth cases
python3 build_dataset.py            # -> 2,511 unique contracts
python3 run_full_analysis.py        # -> full corpus report + aggregate stats
python3 exp1_build_sample.py && python3 exp1_adjudicate.py   # Table V
python3 exp2_tool_comparison.py --contracts 100              # Table VI
python3 exp3_compiler_study.py --contracts 30                # Table VII
python3 exp4_scalability.py --batch 50   # repeat per size, then:
python3 exp4_scalability.py                                  # Tables VIII + IX
```

`run_full_analysis.py` checkpoints to `checkpoint.jsonl` and is resumable; set
`GASWISE_BUDGET` (seconds) and `GASWISE_PROCS` to suit your machine.
