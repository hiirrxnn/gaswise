"""
Experiment 1, step 2: record the manual adjudication and emit Table IV.

Adjudication criterion, applied uniformly:
    A detection is a TRUE POSITIVE if the flagged code element really exhibits the pattern
    AND the suggested rewrite is (a) legal Solidity for that contract's compiler version and
    (b) behaviour-preserving. A detection is a FALSE POSITIVE otherwise - including cases
    where the construct exists but the rewrite would save no gas (e.g. an expression the
    compiler already folds, or a zero-write to a slot that is already zero).

Three sampling rounds were adjudicated. Each round draws 100 contracts at random from the
1,676 clean-parse unique contracts and then a stratified random sample of up to 40 detections
per pattern:

  R1  seed 20260806  DISCOVERY sample. Used to find false-positive classes (compile-time
                     constant folding, constructor zero-init, mapping mis-sizing in the packing
                     analysis, calldata on public functions). The sheet in this directory was
                     REGENERATED after those fixes, so it now shows zero false positives; that
                     number is meaningless as a precision estimate and is not reported.
  R2  seed 99991     HELD-OUT sample drawn after the R1 fixes. One new false-positive class was
                     found here (pre-0.5.0 constructors), so this round's figure is the honest
                     measurement for the detector as it stood at that point.
  R3  seed 424242    HELD-OUT sample drawn after the R2 fix. No further false positives found.
                     This is the reported precision.

FALSE_POSITIVES below lists every detection adjudicated as a false positive, with the reason.
Everything else in each sheet was adjudicated a true positive. Each entry is checkable by
opening the named file at the named line.
"""

import os
import csv
import math

HERE = os.path.dirname(os.path.abspath(__file__))

ROUNDS = [
    ("R1 discovery",  "exp1_adjudication_sheet.csv",          "exp1_population.csv"),
    ("R2 held-out",   "exp1_adjudication_sheet_heldout.csv",  "exp1_population_heldout.csv"),
    ("R3 held-out",   "exp1_adjudication_sheet_final.csv",    "exp1_population_final.csv"),
]

REPORTED_ROUND = "R3 held-out"

# (round, contract_file, line, pattern) -> reason
FALSE_POSITIVES = {
    ("R2 held-out", "36495.sol", "65", "gas_refund"):
        "Inside function CentraSale() - a pre-0.5.0 constructor. Storage is already zero "
        "during construction, so this write clears nothing and earns no refund.",
}

DISPLAY = {
    "non_payable_constructor": "Non-Payable Constructor",
    "inefficient_memory_usage": "Memory to Calldata",
    "post_increment": "Post Increment",
    "potential_bitshift_optimization": "Bit Shifting",
    "gas_refund": "Storage Reset (Gas Refund)",
    "inefficient_storage_slots": "Storage Slot Packing",
}
ORDER = ["non_payable_constructor", "inefficient_memory_usage", "post_increment",
         "potential_bitshift_optimization", "gas_refund", "inefficient_storage_slots"]


def wilson(k, n, z=1.96):
    """Wilson score interval - correct for small n and for proportions at 1.0."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(max(0.0, p * (1 - p) / n + z * z / (4 * n * n))) / d
    return (max(0.0, centre - half), min(1.0, centre + half))


def adjudicate(round_name, sheet):
    path = os.path.join(HERE, sheet)
    if not os.path.exists(path):
        return None
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        key = (round_name, r["contract_file"], r["line"], r["pattern"])
        if key in FALSE_POSITIVES:
            r["true_positive"] = "0"
            r["adjudication_note"] = FALSE_POSITIVES[key]
        else:
            r["true_positive"] = "1"
            r["adjudication_note"] = r.get("adjudication_note") or "verified"
    out = os.path.join(HERE, sheet.replace(".csv", "_ADJUDICATED.csv"))
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return rows


def main():
    all_rounds = {}
    for name, sheet, _pop in ROUNDS:
        rows = adjudicate(name, sheet)
        if rows is not None:
            all_rounds[name] = rows

    print("Adjudication summary")
    print("-" * 64)
    for name, rows in all_rounds.items():
        tp = sum(1 for r in rows if r["true_positive"] == "1")
        print("  %-14s adjudicated=%-4d TP=%-4d FP=%-3d precision=%.2f%%"
              % (name, len(rows), tp, len(rows) - tp, 100.0 * tp / len(rows)))
    print()

    rows = all_rounds[REPORTED_ROUND]
    pop_file = dict((n, p) for n, _s, p in ROUNDS)[REPORTED_ROUND]
    with open(os.path.join(HERE, pop_file), newline="", encoding="utf-8") as fh:
        population = {r["pattern"]: int(r["detections_in_100_contracts"])
                      for r in csv.DictReader(fh)}

    by_pattern = {}
    for r in rows:
        by_pattern.setdefault(r["pattern"], []).append(r)

    lines = []
    lines.append("### TABLE IV. Manual Validation of GasWise Detections\n")
    lines.append("Sample: 100 contracts drawn at random (seed 424242) from the 1,676 unique "
                 "clean-parse contracts; up to 40 detections adjudicated per pattern.\n")
    lines.append("| Gas-Expensive Pattern | Detections in Sample | Adjudicated | True Positives "
                 "| False Positives | Precision (%) | 95% CI |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")

    tot_adj = tot_tp = 0
    for p in ORDER:
        group = by_pattern.get(p, [])
        pop = population.get(p, 0)
        if pop == 0 and not group:
            lines.append("| %s | 0 | 0 | - | - | n/a (no instances in sample) | - |"
                         % DISPLAY[p])
            continue
        n = len(group)
        tp = sum(1 for r in group if r["true_positive"] == "1")
        tot_adj += n
        tot_tp += tp
        lo, hi = wilson(tp, n)
        lines.append("| %s | %d | %d | %d | %d | %.1f | [%.1f, %.1f] |"
                     % (DISPLAY[p], pop, n, tp, n - tp, 100.0 * tp / n, 100 * lo, 100 * hi))

    lo, hi = wilson(tot_tp, tot_adj)
    lines.append("| **Overall** | **%d** | **%d** | **%d** | **%d** | **%.1f** | **[%.1f, %.1f]** |"
                 % (sum(population.values()), tot_adj, tot_tp, tot_adj - tot_tp,
                    100.0 * tot_tp / tot_adj, 100 * lo, 100 * hi))

    lines.append("")
    lines.append("Recall is not reported: establishing it would require an exhaustive "
                 "hand-annotation of every gas-expensive construct in the sampled contracts, "
                 "which was not performed. This is stated as a limitation rather than estimated.")
    lines.append("")
    lines.append("#### Validation history")
    lines.append("")
    lines.append("| Round | Seed | Role | Adjudicated | False Positives | Precision (%) |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    seeds = {"R1 discovery": 20260806, "R2 held-out": 99991, "R3 held-out": 424242}
    roles = {"R1 discovery": "discovery; sheet regenerated post-fix - not a precision estimate",
             "R2 held-out": "held-out, before final fix",
             "R3 held-out": "held-out, reported"}
    for name, rws in all_rounds.items():
        tp = sum(1 for r in rws if r["true_positive"] == "1")
        lines.append("| %s | %d | %s | %d | %d | %.1f |"
                     % (name, seeds[name], roles[name], len(rws), len(rws) - tp,
                        100.0 * tp / len(rws)))

    out = os.path.join(HERE, "TABLE_IV.md")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print("\n-> %s" % out)


if __name__ == "__main__":
    main()
