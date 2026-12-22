#!/usr/bin/env python3
"""
Experiment 3: effect of compiler version and optimizer on emitted bytecode (paper Table 6).

Every contract of the shared benchmark (the held-out oracle sample) whose pragma admits both
solc 0.8.20 and 0.8.26 is compiled with both, with the optimizer off and on (200 runs). A file
counts if all four compilations succeed; its size is the sum over the contracts it defines.
GasWise's findings do not depend on the compiler, because it analyses the source.

    SOLC_DIR=/path/to/solc-binaries python3 exp3_compiler_study.py --oracle-run RUN --out DIR
"""

import argparse
import csv
import json
import multiprocessing as mp
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "recall"))
import oracle_solc as O  # noqa: E402

VERSIONS = ("0.8.20", "0.8.26")


def sizes(src, version, optimize):
    """(creation, runtime) bytes summed over the file's contracts, or None if it fails."""
    inp = {"language": "Solidity", "sources": {"c.sol": {"content": O.neutralise_spdx(src)}},
           "settings": {"optimizer": {"enabled": optimize, "runs": 200},
                        "metadata": {"appendCBOR": False, "bytecodeHash": "none"},
                        "outputSelection": {"*": {"*": ["evm.bytecode.object",
                                                        "evm.deployedBytecode.object"]}}}}
    r = subprocess.run([os.path.join(O.SOLC_DIR, "solc-" + version), "--standard-json"],
                       input=json.dumps(inp), capture_output=True, text=True, timeout=240)
    out = json.loads(r.stdout)
    if any(e.get("severity") == "error" for e in out.get("errors", [])):
        return None
    evm = [c["evm"] for c in out["contracts"]["c.sol"].values()]
    return [sum(len(e[k]["object"]) // 2 for e in evm) for k in ("bytecode", "deployedBytecode")]


def one(path):
    src = open(path, encoding="utf-8", errors="replace").read()
    specs = re.findall(r"pragma\s+solidity\s+([^;]+);", src)
    if not all(O._satisfies(tuple(int(x) for x in v.split(".")), s)
               for v in VERSIONS for s in specs):
        return path, "pragma"
    res = {}
    for v in VERSIONS:
        for o in (False, True):
            x = sizes(src, v, o)
            if x is None:
                return path, "does not compile"
            res["%s %s" % (v, "on" if o else "off")] = x
    return path, res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--oracle-run", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    files = sorted({r["file"] for r in csv.DictReader(open(
        os.path.join(a.oracle_run, "comparison.csv"))) if r["kind"] == "file"})
    with mp.Pool(a.jobs) as pool:
        got = dict(pool.imap_unordered(one, files, chunksize=2))
    ok = {p: r for p, r in got.items() if isinstance(r, dict)}
    out = {"files": len(files), "measured": len(ok),
           "excluded_by_pragma": sum(r == "pragma" for r in got.values()),
           "does_not_compile": sum(r == "does not compile" for r in got.values()),
           "mean": {k: [sum(r[k][i] for r in ok.values()) / len(ok) for i in (0, 1)]
                    for k in ("0.8.20 off", "0.8.20 on", "0.8.26 off", "0.8.26 on")}}
    t = {k: v[0] for k, v in out["mean"].items()}
    out["version_effect_off"] = t["0.8.26 off"] / t["0.8.20 off"] - 1
    out["version_effect_on"] = t["0.8.26 on"] / t["0.8.20 on"] - 1
    out["optimizer_effect_0.8.20"] = t["0.8.20 on"] / t["0.8.20 off"] - 1
    out["optimizer_effect_0.8.26"] = t["0.8.26 on"] / t["0.8.26 off"] - 1
    os.makedirs(a.out, exist_ok=True)
    json.dump(out, open(os.path.join(a.out, "compiler_study.json"), "w"), indent=1)
    md = ["%(measured)d of %(files)d contracts compile with both versions (%(excluded_by_pragma)d "
          "excluded by their pragma, %(does_not_compile)d do not compile)." % out, "",
          "| Compiler | Optimizer | Mean creation bytecode (B) | Mean runtime bytecode (B) |",
          "|---|---|---|---|"]
    md += ["| %s | %s | %.1f | %.1f |" % tuple(k.split() + v) for k, v in out["mean"].items()]
    md += ["", "Compiler version, creation bytecode: %+.1f%% (optimizer off), %+.1f%% (on). "
           "Optimizer: %+.1f%% (0.8.20), %+.1f%% (0.8.26)." % tuple(
               100 * out[k] for k in ("version_effect_off", "version_effect_on",
                                      "optimizer_effect_0.8.20", "optimizer_effect_0.8.26"))]
    print("\n".join(md))
    open(os.path.join(a.out, "compiler_study.md"), "w").write("\n".join(md) + "\n")


if __name__ == "__main__":
    main()
