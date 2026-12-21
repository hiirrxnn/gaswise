"""
Experiment 4: runtime scalability (paper Table VIII) and severity analysis (paper Table VI).

Scalability: each batch is an independent random sample (seed 20260806) of the deduplicated
corpus, analysed in its own fresh Python process, so peak RSS (ru_maxrss, unit-normalised by
platform) is measured per batch.

    python3 exp4_scalability.py --batch N    # once for each N in BATCH_SIZES
    python3 exp4_scalability.py              # assemble TABLE_VIII.md and TABLE_VI.md

Severity: per-pattern instance counts from gaswise_report.csv weighted by PATTERN_SAVINGS.
"""

import os
import csv
import sys
import json
import time
import random
import argparse
import resource
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

MANIFEST = os.path.join(HERE, "dataset_manifest.csv")
REPORT = os.path.join(HERE, "gaswise_report.csv")
# Batch sizes match paper Table VIII. Each batch runs in its own fresh process:
#   python3 exp4_scalability.py --batch N   (for every N below), then python3 exp4_scalability.py
BATCH_SIZES = [50, 100, 250, 500, 1000, 2503]  # 2503 = full corpus
SEED = 20260806


def run_batch(size):
    """Executed in a fresh subprocess: analyse `size` contracts, print JSON metrics."""
    from gaswise_core import GasWise

    with open(MANIFEST, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    rng = random.Random(SEED)
    sample = rng.sample(rows, size) if size < len(rows) else rows

    gw = GasWise()
    t0 = time.perf_counter()
    for r in sample:
        gw.analyze_file(r["path"])
    elapsed = time.perf_counter() - t0

    # ru_maxrss: bytes on macOS, kilobytes on Linux and most other Unixes.
    maxrss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_mb = maxrss / (1024.0 * 1024.0) if sys.platform == "darwin" else maxrss / 1024.0

    rec = {
        "batch_size": len(sample),
        "total_seconds": round(elapsed, 3),
        "ms_per_contract": round(elapsed / len(sample) * 1000, 2),
        "peak_rss_mb": round(peak_mb, 2),
    }
    with open(os.path.join(HERE, "exp4_batch_%d.json" % size), "w", encoding="utf-8") as fh:
        json.dump(rec, fh)
    print(json.dumps(rec))


def table_ix():
    from gaswise_core import PATTERN_SAVINGS, DISPLAY_NAMES, PATTERN_NAMES

    with open(REPORT, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    n = len(rows)

    stats = []
    for p in PATTERN_NAMES:
        occ = sum(int(r["%s_count" % p]) for r in rows)
        aff = sum(1 for r in rows if int(r["%s_count" % p]) > 0)
        per = PATTERN_SAVINGS[p]
        stats.append((p, occ, aff, per, occ * per))
    total_savings = sum(s[4] for s in stats) or 1

    stats.sort(key=lambda s: s[4], reverse=True)

    out = []
    out.append("### TABLE VI. Severity of Detected Gas-Expensive Patterns\n")
    out.append("Frequencies are over the %d unique contracts. 'Gas Saved per Instance' is a "
               "static per-occurrence estimate, not a measured value - see the constants note "
               "in gaswise_core.py.\n" % n)
    out.append("| Pattern | Contracts Affected | Total Instances | Gas Saved per Instance | "
               "Aggregate Estimated Saving | Share of Total (%) | Severity |")
    out.append("| --- | --- | --- | --- | --- | --- | --- |")
    for p, occ, aff, per, agg in stats:
        share = 100.0 * agg / total_savings
        severity = "High" if share >= 20 else ("Medium" if share >= 5 else "Low")
        if occ == 0:
            severity = "Not observed"
        out.append("| %s | %d | %d | %s | %s | %.2f | %s |"
                   % (DISPLAY_NAMES[p], aff, occ, "{:,}".format(per),
                      "{:,}".format(agg), share, severity))
    out.append("")
    out.append("Severity is assigned by share of total estimated saving, not by frequency. "
               "This is the distinction the paper draws: the most frequent pattern is not the "
               "most valuable one to fix.")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=int)
    args = ap.parse_args()

    if args.batch:
        run_batch(args.batch)
        return

    results = []
    missing = []
    for size in BATCH_SIZES:
        cache = os.path.join(HERE, "exp4_batch_%d.json" % size)
        if os.path.exists(cache):
            with open(cache, encoding="utf-8") as fh:
                results.append(json.load(fh))
        else:
            missing.append(size)
    if missing:
        raise SystemExit("missing batches %s - run: python3 exp4_scalability.py --batch N"
                         % missing)

    lines = []
    lines.append("### TABLE VIII. Runtime Scalability\n")
    lines.append("Each row is an independent run in a fresh Python process over a random sample "
                 "of the 2,503 unique contracts (seed %d). Peak RSS is ru_maxrss for that process, "
                 "unit-normalised by platform.\n" % SEED)
    lines.append("| Number of Contracts | Total Runtime (s) | Avg Runtime per Contract (ms) | "
                 "Peak RSS (MB) |")
    lines.append("| --- | --- | --- | --- |")
    for r in results:
        lines.append("| %d | %.2f | %.2f | %.2f |"
                     % (r["batch_size"], r["total_seconds"], r["ms_per_contract"],
                        r["peak_rss_mb"]))

    first, last = results[0], results[-1]
    ratio_n = last["batch_size"] / first["batch_size"]
    ratio_t = last["total_seconds"] / first["total_seconds"]
    lines.append("")
    lines.append("Scaling from %d to %d contracts is a %.1fx increase in input and a %.1fx "
                 "increase in runtime; per-contract cost stays within [%.0f, %.0f] ms, "
                 "consistent with cost linear in the number of contracts."
                 % (first["batch_size"], last["batch_size"], ratio_n, ratio_t,
                    min(r["ms_per_contract"] for r in results),
                    max(r["ms_per_contract"] for r in results)))

    with open(os.path.join(HERE, "TABLE_VIII.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    with open(os.path.join(HERE, "TABLE_VI.md"), "w", encoding="utf-8") as fh:
        fh.write(table_ix())
    with open(os.path.join(HERE, "exp4_raw.json"), "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2)

    print("\n".join(lines))
    print()
    print(table_ix())


if __name__ == "__main__":
    main()
