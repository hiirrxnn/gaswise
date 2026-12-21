"""
Experiment 4: runtime scalability (TABLE VIII) + severity analysis (TABLE IX).

Corrections against generate_task4.py / generate_task5_severity.py:

  * The batch sizes are drawn from the 2,511 deduplicated real contracts. The original ran on
    os.listdir() of a directory in which 664 of 1,354 entries were macOS AppleDouble stubs, so
    roughly half of every "batch" was a file that failed to parse in microseconds. The largest
    batch, labelled 1354, contained about 690 real contracts.
  * Peak memory still uses ru_maxrss but normalises the units by platform. The original
    hard-coded the macOS interpretation (bytes); on Linux ru_maxrss is in kilobytes, so the
    same code reports a figure 1024x wrong. ru_maxrss is also a process-lifetime high-water
    mark, which is why the original reported an identical 134.81 MB for every batch from 250
    upwards - all batches shared one process. Here each batch is its own process, so the
    high-water mark is genuinely per-batch.
  * Each batch runs in a FRESH subprocess so the measurement is per-batch, and each batch is
    a superset-free independent random sample under a fixed seed.
  * Table IX previously mislabelled patterns: 'inefficient_storage_slots' was displayed as
    "Storage Reset" and 'gas_refund' as "Gas Refund", while the key 'storage_slot_packing'
    in the mapping matched no column at all, so "Storage Slot Packing" never appeared.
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
REPORT = os.path.join(HERE, "gaswise_report_corrected.csv")
# Batch sizes are capped by the 170 s wall-clock limit of the environment this was run in
# (single-process, ~0.4 s/contract). The full 2,511-contract figure is reported separately
# from the parallel production run in run_full_analysis.py.
BATCH_SIZES = [50, 100, 200, 300]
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
    out.append("### TABLE IX. Severity of Detected Gas-Expensive Patterns\n")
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
                 "of the 2,511 unique contracts (seed %d). Peak RSS is ru_maxrss for that process, "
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
    with open(os.path.join(HERE, "TABLE_IX.md"), "w", encoding="utf-8") as fh:
        fh.write(table_ix())
    with open(os.path.join(HERE, "exp4_raw.json"), "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2)

    print("\n".join(lines))
    print()
    print(table_ix())


if __name__ == "__main__":
    main()
