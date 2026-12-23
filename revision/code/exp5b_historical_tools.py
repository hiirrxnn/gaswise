#!/usr/bin/env python3
"""
Analysis coverage and runtime of the four tools on legacy contracts (paper Table 8).

The 100 historical contracts are the ones an earlier comparison of GasWise and Slither used
(random sample of the files that parse without a syntax error, listed by digest in
submission/results/exp2_gaswise_vs_slither_per_contract.json). Every tool runs on every
contract, one analysis at a time, with the 60 s limit of the shared benchmark. Slither gets the
newest installed compiler that the contract's pragma admits and that compiles the contract (found
before the timed run). Eleven contracts pin one exact version (0.4.18, 0.4.20, 0.4.21, 0.4.23 or
0.4.24), so SOLC_DIR must hold these versions too; the run stops if a pragma has no compiler. This
experiment reports coverage and runtime; precision and recall are measured on the shared benchmark
(exp5_tool_benchmark.py).

    SOLC_DIR=DIR python3 exp5b_historical_tools.py --corpus HISTORICAL --out DIR     # resumable
"""

import argparse
import collections
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "recall"))
import exp5_tool_benchmark as B   # noqa: E402
import oracle_solc as O           # noqa: E402

SUBMITTED = os.path.join(HERE, "..", "..", "submission", "results")


def sample(corpus):
    """The contracts of exp2_tool_comparison.py, as paths below `corpus`."""
    path = {r["sha256"]: r["path"] for r in csv.DictReader(open(
        os.path.join(SUBMITTED, "dataset_manifest.csv")))}
    digests = json.load(open(os.path.join(SUBMITTED,
                                          "exp2_gaswise_vs_slither_per_contract.json")))
    return [os.path.join(corpus, path[d].split("Dataset/", 1)[-1]) for d in sorted(digests)]


def compiler(path):
    """Newest installed compiler that the pragmas admit and that compiles the contract. A contract
    without a pragma gets the 0.4 releases, the line this corpus was written for."""
    src = open(path, encoding="utf-8", errors="replace").read()
    specs = re.findall(r"pragma\s+solidity\s+([^;]+);", src) or ["^0.4.0"]
    ok = ["%d.%d.%d" % v for v in O.available_versions() if all(O._satisfies(v, s) for s in specs)]
    if not ok:
        sys.exit("no installed compiler for %s: pragma solidity %s" % (path, "; ".join(specs)))
    for v in ok:
        if subprocess.run([os.path.join(O.SOLC_DIR, "solc-" + v), "--bin", path],
                          capture_output=True, timeout=300).returncode == 0:
            return v
    return ok[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    ck = os.path.join(a.out, "checkpoint.json")
    done = json.load(open(ck)) if os.path.exists(ck) else {}
    tmp = tempfile.mkdtemp(prefix="exp5b_")
    paths = sample(a.corpus)
    versions = {p: compiler(p) for p in paths}
    for i, p in enumerate(paths):
        res = done.setdefault(p, {})
        for tool in B.TOOLS:
            if tool not in res:
                r = B.RUNNERS[tool](p, versions[p], tmp)
                res[tool] = {k: r.get(k) for k in ("ok", "seconds", "error", "other", "total")}
                res[tool]["solc"] = versions[p] if tool == "Slither" else None
                res[tool]["mapped"] = sum(len(v) for v in r["lines"].values()) + \
                    r.get("packing", 0)
        json.dump(done, open(ck, "w"))
        print("%d/%d %s" % (i + 1, len(paths), os.path.basename(p)), flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    out = {}
    for tool in B.TOOLS:
        ok = [done[p][tool] for p in paths if done[p][tool]["ok"]]
        bad = [done[p][tool] for p in paths if not done[p][tool]["ok"]]
        t = sorted(r["seconds"] for r in ok)
        out[tool] = {"contracts": len(paths), "analysed": len(ok),
                     "failures": dict(collections.Counter(
                         "timeout" if r["error"] == "timeout" else "error" for r in bad)),
                     # a tool that analysed no contract has no runtime
                     "mean_seconds": sum(t) / len(t) if t else None,
                     "median_seconds": t[len(t) // 2] if t else None,
                     "findings_six_patterns": sum(r["mapped"] for r in ok),
                     "other_gas_findings": sum(r["other"] or 0 for r in ok)}
    json.dump(out, open(os.path.join(a.out, "summary.json"), "w"), indent=1)
    md = ["| Tool | Analysed | Failures | Runtime s, mean / median | Findings of the six patterns "
          "| Other gas findings |", "|---|---|---|---|---|---|"]
    for t, r in out.items():
        md.append("| %s | %d/%d | %s | %s | %d | %d |" % (
            t, r["analysed"], r["contracts"],
            ", ".join("%s %d" % kv for kv in sorted(r["failures"].items())) or "-",
            "%.2f / %.2f" % (r["mean_seconds"], r["median_seconds"]) if r["analysed"] else "-",
            r["findings_six_patterns"], r["other_gas_findings"]))
    open(os.path.join(a.out, "summary.md"), "w").write("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
