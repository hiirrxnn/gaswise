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
read the remaining gas, a block hash or block randomness are excluded and counted: these values
differ between the original and the rewritten contract whether or not the rewrite is correct.
"""

import argparse
import collections
import json
import os
import statistics as st

P1, P2, P3, P4, P6 = ("non_payable_constructor", "inefficient_memory_usage", "post_increment",
                      "potential_bitshift_optimization", "inefficient_storage_slots")
EXCLUDED = ("reads remaining gas", "reads block randomness")
CODE_DEPOSIT = 200                                # gas per byte of deployed code
NAMES = {P1: "Non-payable constructor", P2: "Memory to calldata", P3: "Post increment",
         P4: "Bit shifting", P6: "Storage-slot packing"}


def near(a, b, tol=0.1):
    return abs(a - b) <= tol * abs(b)


def compare(rows):
    """Totals and error statistics of rows with measured, estimate and fixed."""
    m, e, f = (sum(r[k] for r in rows) for k in ("measured", "estimate", "fixed"))
    k = len(rows)
    # sensitivity: the transaction with the largest error, and the ratio without it
    worst = max(rows, key=lambda r: abs(r["estimate"] - r["measured"])) if rows else None
    rest = m - worst["measured"] if rows else 0
    return {"transactions": k, "contracts": len({(r["file"], r["contract"]) for r in rows}),
            "measured": m, "estimate": round(e, 1), "fixed": f,
            "estimate_ratio": round(e / m, 3) if m else None,
            "fixed_ratio": round(f / m, 3) if m else None,
            "within10": sum(near(r["estimate"], r["measured"]) for r in rows) / k if k else None,
            "fixed_within10": sum(near(r["fixed"], r["measured"]) for r in rows) / k
            if k else None,
            "largest_error": {x: worst.get(x) for x in ("contract", "tx", "executions", "estimate",
                                                        "measured")} if rows else None,
            "estimate_ratio_without_largest_error":
                round((e - worst["estimate"]) / rest, 3) if rest else None,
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
    # What the saving of a payable constructor consists of: the check itself (the estimate), smaller
    # deployed code (contracts that embed the creation code of another one), and the rest, which is
    # smaller creation code and less execution where the optimizer simplifies the constructor.
    out["constructor_parts"] = {}
    for o in ("off", "on"):
        v = [r for r in ok if r["pattern"] == P1 and r["optimizer"] == o and
             r.get("estimate") is not None]
        total, check = sum(r["measured"] for r in v), sum(r["estimate"] for r in v)
        code = CODE_DEPOSIT * sum(r["code_bytes"] for r in v)
        out["constructor_parts"][o] = {
            "measured": total, "check": check, "deployed_code": code,
            "other": total - check - code, "contracts": len(v),
            "costs_gas": sum(r["measured"] < 0 for r in v),
            "min": min((r["measured"] for r in v), default=None),
            "more_than_10_below_estimate": sum(r["measured"] < r["estimate"] - 10 for r in v),
            "more_than_100_above_estimate": sum(r["measured"] - r["estimate"] > 100 for r in v)}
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
                    "costs_gas": sum(x < 0 for x in v),
                    "median_code_bytes": st.median(b)}
    # behaviour: every pair of transactions, by the verdict of the rewrites involved
    beh, reached = collections.defaultdict(collections.Counter), collections.Counter()
    diffs = []
    out["excluded"] = {}
    for why in EXCLUDED:
        x = [r for r in rows if r["status"] == why]
        out["excluded"][why] = {
            "transactions": len(x), "different": sum(not r["same"] for r in x),
            "contracts": sorted({r["contract"] for r in x})}
    for r in rows:
        if r["status"] == "no trace" or r["status"] in EXCLUDED:
            continue
        v = r.get("verdict") or "safe"
        if r["tx"] == "deployment" and r["pattern"] in (P2, P3, P4) and r["status"] == "ok":
            continue                                       # counted with the calls below
        beh[v]["same" if r["status"] == "ok" else "different"] += 1
        # Did the transaction run rewritten code? Known from the trace for increments and shifts
        # and from the called function for calldata. A payable constructor runs once, at
        # deployment. For packing, a changed gas use shows that a moved variable was accessed.
        reached[v] += bool(r["pattern"] == P1 or r.get("executions") or
                           (r["pattern"] == P6 and (r.get("measured") or r["status"] != "ok")))
        if r["status"] != "ok":
            diffs.append({k: r.get(k) for k in ("contract", "pattern", "optimizer", "tx",
                                                "status", "verdict")})
    out["behaviour"] = {k: dict(v) for k, v in beh.items()}
    out["behaviour_rewrite_executed"] = dict(reached)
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
    md += ["", "| Largest error of a single transaction | Optimizer | Contract, transaction | "
           "Executions | Estimated | Measured | Ratio of the totals with / without it |",
           "|---|---|---|---|---|---|---|"]
    for p, c in s["patterns"].items():
        for o in ("off", "on"):
            w = c[o]["largest_error"]
            if w:
                md.append("| %s | %s | %s, %s | %s | %.0f | %.0f | %s / %s |" % (
                    NAMES[p], o, w["contract"], w["tx"].split("(")[0], w["executions"] or "-",
                    w["estimate"], w["measured"], x(c[o]["estimate_ratio"]),
                    x(c[o]["estimate_ratio_without_largest_error"])))
    pk = s["patterns"][P6]
    cb = pk["on"]["code_bytes_added"] or {}
    for o, c in s["constructor_parts"].items():
        md += ["", "Constructor saving, optimizer %s: %d gas = %d for the check itself (estimate) + "
               "%d for smaller deployed code + %d other. Of %d contracts, %d are more than 100 gas "
               "above the estimate, %d more than 10 gas below it, and %d cost gas." % (
                   o, c["measured"], c["check"], c["deployed_code"], c["other"], c["contracts"],
                   c["more_than_100_above_estimate"], c["more_than_10_below_estimate"],
                   c["costs_gas"])]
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
           "Interquartile range off | on | More expensive off / on |", "|---|---|---|---|---|---|"]
    for p, c in s["deployment_side_effect"].items():
        a, b = c.get("off"), c.get("on")
        md.append("| %s | %d | %.0f / %.0f | %d .. %d | %d .. %d | %d / %d |" % (
            NAMES[p], a["contracts"], a["median"], b["median"], a["q1"], a["q3"], b["q1"],
            b["q3"], a["costs_gas"], b["costs_gas"]))
    md += ["", "Behaviour (status, return data, logs): %s." % "; ".join(
        "%s rewrites: %d transactions, %d of which ran rewritten code, %d different" % (
            k, sum(v.values()), s["behaviour_rewrite_executed"].get(k, 0), v.get("different", 0))
        for k, v in sorted(s["behaviour"].items()))]
    for why, g in s["excluded"].items():
        if g["transactions"]:
            md.append("Excluded, %s: %d transactions, %d of them with a different result (%s)." % (
                why, g["transactions"], g["different"], ", ".join(g["contracts"])))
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
