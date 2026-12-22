"""
Context-aware re-estimation of a corpus run.

Reads detections.csv written by run_corpus.py and, for every detection, looks up the measured
saving for its own context (estimator.py), under optimizer off and on. Writes
estimates.csv (one row per detection) and estimates_summary.json / .md (per pattern).

One-time savings (per deployment, or when a variable is first set) and recurring savings (every
execution) are summed separately: a contract is deployed once but called many times, so one
total would hide which kind it is made of.

    python3 estimate_corpus.py --run OUTDIR [--fork CANCUN] [--loop-iterations 1]
                               [--calldata-words 1]
"""

import argparse
import csv
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from estimator import Estimator, calibrated_version  # noqa: E402
from gaswise_core import (PATTERN_NAMES, PATTERN_SAVINGS, DISPLAY_NAMES,  # noqa: E402
                          INFORMATIONAL_PATTERNS)

csv.field_size_limit(10 ** 8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--fork", default="CANCUN")
    ap.add_argument("--loop-iterations", type=int, default=1)
    ap.add_argument("--calldata-words", type=int, default=1)
    a = ap.parse_args()
    est = Estimator()
    rows = list(csv.DictReader(open(os.path.join(a.run, "detections.csv"))))
    out = []
    for r in rows:
        vr = json.loads(r.get("version_range") or "[null, null]")
        vr = (tuple(vr[0]) if vr[0] else None, tuple(vr[1]) if vr[1] else None)
        det = {"pattern": r["pattern"], "features": json.loads(r.get("features") or "{}")}
        row = {"file": r["file"], "line": r["line"], "pattern": r["pattern"],
               "applicability": r.get("applicability", ""),
               "solc_calibrated": calibrated_version(vr),
               "contract": r.get("contract", "")}
        for opt in (False, True):
            e = est.estimate(det, vr, optimizer=opt, fork=a.fork,
                             loop_iterations=a.loop_iterations,
                             calldata_words=a.calldata_words)
            tag = "on" if opt else "off"
            row.update({"est_%s" % tag: e["value"], "low_%s" % tag: e["low"],
                        "high_%s" % tag: e["high"], "scenario_%s" % tag: e["scenario"],
                        "once_%s" % tag: e["one_time"], "recurring_%s" % tag: e["recurring"],
                        "unit": e["unit"]})
        out.append(row)
    with open(os.path.join(a.run, "estimates.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0].keys()) if out else ["file"])
        w.writeheader()
        w.writerows(out)

    summary = {}
    md = ["| Pattern | Instances | Unit | Fixed constant (submitted) | Context-aware median, "
          "optimizer off | ... on | Range (min..max) | Instances with saving > 0 (off / on) |",
          "|---|---|---|---|---|---|---|---|"]
    groups = []
    for p in PATTERN_NAMES:
        allp = [r for r in out if r["pattern"] == p]
        groups.append((p, "all", allp))
        for app in ("safe", "conditional"):
            sub = [r for r in allp if r["applicability"] == app]
            if sub and len(sub) != len(allp):
                groups.append((p, app, sub))
    for p, app, xs in groups:
        label = DISPLAY_NAMES[p] + (" (informational)" if p in INFORMATIONAL_PATTERNS else "") + \
            ("" if app == "all" else " - %s only" % app)
        key = p if app == "all" else "%s:%s" % (p, app)
        if not xs:
            summary[key] = {"instances": 0}
            md.append("| %s | 0 | | %d | | | | |" % (label, PATTERN_SAVINGS[p]))
            continue
        off = [float(r["est_off"]) for r in xs]
        on = [float(r["est_on"]) for r in xs]
        lo = min(min(float(r["low_off"]), float(r["low_on"])) for r in xs)
        hi = max(max(float(r["high_off"]), float(r["high_on"])) for r in xs)
        units = sorted({r["unit"].split(" (")[0] for r in xs})
        s = {"instances": len(xs), "unit": units, "fixed_constant": PATTERN_SAVINGS[p],
             "median_off": statistics.median(off), "median_on": statistics.median(on),
             "sum_off": sum(off), "sum_on": sum(on), "min": lo, "max": hi,
             "positive_off": sum(1 for x in off if x > 0),
             "positive_on": sum(1 for x in on if x > 0),
             "scenarios_off": {}}
        for part in ("once", "recurring"):
            for tag in ("off", "on"):
                vals = [float(r["%s_%s" % (part, tag)]) for r in xs]
                s["%s_sum_%s" % (part, tag)] = sum(vals)
                s["%s_median_%s" % (part, tag)] = statistics.median(vals)
        for r in xs:
            s["scenarios_off"][r["scenario_off"]] = s["scenarios_off"].get(r["scenario_off"], 0) + 1
        summary[key] = s
        md.append("| %s | %d | %s | %d | %g | %g | %g .. %g | %.1f%% / %.1f%% |" % (
            label, len(xs), "; ".join(units), PATTERN_SAVINGS[p], s["median_off"],
            s["median_on"], lo, hi, 100.0 * s["positive_off"] / len(xs),
            100.0 * s["positive_on"] / len(xs)))
    # Totals over all detections, as one execution of each (the paper's aggregate-impact view).
    # Informational patterns are shown separately and are not part of the potential saving.
    tot = {}
    for name, keep in (("potential", lambda p: p not in INFORMATIONAL_PATTERNS),
                       ("informational", lambda p: p in INFORMATIONAL_PATTERNS)):
        xs = [r for r in out if keep(r["pattern"])]
        tot[name] = {"fixed": sum(PATTERN_SAVINGS[r["pattern"]] for r in xs),
                     "off": sum(float(r["est_off"]) for r in xs),
                     "on": sum(float(r["est_on"]) for r in xs)}
        for part in ("once", "recurring"):
            for tag in ("off", "on"):
                tot[name]["%s_%s" % (part, tag)] = sum(
                    float(r["%s_%s" % (part, tag)]) for r in xs)
    md += ["", "| Pattern | Share of potential saving: fixed constants | context-aware, off | "
           "context-aware, on |", "|---|---|---|---|"]
    for p in PATTERN_NAMES:
        if p in INFORMATIONAL_PATTERNS:
            continue
        xs = [r for r in out if r["pattern"] == p]
        f = sum(PATTERN_SAVINGS[p] for _ in xs)
        o = sum(float(r["est_off"]) for r in xs)
        n = sum(float(r["est_on"]) for r in xs)
        tp = tot["potential"]
        md.append("| %s | %.2f%% | %.2f%% | %.2f%% |" % (
            DISPLAY_NAMES[p], 100 * f / tp["fixed"] if tp["fixed"] else 0,
            100 * o / tp["off"] if tp["off"] else 0, 100 * n / tp["on"] if tp["on"] else 0))
    md.append("| **Total potential saving (gas)** | %.0f | %.0f | %.0f |" % (
        tot["potential"]["fixed"], tot["potential"]["off"], tot["potential"]["on"]))
    md.append("| Informational, not counted: %s | %.0f | %.0f | %.0f |" % (
        ", ".join(DISPLAY_NAMES[p] for p in sorted(INFORMATIONAL_PATTERNS)),
        tot["informational"]["fixed"], tot["informational"]["off"], tot["informational"]["on"]))
    md += ["", "| Pattern | One-time saving, median and total (off / on) | "
           "Recurring saving per execution, median and total (off / on) |", "|---|---|---|"]
    for p in PATTERN_NAMES:
        s = summary.get(p) or {}
        if not s.get("instances"):
            continue
        md.append("| %s%s | %g / %g; %.0f / %.0f | %g / %g; %.0f / %.0f |" % (
            (DISPLAY_NAMES[p], " (informational)" if p in INFORMATIONAL_PATTERNS else "") +
            tuple(s["%s_%s_%s" % (part, what, tag)] for part in ("once", "recurring")
                  for what in ("median", "sum") for tag in ("off", "on"))))
    t = tot["potential"]
    md.append("| **Potential, total** | %.0f / %.0f | %.0f / %.0f |" % (
        t["once_off"], t["once_on"], t["recurring_off"], t["recurring_on"]))
    summary["_totals"] = tot
    summary["_context"] = {"fork": a.fork, "loop_iterations": a.loop_iterations,
                           "calldata_words": a.calldata_words}
    json.dump(summary, open(os.path.join(a.run, "estimates_summary.json"), "w"), indent=2)
    open(os.path.join(a.run, "estimates_summary.md"), "w").write("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
