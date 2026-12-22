#!/usr/bin/env python3
"""
Summarise exp7_validate_estimates.py: estimated versus measured saving on real contracts.

    python3 exp7_report.py --run DIR [--run DIR ...]      writes DIR/summary.json and summary.md

For each pattern and optimizer setting, over every transaction that executes at least one
rewritten finding:
  estimate / measured, fixed / measured   ratio of the totals (1.00 = exact);
  within 10%                              share of transactions whose estimate is within 10% of
                                          the measured saving;
  median error                            median absolute error per transaction, in gas.
Packing is evaluated per contract: the deployment against the slots expected to be initialised
together less the estimated cost of the larger code, and the calls against the first-write and
recurring estimates. The deployment side effect of the other rewrites (their change of the
deployed code, which the estimator does not credit) is reported separately. Transactions that
read the remaining gas are excluded: any saving changes what they compute.
"""

import argparse
import collections
import json
import os
import statistics as st

P1, P2, P3, P4, P6 = ("non_payable_constructor", "inefficient_memory_usage", "post_increment",
                      "potential_bitshift_optimization", "inefficient_storage_slots")
NAMES = {P1: "Non-payable constructor", P2: "Memory to calldata", P3: "Post increment",
         P4: "Bit shifting", P6: "Storage-slot packing"}


def near(a, b, tol=0.1):
    return abs(a - b) <= tol * abs(b)


def compare(rows):
    """Totals and error statistics of rows with measured, estimate and fixed."""
    m, e, f = (sum(r[k] for r in rows) for k in ("measured", "estimate", "fixed"))
    k = len(rows)
    return {"transactions": k, "contracts": len({(r["file"], r["contract"]) for r in rows}),
            "measured": m, "estimate": round(e, 1), "fixed": f,
            "estimate_ratio": round(e / m, 3) if m else None,
            "fixed_ratio": round(f / m, 3) if m else None,
            "within10": sum(near(r["estimate"], r["measured"]) for r in rows) / k if k else None,
            "fixed_within10": sum(near(r["fixed"], r["measured"]) for r in rows) / k
            if k else None,
            "median_error": st.median(abs(r["estimate"] - r["measured"]) for r in rows)
            if k else None,
            "fixed_median_error": st.median(abs(r["fixed"] - r["measured"]) for r in rows)
            if k else None}


def summarise(run):
    infos, rows = [], []
    for line in open(os.path.join(run, "measurements.jsonl")):
        d = json.loads(line)
        infos.append(d["info"])
        rows += d["rows"]
    ok = [r for r in rows if r["status"] == "ok"]
    out = {"files": len(infos),
           "skipped": dict(collections.Counter(
               "does not compile" if (i.get("skipped") or "").startswith("does not compile")
               else (i.get("skipped") or "measured").split(":")[0] for i in infos)),
           "contracts": dict(collections.Counter(c[1] for i in infos
                                                 for c in i.get("contracts", []))),
           "dropped": dict(sum((collections.Counter(i.get("dropped") or {}) for i in infos),
                               collections.Counter())),
           "solc": dict(collections.Counter(i["solc"] for i in infos if i.get("contracts")))}
    out["patterns"] = {}
    for p in (P1, P2, P3, P4):
        out["patterns"][p] = {o: compare([r for r in ok if r["pattern"] == p and
                                          r["optimizer"] == o and r.get("executions")])
                              for o in ("off", "on")}
    # packing, per contract
    pack = {}
    for o in ("off", "on"):
        by = collections.defaultdict(list)
        for r in ok:
            if r["pattern"] == P6 and r["optimizer"] == o:
                by[(r["file"], r["contract"])].append(r)
        dep, first, recur = [], [0, 0, 0], [0, 0, 0]
        for rs in by.values():
            d = next((r for r in rs if r["tx"] == "deployment"), None)
            if d is None:
                continue
            dep.append(d)
            best = max([r["measured"] for r in rs if r["tx"] != "deployment"] or [0])
            first[0] += bool(d["first_write"])
            first[1] += bool(d["first_write"]) and best >= 0.8 * d["first_write"]
            first[2] += not d["first_write"] and best >= 15000
            recur[0] += d["recurring"] >= 1000
            recur[1] += d["recurring"] >= 1000 and best >= 1000
        c = compare(dep)
        c["slots"] = sum(d["slots"] for d in dep)
        c["storage_only_ratio"] = round(sum(d["storage"] for d in dep) / c["measured"], 3) \
            if c["measured"] else None
        bytes_ = sorted(-d["code_bytes"] for d in dep)
        c["code_bytes_added"] = {"median": st.median(bytes_), "q1": bytes_[len(bytes_) // 4],
                                 "q3": bytes_[3 * len(bytes_) // 4],
                                 "total_gas": 200 * sum(bytes_),
                                 "estimated_gas": round(sum(d["code_cost"] for d in dep))} \
            if dep else None
        c["first_write"] = {"expected": first[0], "observed": first[1], "unexpected": first[2]}
        c["recurring"] = {"expected": recur[0], "observed": recur[1]}
        pack[o] = c
    out["patterns"][P6] = pack
    # one-time side effect of the other rewrites: smaller or larger deployed code
    out["deployment_side_effect"] = {}
    for p in (P2, P3, P4):
        for o in ("off", "on"):
            v = [r["measured"] for r in ok if r["pattern"] == p and r["optimizer"] == o and
                 r["tx"] == "deployment"]
            b = [r.get("code_bytes", 0) for r in ok if r["pattern"] == p and
                 r["optimizer"] == o and r["tx"] == "deployment"]
            if v:
                q = sorted(v)
                out["deployment_side_effect"].setdefault(p, {})[o] = {
                    "contracts": len(v), "median": st.median(v), "q1": q[len(q) // 4],
                    "q3": q[3 * len(q) // 4], "min": q[0], "max": q[-1],
                    "median_code_bytes": st.median(b)}
    # behaviour: every pair of transactions, by the verdict of the rewrites involved
    beh = collections.defaultdict(collections.Counter)
    diffs = []
    gas = [r for r in rows if r["status"] == "reads remaining gas"]
    out["reads_remaining_gas"] = {
        "transactions": len(gas), "different": sum(not r["same"] for r in gas),
        "contracts": sorted({r["contract"] for r in gas})}
    for r in rows:
        if r["status"] in ("no trace", "reads remaining gas"):
            continue
        v = r.get("verdict") or "safe"
        if r["tx"] == "deployment" and r["pattern"] in (P2, P3, P4) and r["status"] == "ok":
            continue                                       # counted with the calls below
        beh[v]["same" if r["status"] == "ok" else "different"] += 1
        if r["status"] != "ok":
            diffs.append({k: r.get(k) for k in ("contract", "pattern", "optimizer", "tx",
                                                "status", "verdict")})
    out["behaviour"] = {k: dict(v) for k, v in beh.items()}
    out["behaviour_differences"] = diffs
    return out


def markdown(name, s):
    x = lambda v, f="%.2f": "-" if v is None else f % v                      # noqa: E731
    md = ["# Estimated versus measured saving on real contracts: %s" % name, "",
          "%d files; %s. Contracts: %s." % (
              s["files"], "; ".join("%s: %d" % kv for kv in sorted(s["skipped"].items())),
              "; ".join("%s: %d" % kv for kv in sorted(s["contracts"].items()))), "",
          "| Pattern | Optimizer | Contracts | Transactions | Measured (gas) | Context-aware / "
          "measured | Fixed / measured | Within 10% (context-aware / fixed) | Median error, gas "
          "(context-aware / fixed) |", "|---|---|---|---|---|---|---|---|---|"]
    for p, c in s["patterns"].items():
        for o in ("off", "on"):
            r = c[o]
            if not r["transactions"]:
                continue
            md.append("| %s%s | %s | %d | %d | %d | %s | %s | %.0f%% / %.0f%% | %.0f / %.0f |" % (
                NAMES[p], " (deployment)" if p == P6 else "", o, r["contracts"],
                r["transactions"], r["measured"], x(r["estimate_ratio"]), x(r["fixed_ratio"]),
                100 * r["within10"], 100 * r["fixed_within10"], r["median_error"],
                r["fixed_median_error"]))
    pk = s["patterns"][P6]
    cb = pk["on"]["code_bytes_added"] or {}
    md += ["", "Packing, code added by the optimizer: median %s bytes per contract (quartiles %s, "
           "%s); %s gas in total, estimated %s. Without this term the estimate would be %s of "
           "the measured saving (optimizer on)." % (
               cb.get("median"), cb.get("q1"), cb.get("q3"), cb.get("total_gas"),
               cb.get("estimated_gas"), x(pk["on"]["storage_only_ratio"])),
           "First write next to a set neighbour (optimizer off): expected in %(expected)d "
           "contracts, observed in %(observed)d of them and in %(unexpected)d others."
           % pk["off"]["first_write"],
           "Recurring saving of at least 1,000 gas (optimizer off): expected in %(expected)d "
           "contracts, observed in %(observed)d of them." % pk["off"]["recurring"], "",
           "| Deployment side effect (code size) | Contracts | Median off / on (gas) | "
           "Interquartile range off | on |", "|---|---|---|---|---|"]
    for p, c in s["deployment_side_effect"].items():
        a, b = c.get("off"), c.get("on")
        md.append("| %s | %d | %.0f / %.0f | %d .. %d | %d .. %d |" % (
            NAMES[p], a["contracts"], a["median"], b["median"], a["q1"], a["q3"], b["q1"],
            b["q3"]))
    md += ["", "Behaviour (status, return data, logs): %s." % "; ".join(
        "%s rewrites: %d transactions, %d different" % (k, sum(v.values()),
                                                        v.get("different", 0))
        for k, v in sorted(s["behaviour"].items()))]
    g = s["reads_remaining_gas"]
    if g["transactions"]:
        md.append("Excluded: %d transactions that read the remaining gas (%s), %d of them with a "
                  "different result." % (g["transactions"], ", ".join(g["contracts"]),
                                         g["different"]))
    for d in s["behaviour_differences"]:
        md.append("- %(contract)s, %(pattern)s, optimizer %(optimizer)s, %(tx)s: %(status)s "
                  "(verdict: %(verdict)s)" % d)
    if s["dropped"]:
        md += ["", "Rewrites not measured: " + "; ".join("%s: %d" % kv for kv in
                                                         sorted(s["dropped"].items())) + "."]
    return "\n".join(md) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="append", required=True)
    a = ap.parse_args()
    for run in a.run:
        s = summarise(run)
        json.dump(s, open(os.path.join(run, "summary.json"), "w"), indent=1)
        text = markdown(os.path.basename(run.rstrip("/")), s)
        open(os.path.join(run, "summary.md"), "w").write(text)
        print(text)


if __name__ == "__main__":
    main()
