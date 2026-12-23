#!/usr/bin/env python3
"""
Experiment 7c: are the behaviour differences of exp7 caused by the rewrites or by block hashes?

exp7_validate_estimates.py sends the same transactions to the original and to the rewritten
contract and compares status, return data and event logs. In the test node, the hash of a block
depends on the deployed code, so the two contracts read different hashes. exp7 leaves out the
transactions that read such a value themselves. A transaction that reads a value which an EARLIER
transaction derived from a block hash and stored is still compared, and can differ.

This script repeats exp7 for every file with a recorded difference, after replacing each
blockhash(...) of the source by a constant. If the rewrites are the cause, the differences stay; if
the block hashes are, they disappear.

    python3 exp7c_fixed_block_hash.py --run EXP7_DIR --out DIR

EXP7_DIR holds measurements.jsonl of exp7_validate_estimates.py. Needs anvil and solc like exp7.
"""

import argparse
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import exp7_report as R               # noqa: E402
import exp7_validate_estimates as V   # noqa: E402

CONSTANT = "bytes32(uint256(0x1234567890abcdef))"          # valid from solc 0.4 to 0.8


def fix_block_hashes(src):
    """(source with every blockhash(...) call replaced by the constant, number of calls)"""
    out, pos, calls = [], 0, 0
    for m in re.finditer(r"\b(?:block\s*\.\s*)?blockhash\s*\(", src):
        if m.start() < pos:
            continue                                       # nested in a call already replaced
        depth, end = 1, m.end()
        while depth and end < len(src):
            depth += {"(": 1, ")": -1}.get(src[end], 0)
            end += 1
        out += [src[pos:m.start()], CONSTANT]
        pos, calls = end, calls + 1
    return "".join(out) + src[pos:], calls


def differing(run):
    """Files of an exp7 run with a behaviour difference: path -> transactions that differ."""
    files = {}
    for line in open(os.path.join(run, "measurements.jsonl")):
        d = json.loads(line)
        bad = [r for r in d["rows"] if r["status"] not in ("ok", "no trace") + tuple(R.EXCLUDED)]
        if bad:
            files[d["info"]["file"]] = sorted({(r["contract"], r["tx"]) for r in bad})
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, help="output directory of exp7_validate_estimates.py")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    out = []
    with tempfile.TemporaryDirectory(prefix="exp7c_") as tmp:
        for k, (path, bad) in enumerate(sorted(differing(a.run).items())):
            src, calls = fix_block_hashes(open(path, encoding="utf-8", errors="replace").read())
            copy = os.path.join(tmp, "%d_%s" % (k, os.path.basename(path)))
            open(copy, "w", encoding="utf-8").write(src)
            _, rows, info = V.worker(copy)
            if info.get("skipped"):
                sys.exit("%s: %s" % (path, info["skipped"]))
            used = [r for r in rows if r["status"] != "no trace" and r["status"] not in R.EXCLUDED]
            left = [(r["contract"], r["tx"]) for r in used if r["status"] != "ok"]
            out.append({"file": os.sep.join(path.split(os.sep)[-2:]),
                        "differed_in_exp7": [list(x) for x in bad],
                        "blockhash_calls_replaced": calls, "transactions": len(used),
                        "different": len(left), "differences": [list(x) for x in left]})
            print(json.dumps(out[-1]), flush=True)
    json.dump(out, open(os.path.join(a.out, "fixed_block_hash.json"), "w"), indent=1)
    md = ["| File | Differed in exp7 | blockhash calls replaced | Transactions compared | "
          "Different |", "|---|---|---|---|---|"]
    md += ["| %s | %s | %d | %d | %d |" % (
        r["file"], ", ".join(sorted({x[1].split("(")[0] for x in r["differed_in_exp7"]})),
        r["blockhash_calls_replaced"], r["transactions"], r["different"]) for r in out]
    open(os.path.join(a.out, "fixed_block_hash.md"), "w").write("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
