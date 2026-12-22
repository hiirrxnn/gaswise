#!/usr/bin/env python3
"""
Experiment 4: runtime scalability (paper Table 9 and Fig. 11).

Each row is an independent random sample (seed 20260806) of the historical corpus, analysed in
its own fresh Python process, so that peak RSS (ru_maxrss, unit-normalised by platform) is
measured per row. The samples are those of the earlier measurement: they are drawn from the
rows of submission/results/dataset_manifest.csv in that file's order. Rows run one after the
other.

    python3 exp4_scalability.py --corpus HISTORICAL --out DIR             # all rows
    python3 exp4_scalability.py --corpus HISTORICAL --out DIR --batch N   # one row, internal
"""

import argparse
import csv
import json
import os
import random
import resource
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(HERE, "..", "..", "submission", "results", "dataset_manifest.csv")
SIZES = [50, 100, 250, 500, 1000, 2503]            # 2503 = full corpus
SEED = 20260806


def run_batch(corpus, size):
    """Runs in a fresh process: analyse `size` contracts and print the metrics as JSON."""
    sys.path.insert(0, HERE)
    from gaswise_core import GasWise
    rows = list(csv.DictReader(open(MANIFEST, encoding="utf-8")))
    sample = random.Random(SEED).sample(rows, size) if size < len(rows) else rows
    paths = [os.path.join(corpus, r["path"].split("Dataset/", 1)[-1]) for r in sample]
    g = GasWise()
    t = time.perf_counter()
    for p in paths:
        g.analyze_file(p)
    t = time.perf_counter() - t
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    rss /= 1024.0 * 1024.0 if sys.platform == "darwin" else 1024.0     # bytes / kilobytes
    print(json.dumps({"contracts": len(paths), "seconds": round(t, 3),
                      "ms_per_contract": round(1000 * t / len(paths), 2),
                      "peak_rss_mb": round(rss, 2)}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--batch", type=int)
    a = ap.parse_args()
    if a.batch:
        return run_batch(a.corpus, a.batch)
    os.makedirs(a.out, exist_ok=True)
    out = []
    for size in SIZES:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--corpus", a.corpus,
                            "--out", a.out, "--batch", str(size)], capture_output=True, text=True,
                           check=True)
        out.append(json.loads(r.stdout))
        print(out[-1], flush=True)
        json.dump(out, open(os.path.join(a.out, "scalability.json"), "w"), indent=1)
    md = ["| Contracts | Total runtime (s) | Average per contract (ms) | Peak RSS (MB) |",
          "|---|---|---|---|"]
    md += ["| %d | %.2f | %.2f | %.2f |" % (r["contracts"], r["seconds"], r["ms_per_contract"],
                                            r["peak_rss_mb"]) for r in out]
    open(os.path.join(a.out, "scalability.md"), "w").write("\n".join(md) + "\n")


if __name__ == "__main__":
    main()
