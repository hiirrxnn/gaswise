"""
Run GasWise over the deduplicated dataset manifest and emit a per-contract report
plus the aggregate statistics quoted in the paper (abstract, Sec. IV-B.5, Table VI, Figs. 9-10, conclusion).

Detection only. No solc and no RPC are required, so this is fully reproducible offline.
"""

import os
import csv
import sys
import json
import time
import signal
import traceback
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gaswise_core import GasWise, PATTERN_NAMES, DISPLAY_NAMES, PATTERN_SAVINGS  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(HERE, "dataset_manifest.csv")
OUT_CSV = os.path.join(HERE, "gaswise_report.csv")
OUT_DETECT = os.path.join(HERE, "gaswise_detections.csv")
OUT_STATS = os.path.join(HERE, "aggregate_stats.json")
OUT_ERRORS = os.path.join(HERE, "analysis_errors.txt")


_WORKER = None


# ANTLR's ALL(*) prediction has no worst-case bound, and a handful of contracts
# send it into a multi-minute stall. Each worker is a separate process, so SIGALRM
# caps one file without disturbing the rest of the run. Timed-out files land in
# analysis_errors.txt like any other failure and are counted as hard failures.
_PER_FILE_TIMEOUT_SECONDS = 60


def _on_timeout(signum, frame):  # noqa: ARG001
    raise TimeoutError("parse exceeded %d s" % _PER_FILE_TIMEOUT_SECONDS)


def _analyze_one(row):
    global _WORKER
    if _WORKER is None:
        _WORKER = GasWise()
    path = row["path"]
    try:
        signal.signal(signal.SIGALRM, _on_timeout)
        signal.alarm(_PER_FILE_TIMEOUT_SECONDS)
        res = _WORKER.analyze_file(path)
        res["category"] = row["category"]
        res["copies_in_dataset"] = row["copies_in_dataset"]
        dets = [{
            "file_name": res["file_name"],
            "sha256": res["sha256"][:16],
            "pattern": d["pattern"],
            "line": d["line"],
            "contract": d["contract"],
            "snippet": d["snippet"],
        } for d in _WORKER.detections]
        return res, dets, None
    except Exception as exc:  # noqa: BLE001
        return None, [], "%s: %s: %s" % (path, type(exc).__name__, exc)
    finally:
        signal.alarm(0)


def main():
    with open(MANIFEST, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    print("contracts in manifest: %d" % len(rows))

    # Resumable: partial results are checkpointed to JSONL so the run can be split
    # across several invocations without losing work.
    ckpt = os.path.join(HERE, "checkpoint.jsonl")
    done = {}
    if os.path.exists(ckpt):
        with open(ckpt, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                done[rec["res"]["sha256"]] = rec
        print("resuming: %d already analysed" % len(done))

    todo = [r for r in rows if r["sha256"] not in done]
    print("to analyse now: %d" % len(todo))

    errors = []
    t0 = time.time()
    budget = float(os.environ.get("GASWISE_BUDGET", "0")) or None
    nproc = int(os.environ.get("GASWISE_PROCS", "4"))
    if todo:
        with open(ckpt, "a", encoding="utf-8") as cf:
            with Pool(nproc) as pool:
                it = pool.imap_unordered(_analyze_one, todo, chunksize=4)
                for i, (res, dets, err) in enumerate(it, 1):
                    if err:
                        errors.append(err)
                    else:
                        cf.write(json.dumps({"res": res, "dets": dets}) + "\n")
                    if i % 25 == 0:
                        cf.flush()
                        print("  %d/%d  (%.1fs)" % (i, len(todo), time.time() - t0), flush=True)
                    if budget and time.time() - t0 > budget:
                        print("time budget reached; checkpointed. re-run to continue.", flush=True)
                        pool.terminate()
                        break
        # reload everything
        done = {}
        with open(ckpt, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    rec = json.loads(line)
                    done[rec["res"]["sha256"]] = rec

    results = [rec["res"] for rec in done.values()]
    all_detections = [d for rec in done.values() for d in rec["dets"]]

    remaining = [r for r in rows if r["sha256"] not in done]
    if remaining:
        print("INCOMPLETE: %d contracts still pending - re-run this script." % len(remaining))

    elapsed = time.time() - t0
    print("analysed %d contracts in %.1fs (%d hard failures)" % (len(results), elapsed, len(errors)))

    fields = (["file_name", "sha256", "category", "copies_in_dataset", "syntax_errors",
               "total_patterns", "gas_savings"]
              + ["%s_count" % p for p in PATTERN_NAMES]
              + ["%s_savings" % p for p in PATTERN_NAMES]
              + ["full_path"])
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(results)

    with open(OUT_DETECT, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["file_name", "sha256", "pattern", "line",
                                           "contract", "snippet"])
        w.writeheader()
        w.writerows(all_detections)

    if errors:
        with open(OUT_ERRORS, "w", encoding="utf-8") as fh:
            fh.write("\n".join(errors))

    # ---- aggregate statistics -------------------------------------------------
    n = len(results)
    clean = [r for r in results if r["syntax_errors"] == 0]
    with_any = [r for r in results if r["total_patterns"] > 0]

    stats = {
        "unique_contracts_analysed": n,
        "hard_failures": len(errors),
        "contracts_parsed_without_syntax_errors": len(clean),
        "contracts_with_at_least_one_pattern": len(with_any),
        "pct_with_at_least_one_pattern": round(100.0 * len(with_any) / n, 2) if n else 0,
        "total_pattern_instances": sum(r["total_patterns"] for r in results),
        "analysis_wall_seconds": round(elapsed, 2),
        "per_pattern": {},
        "gas_savings_constants": PATTERN_SAVINGS,
    }
    for p in PATTERN_NAMES:
        affected = sum(1 for r in results if r["%s_count" % p] > 0)
        stats["per_pattern"][p] = {
            "display_name": DISPLAY_NAMES[p],
            "contracts_affected": affected,
            "pct_contracts_affected": round(100.0 * affected / n, 2) if n else 0,
            "total_occurrences": sum(r["%s_count" % p] for r in results),
        }

    for thr in (1000, 5000, 10000):
        k = sum(1 for r in results if r["gas_savings"] > thr)
        stats["contracts_with_estimated_savings_over_%d" % thr] = k
        stats["pct_with_estimated_savings_over_%d" % thr] = round(100.0 * k / n, 2) if n else 0

    with open(OUT_STATS, "w", encoding="utf-8") as fh:
        json.dump(stats, fh, indent=2)

    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
