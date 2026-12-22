"""
Summarise an oracle run (oracle_solc.py) for the paper: per-pattern recall and agreement with
95% Wilson intervals, and the precision of each GasWise applicability class measured against the
oracle. For memory -> calldata the oracle decides by recompiling the rewritten source, so the
SAFE-class agreement is a compile-verified precision.

    python3 recall/summarize_recall.py --run /path/to/oracle_run    # -> recall.md, recall.json
"""

import argparse
import collections
import csv
import json
import math
import multiprocessing as mp
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from gaswise_core import GasWise, PATTERN_NAMES, DISPLAY_NAMES  # noqa: E402


def wilson(k, n, z=1.959964):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def pct(k, n):
    if n == 0:
        return "n/a"
    lo, hi = wilson(k, n)
    return "%.1f%% [%.1f, %.1f]" % (100 * k / n, 100 * lo, 100 * hi)


def classes(item):
    """(pattern, applicability, agreed with the oracle?) -> instances, for one file."""
    path, rs = item
    g = GasWise()
    g.analyze_file(path)
    app = collections.defaultdict(list)
    for d in g.detections:
        app[(d["pattern"], str(d["line"]))].append(d["applicability"])
    cls = collections.Counter()
    for r in rs:
        gw, tp = int(r["gaswise"] or 0), int(r["tp"] or 0)
        labels = sorted(app.get((r["pattern"], r["key"]), []))
        # "conditional" sorts first: a disagreement on a line that holds both classes is
        # charged to SAFE
        for i, lab in enumerate(labels[:gw]):
            cls[(r["pattern"], lab, i < tp)] += 1
    return cls


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args()
    rows = list(csv.DictReader(open(os.path.join(a.run, "comparison.csv"))))
    summary = json.load(open(os.path.join(a.run, "summary.json")))

    # applicability of every GasWise detection that the comparison matched by line
    by_file = collections.defaultdict(list)
    for r in rows:
        if r["kind"] == "inst" and r["pattern"] != "inefficient_storage_slots":
            by_file[r["file"]].append(r)
    with mp.Pool(a.jobs) as pool:
        cls = sum(pool.imap_unordered(classes, by_file.items(), chunksize=4),
                  collections.Counter())

    out = {}
    md = ["# Recall and agreement against the solc-AST oracle", "",
          "Sample: %d contracts that compile as single files (%d further files were skipped "
          "because they import sources that are not in the file)." % (
              summary["_files"], summary["_skipped"]), "",
          "| Pattern | Oracle instances | GasWise instances | Recall [95% CI] | "
          "Agreement (GasWise found by oracle) [95% CI] | SAFE agreement | CONDITIONAL agreement |",
          "|---|---|---|---|---|---|---|"]
    for p in PATTERN_NAMES:
        s = summary.get(p, {})
        tp, fn, fp = s.get("tp", 0), s.get("fn", 0), s.get("fp", 0)
        safe_ok, safe_n = cls[(p, "safe", True)], cls[(p, "safe", True)] + cls[(p, "safe", False)]
        cond_ok = cls[(p, "conditional", True)]
        cond_n = cond_ok + cls[(p, "conditional", False)]
        out[p] = dict(s, safe_agree=safe_ok, safe_n=safe_n, conditional_agree=cond_ok,
                      conditional_n=cond_n, recall_ci=wilson(tp, tp + fn),
                      agreement_ci=wilson(tp, tp + fp))
        md.append("| %s | %d | %d | %s | %s | %s | %s |" % (
            DISPLAY_NAMES[p], tp + fn, tp + fp, pct(tp, tp + fn), pct(tp, tp + fp),
            "%d/%d" % (safe_ok, safe_n) if safe_n else "-",
            "%d/%d" % (cond_ok, cond_n) if cond_n else "-"))
    md += ["", "Storage Slot Packing is compared per contract (number of slots saved); the other "
           "patterns per source line."]
    json.dump(out, open(os.path.join(a.run, "recall.json"), "w"), indent=2)
    open(os.path.join(a.run, "recall.md"), "w").write("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
