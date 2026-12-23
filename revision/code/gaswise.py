#!/usr/bin/env python3
"""
Command line of GasWise: analyse Solidity files and print every finding with its verdict and its
estimated saving.

    python3 gaswise.py Contract.sol
    python3 gaswise.py Contract.sol --solc 0.8.26 --optimizer on --loop-iterations 20
    python3 gaswise.py contracts/*.sol --json > findings.json

A saving is one-time (earned at deployment, or when a variable is first set) or recurring (earned
by every execution), in gas, and a negative saving is a cost. Without --solc the estimate is for
the newest compiler the pragma admits. Candidates whose rewrite would not compile or would change
the behaviour are listed as rejected, with the reason.
"""

import argparse
import json
import sys

from estimator import DEFAULT_FORK, Estimator
from gaswise_core import DISPLAY_NAMES, INFORMATIONAL_PATTERNS, GasWise

FORKS = ["BERLIN", "LONDON", "SHANGHAI", "CANCUN", "PRAGUE"]


def analyse(path, est, a):
    """Findings and rejected candidates of one file, as plain dictionaries."""
    g = GasWise()
    result = g.analyze_file(path)
    settings = ["off", "on"] if a.optimizer == "both" else [a.optimizer]
    out = {"file": path, "syntax_errors": result.get("syntax_errors"), "findings": [],
           "rejected": []}
    for d in sorted(g.detections, key=lambda x: int(x["line"] or 0)):
        row = {"line": int(d["line"] or 0), "pattern": d["pattern"], "contract": d["contract"],
               "code": d["snippet"], "verdict": d["applicability"], "condition": d["reason"],
               "informational": d["pattern"] in INFORMATIONAL_PATTERNS, "saving": {}}
        for o in settings:
            e = est.estimate(d, g.version_range, solc=a.solc, optimizer=o == "on", fork=a.fork,
                             loop_iterations=a.loop_iterations, calldata_words=a.calldata_words)
            row["saving"][o] = {"one_time": e["one_time"], "recurring": e["recurring"],
                                "low": e["low"], "high": e["high"], "unit": e["unit"],
                                "context": e["scenario"], "measured_with_solc": e["solc"]}
        out["findings"].append(row)
    for d in sorted(g.rejected, key=lambda x: int(x["line"] or 0)):
        out["rejected"].append({"line": int(d["line"] or 0), "pattern": d["pattern"],
                                "contract": d["contract"], "code": d["snippet"],
                                "reason": d["reason"]})
    return out


def show(r):
    """Human-readable report of one file."""
    print("%s: %d findings, %d rejected candidates" % (
        r["file"], len(r["findings"]), len(r["rejected"])))
    for f in r["findings"]:
        savings = "; ".join("optimizer %s: %s" % (o, ", ".join(
            "%s %+.0f" % (label, s[key]) for key, label in (("one_time", "one-time"),
                                                            ("recurring", "recurring"))
            if s[key]) or "0") for o, s in f["saving"].items())
        print("  line %-5d %-28s %-12s %s" % (f["line"], DISPLAY_NAMES[f["pattern"]],
                                              f["verdict"].upper(),
                                              "for information, already in efficient form"
                                              if f["informational"] else savings))
        if f["condition"]:
            print("  %s condition: %s" % (" " * 10, f["condition"]))
    for f in r["rejected"]:
        print("  line %-5d %-28s %-12s %s" % (f["line"], DISPLAY_NAMES[f["pattern"]],
                                              "REJECTED", f["reason"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", metavar="FILE")
    ap.add_argument("--solc", help="compiler version, for example 0.8.26")
    ap.add_argument("--optimizer", choices=["off", "on", "both"], default="both")
    ap.add_argument("--fork", choices=FORKS, type=str.upper, default=DEFAULT_FORK)
    ap.add_argument("--loop-iterations", type=int, default=1)
    ap.add_argument("--calldata-words", type=int, default=1,
                    help="size of a memory argument in 32-byte words")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    est = Estimator()
    reports = [analyse(p, est, a) for p in a.files]
    if a.json:
        json.dump(reports, sys.stdout, indent=1)
        print()
    else:
        for r in reports:
            show(r)


if __name__ == "__main__":
    main()
