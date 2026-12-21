"""
Experiment 1, step 1: build the manual-validation sample.

Methodology (Experiments-hiren.docx): randomly select 100 contracts, manually inspect every
GasWise detection, compute precision.

Sampling frame: the 1,676 unique contracts that parse without syntax errors. Detections in a
contract the parser could not read cleanly are not meaningful to adjudicate, so restricting the
frame is necessary for the precision figure to mean anything; the restriction is reported.

Because 100 contracts yield several hundred detections, adjudication uses a stratified random
sample of up to MAX_PER_PATTERN detections per pattern. Precision is reported per pattern with a
Wilson 95% confidence interval. Seeded for exact reproducibility.
"""

import os
import csv
import sys
import random

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gaswise_core import GasWise, PATTERN_NAMES  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPORT = os.path.join(HERE, "gaswise_report_corrected.csv")
MANIFEST = os.path.join(HERE, "dataset_manifest.csv")
TAG = os.environ.get("EXP1_TAG", "")
OUT = os.path.join(HERE, "exp1_adjudication_sheet%s.csv" % TAG)

SEED = int(os.environ.get("EXP1_SEED", "20260806"))
NUM_CONTRACTS = 100
MAX_PER_PATTERN = 40
CONTEXT = 2


def main():
    with open(REPORT, newline="", encoding="utf-8") as fh:
        report = {r["sha256"]: r for r in csv.DictReader(fh)}
    with open(MANIFEST, newline="", encoding="utf-8") as fh:
        manifest = list(csv.DictReader(fh))

    frame = [m for m in manifest
             if m["sha256"] in report and int(report[m["sha256"]]["syntax_errors"]) == 0]
    frame.sort(key=lambda m: m["sha256"])
    print("sampling frame (clean-parse unique contracts): %d" % len(frame))

    rng = random.Random(SEED)
    sample = rng.sample(frame, NUM_CONTRACTS)

    gw = GasWise()
    rows = []
    for m in sample:
        path = m["path"]
        gw.analyze_file(path)
        with open(path, "rb") as fh:
            src = fh.read().decode("utf-8", errors="replace").splitlines()
        for d in gw.detections:
            ln = int(d["line"] or 0)
            lo, hi = max(0, ln - 1 - CONTEXT), min(len(src), ln + CONTEXT)
            ctx = " ⏎ ".join(s.strip() for s in src[lo:hi] if s.strip())
            rows.append({
                "contract_file": os.path.basename(path),
                "sha256_8": m["sha256"][:8],
                "pattern": d["pattern"],
                "line": ln,
                "matched_expression": d["snippet"],
                "tool_reason": d["detail"],
                "source_context": ctx[:400],
                "path": path,
                "true_positive": "",     # filled in during adjudication
                "adjudication_note": "",
            })

    print("total detections across the %d sampled contracts: %d" % (NUM_CONTRACTS, len(rows)))
    by_pattern = {}
    for r in rows:
        by_pattern.setdefault(r["pattern"], []).append(r)

    selected = []
    for p in PATTERN_NAMES:
        group = by_pattern.get(p, [])
        rng2 = random.Random(SEED + hash(p) % 1000)
        take = group if len(group) <= MAX_PER_PATTERN else rng2.sample(group, MAX_PER_PATTERN)
        selected.extend(take)
        print("  %-34s detections=%-5d adjudicating=%d" % (p, len(group), len(take)))

    selected.sort(key=lambda r: (r["pattern"], r["contract_file"], r["line"]))
    fields = ["pattern", "contract_file", "sha256_8", "line", "matched_expression",
              "tool_reason", "source_context", "true_positive", "adjudication_note", "path"]
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(selected)
    print("\nadjudication sheet -> %s (%d rows)" % (OUT, len(selected)))

    # population totals needed to weight the per-pattern precision back to the full sample
    with open(os.path.join(HERE, "exp1_population%s.csv" % TAG), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["pattern", "detections_in_100_contracts"])
        for p in PATTERN_NAMES:
            w.writerow([p, len(by_pattern.get(p, []))])


if __name__ == "__main__":
    main()
