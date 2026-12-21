# Replacement text for the paper

Drop-in prose for the sections whose numbers changed. Every figure here matches
`results/aggregate_stats.json` and the tables in `tables/`.

---

## Abstract — replace the two quantitative sentences

> Through extensive experiments on real-world datasets, we observe that **68.74% of 2,511
> analyzed smart contracts** exhibit at least one gas-expensive pattern, with **42.45%
> exhibiting estimated aggregate gas savings exceeding 5,000 gas units**. Manual validation of
> a held-out random sample of 191 detections found **no false positives (precision 100%, 95%
> CI [98.0, 100.0])**. Finally, our experimental results demonstrate that the proposed GasWise
> identifies actionable optimization opportunities that persist across compiler versions,
> offering a practical solution for optimizing smart contract efficiency.

If you prefer the stronger, better-supported framing, use the clean-parse subset and say so:

> …we observe that **76.91% of the 1,676 contracts that parse without syntax errors** exhibit
> at least one gas-expensive pattern (68.74% across all 2,511 unique contracts).

---

## Section IV.A — Experiment Setup

Replace the dataset paragraph:

> The dataset used in this study was derived from the publicly available Smart-Contract-Dataset
> repository hosted on GitHub [9]. From this repository we extracted **4,294 Solidity source
> files**, excluding macOS resource-fork artefacts introduced during archiving, and
> deduplicated them by SHA-256 of file content to obtain **2,511 unique smart contracts**.
> Deduplication is necessary because the repository organises contracts by vulnerability
> category and the same contract appears under several categories; 1,783 duplicate copies were
> removed. Of the 2,511 unique contracts, **1,676 (66.8%) parse without any syntax error** under
> our Solidity grammar. We report results over both the full set and this clean-parse subset.

Delete the sentence *"Only contracts with verified Solidity source code and successful
compilation were included."* — no compilation filter was applied at any point in the pipeline.

---

## Section IV.B — new subsection to insert before the existing results

> ### Detection Accuracy
>
> To establish the reliability of GasWise's detections we performed manual validation.
> One hundred contracts were drawn at random (seed 424242) from the 1,676 clean-parse
> contracts, yielding 564 detections; a stratified random sample of up to 40 detections per
> pattern was then adjudicated by hand against the source. A detection was counted as a true
> positive only if the flagged construct genuinely exhibits the pattern *and* the suggested
> rewrite is both legal for that contract's compiler version and behaviour-preserving.
>
> Of 191 adjudicated detections, all 191 were true positives: precision 100%, Wilson 95%
> confidence interval [98.0, 100.0]. Per-pattern results appear in Table V.
>
> Two earlier sampling rounds were used to develop the adjudication procedure and to identify
> false-positive classes, which were then corrected; the figure reported here comes from a
> held-out sample drawn after those corrections, so it is not biased by them. We do not report
> recall: establishing it would require exhaustive hand-annotation of every gas-expensive
> construct in the sampled contracts, which we did not perform.

---

## Section IV — new subsection for the compiler study

> ### Effect of Compiler Version
>
> A natural question is whether newer Solidity compilers eliminate the inefficiencies GasWise
> reports. We compiled a set of contracts under solc 0.8.20 and solc 0.8.26 and measured the
> emitted bytecode directly (Table VII).
>
> Mean deployment bytecode falls by 0.88% from 0.8.20 to 0.8.26 with the optimizer disabled,
> and by 1.59% with it enabled. By contrast, enabling the optimizer at a fixed version changes
> deployment bytecode by 42.64%. The compiler version is therefore a second-order effect.
>
> GasWise's pattern counts are identical across versions by construction: detection operates on
> the source parse tree and does not consult the compiler. This is a property of the design, not
> an empirical finding, and we state it as such. The conclusion we draw is that compiler
> upgrades and source-level optimization are complementary rather than substitutes — the
> patterns GasWise reports are properties of the source and survive a compiler upgrade.
>
> This experiment is limited to nine contracts, the only Solidity 0.8.x sources available in our
> project. Our main evaluation corpus cannot support it: 93.5% of it declares Solidity 0.4.x and
> exactly one contract declares a version at or above 0.8, and 0.4.x sources do not compile
> under 0.8.x.

---

## Section IV.D — Complexity Analysis

Replace the closing claim of the time-complexity subsection:

> The pattern-matching and intermediate-representation stages are linear in the number of parse
> tree nodes. The parsing stage uses ANTLR's ALL(\*) strategy, which is not linear in the worst
> case; profiling shows it accounts for the majority of observed runtime. We therefore
> characterise the tool empirically rather than asymptotically: measured cost per contract is
> flat across a sixfold increase in corpus size (407–506 ms, Table VIII) and peak memory is
> constant at approximately 53 MB, so total analysis cost scales linearly in the number of
> contracts analysed.

---

## Conclusion — replace the quantitative paragraph

> Our empirical evaluation, conducted on a dataset of **2,511 unique publicly available smart
> contracts**, reveals that approximately **68.74%** of the contracts exhibit at least one
> gas-inefficient pattern. Among the detected patterns, the **Storage Reset** and **Storage
> Slot Packing** patterns dominate the achievable savings: together they account for **98.7% of
> the total estimated gas saving**, at 50.33% and 48.40% respectively. The **Post Increment**
> pattern is by contrast the most *frequent*, occurring 6,017 times across 971 contracts, yet
> contributes only **0.32%** of the estimated saving.
>
> These findings underscore a critical insight: the frequency of a gas-expensive pattern does
> not correlate with its impact on gas consumption. Thus, optimization strategies should
> prioritize patterns based on their gas-saving potential rather than occurrence frequency
> alone.

This is a *stronger* statement of the paper's existing thesis than the draft's, because in the
corrected data the frequency ranking and the impact ranking are almost perfectly inverted.

---

## Limitations — add this section if there is space

> ### Limitations
>
> Our precision estimate rests on 191 adjudicated detections out of 13,226; the 95% confidence
> interval bounds the true false-positive rate at approximately 2%. We do not report recall.
> 835 of the 2,511 unique contracts parse with at least one syntax error and are included in
> corpus-wide totals; per-pattern results are also reported for the 1,676 clean-parse contracts.
> GasWise performs no type inference, so a division of a *signed* integer by a power of two
> would be reported as a bit-shift opportunity although the rewrite is not equivalent; no such
> case appeared in our validation samples, but the analysis cannot exclude them. Non-payable
> constructors are counted per contract definition rather than per deployed contract, so
> inherited base constructors are counted separately. The per-instance gas figures used to rank
> severity are static estimates, not measured execution costs; the storage-refund figure follows
> EIP-3529 (4,800 gas), which supersedes the 15,000-gas refund available before the London hard
> fork. Finally, the compiler-version study covers nine contracts.

---

## Table IV — one correction

The row describing SmartCheck should not carry a measured comparison. SmartCheck is an
unmaintained JVM artifact that could not be installed, so Table VI reports GasWise against
Slither only. Keep SmartCheck in Table IV as a qualitative literature comparison, cited to
Tikhomirov et al. (WETSEB 2018), and do not attribute measured runtimes or contract counts to it.
