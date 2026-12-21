"""
Run a GasWise implementation over a directory of .sol files (deduplicated by SHA-256) and write
per-contract and per-detection CSVs plus aggregate statistics.

    python3 run_corpus.py --corpus DIR --out OUTDIR [--code-dir DIR] [--jobs N]

--code-dir selects the implementation to import (default: this directory, i.e. revision 1).
Pointing it at ../../submission/code reproduces the submitted version on the same files, which
is how the revision's effect on every count is measured.
"""

import argparse
import csv
import hashlib
import json
import os
import signal
import sys
from multiprocessing import Pool

TIMEOUT = 60
_G = None
_MOD = None


def _init(code_dir):
    global _MOD
    sys.path.insert(0, code_dir)
    import gaswise_core  # noqa: E402
    _MOD = gaswise_core


def _timeout(signum, frame):  # noqa: ARG001
    raise TimeoutError("parse exceeded %d s" % TIMEOUT)


def _one(path):
    global _G
    if _G is None:
        _G = _MOD.GasWise()
    try:
        signal.signal(signal.SIGALRM, _timeout)
        signal.alarm(TIMEOUT)
        res = _G.analyze_file(path)
        vr = getattr(_G, "version_range", (None, None))
        vr_s = json.dumps([list(vr[0]) if vr[0] else None, list(vr[1]) if vr[1] else None])

        def row(d):
            d = dict(d, file=path, version_range=vr_s)
            if "features" in d:
                d["features"] = json.dumps(d["features"], sort_keys=True)
            return d
        dets = [row(d) for d in _G.detections]
        rej = [row(d) for d in getattr(_G, "rejected", [])]
        return res, dets, rej, None
    except Exception as e:  # noqa: BLE001
        return None, [], [], "%s: %s" % (path, e)
    finally:
        signal.alarm(0)


def collect(corpus):
    seen, paths = set(), []
    for dp, dn, fn in os.walk(corpus):
        dn[:] = sorted(d for d in dn if d not in ("__MACOSX", ".git"))
        for f in sorted(fn):
            if not f.endswith(".sol") or f.startswith("._") or f.endswith("_optimized.sol"):
                continue
            p = os.path.join(dp, f)
            h = hashlib.sha256(open(p, "rb").read()).hexdigest()
            if h in seen:
                continue
            seen.add(h)
            paths.append(p)
    return paths


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--code-dir", default=os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    paths = collect(a.corpus)
    if a.limit:
        paths = paths[:a.limit]
    _init(os.path.abspath(a.code_dir))
    names = _MOD.PATTERN_NAMES

    reports, dets, rejs, errs = [], [], [], []
    with Pool(a.jobs, initializer=_init, initargs=(os.path.abspath(a.code_dir),)) as pool:
        for i, (res, d, r, err) in enumerate(pool.imap(_one, paths, chunksize=4)):
            if err:
                errs.append(err)
                continue
            reports.append(res)
            dets += d
            rejs += r
            if (i + 1) % 250 == 0:
                print("%d/%d" % (i + 1, len(paths)), flush=True)

    def write(name, rows):
        if not rows:
            open(os.path.join(a.out, name), "w").close()
            return
        keys = []
        for r in rows:
            for k in r:
                if k not in keys:
                    keys.append(k)
        with open(os.path.join(a.out, name), "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=keys)
            w.writeheader()
            w.writerows(rows)

    write("report.csv", reports)
    write("detections.csv", dets)
    write("rejected.csv", rejs)
    with open(os.path.join(a.out, "errors.txt"), "w") as fh:
        fh.write("\n".join(errs))

    n = len(reports)
    stats = {"contracts": n, "hard_failures": len(errs),
             "clean_parse": sum(1 for r in reports if r["syntax_errors"] == 0),
             "with_pattern": sum(1 for r in reports if r["total_patterns"] > 0),
             "instances": sum(r["total_patterns"] for r in reports),
             "per_pattern": {}}
    for p in names:
        stats["per_pattern"][p] = {
            "contracts": sum(1 for r in reports if r["%s_count" % p] > 0),
            "instances": sum(r["%s_count" % p] for r in reports),
            "conditional": sum(r.get("%s_conditional" % p, 0) for r in reports),
            "rejected": sum(r.get("%s_rejected" % p, 0) for r in reports),
        }
    for thr in (1000, 5000, 10000):
        stats["savings_over_%d" % thr] = sum(1 for r in reports if r["gas_savings"] > thr)
    with open(os.path.join(a.out, "stats.json"), "w") as fh:
        json.dump(stats, fh, indent=2)
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
