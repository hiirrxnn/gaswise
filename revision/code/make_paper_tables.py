"""
Regenerate every table and figure of the revised paper from the experiment outputs.

    python3 make_paper_tables.py --results ../results --out OUTDIR      # the published results
    python3 make_paper_tables.py --modern RUN --historical RUN \
        --oracle HOLDOUT_RUN --oracle-dev DEV_RUN --validation-modern EXP7_DIR \
        --validation-historical EXP7_DIR --fixed-block-hash EXP7C/fixed_block_hash.json \
        --benchmark EXP5_DIR --gassaver EXP6_DIR --bytecode bytecode_size.json \
        --compiler compiler_study.json --scalability scalability.json \
        --historical-tools EXP5B/summary.json --adjudicated adjudicated_sample.json \
        --out OUTDIR [--fill TEMPLATE OUTPUT]...

RUN directories come from run_corpus.py followed by estimate_corpus.py; the oracle runs from
recall/oracle_solc.py followed by recall/summarize_recall.py; the validation runs from
exp7_validate_estimates.py followed by exp7_report.py, and fixed_block_hash.json from
exp7c_fixed_block_hash.py; EXP5_DIR from exp5_tool_benchmark.py --report and
exp5_fp_categories.py; EXP6_DIR from exp6_gassaver_pecatch.py; the remaining files from exp3b,
exp3, exp4, exp5b and exp1b. Tables and figures are written as LaTeX fragments (they need graphicx
and pgfplots), the numbers cited in the text as numbers.json. --fill replaces the @@NAME@@
placeholders of a text by these numbers; a .md file gets them as plain text. The script stops if a
placeholder has no value, or if a statement made in words does not hold in the data
(check_claims).
"""

import argparse
import csv
import gzip
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from gaswise_core import PATTERN_NAMES, PATTERN_SAVINGS, INFORMATIONAL_PATTERNS  # noqa: E402

SHORT = {
    "non_payable_constructor": "Non-payable constructor",
    "inefficient_memory_usage": "Memory to calldata",
    "post_increment": "Post increment",
    "potential_bitshift_optimization": "Bit shifting",
    "gas_refund": "Storage reset$^{\\dagger}$",
    "inefficient_storage_slots": "Storage-slot packing",
}
SCENARIO_SHORT = {                       # also the row order of the calibration table
    "standalone": "standalone",
    "derived contract made payable": "derived contract",
    "only base contract made payable": "base contract only",
    "bytes param, function reads length only": "bytes, length only",
    "bytes param, function reads every element": "bytes, every byte read",
    "bytes param, function copies it to storage": "bytes, copied to storage",
    "uint[] param, function reads length only": "uint[], length only",
    "uint[] param, function reads every element": "uint[], every element read once",
    "uint[] param, function reads every element twice": "uint[], every element read twice",
    "address[] param, function reads length only": "address[], length only",
    "address[] param, function reads every element": "address[], every element read once",
    "address[] param, function reads every element twice":
        "address[], every element read twice",
    "local loop counter": "local counter, loop update",
    "local counter, separate statement": "local counter, statement",
    "storage loop counter": "storage counter",
    "local counter, unchecked": "local counter, unchecked",
    "storage counter, unchecked": "storage counter, unchecked",
    "x*2 -> x<<1, checked": "x*2, checked",
    "x*2 -> x<<1, unchecked/wrapping": "x*2, unchecked",
    "x/2 -> x>>1, checked": "x/2, checked",
    "x/2 -> x>>1, unchecked/wrapping": "x/2, unchecked",
    "x*2 -> x<<1, unchecked/wrapping, operand computed by a call":
        "f(x)*2, unchecked",
    "x/2 -> x>>1, unchecked/wrapping, operand computed by a call":
        "f(x)/2, unchecked",
    "clear a nonzero slot that is already read in the transaction (warm)": "warm slot",
    "clear a nonzero slot that is not otherwise accessed (cold)": "cold slot",
    "initialise both co-located variables (zero->nonzero)": "first write of both together",
    "first write of one variable, neighbour already set (zero->nonzero)":
        "first write of one, neighbor set",
    "update both (nonzero->nonzero)": "update both",
    "read both": "read both",
    "update one variable only": "update one",
    "clear one variable, neighbour stays set (nonzero->zero)": "clear one, neighbor set",
    "deployment (variables not initialised)": "deployment, neither set",
}
SCENARIO_ORDER = list(SCENARIO_SHORT)
SHARED = ["inefficient_memory_usage", "post_increment", "potential_bitshift_optimization"]
VERSIONS = ["0.4.26", "0.5.17", "0.6.12", "0.7.6", "0.8.20", "0.8.26", "0.8.30"]


def read(path):
    """Open a result file. The published results keep the large CSV files compressed (.gz)."""
    if not os.path.exists(path) and os.path.exists(path + ".gz"):
        return gzip.open(path + ".gz", "rt", newline="")
    return open(path)


def n(x, d=0):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "--"
    s = "{:,.{d}f}".format(x, d=d)
    return s.replace("-", "$-$") if s.startswith("-") else s


def wilson(k, m, z=1.959964):
    if m == 0:
        return None
    p, d = k / m, 1 + z * z / m
    c, h = (p + z * z / (2 * m)) / d, z * math.sqrt(p * (1 - p) / m + z * z / (4 * m * m)) / d
    return max(0.0, c - h), min(1.0, c + h)


def pct_ci(k, m):
    if m == 0:
        return "--"
    lo, hi = wilson(k, m)
    return "%.1f [%.1f, %.1f]" % (100 * k / m, 100 * lo, 100 * hi)


def table(caption, label, cols, header, rows, notes="", wide=False, spanner="", place="t",
          width=None):
    """A ruled table with bold headers. A header cell may hold several lines, separated by a
    newline; `spanner` is an optional row above the header; "---" in `rows` draws a rule. `width`
    sets the text to that width instead of shrinking the table only when it is too wide."""
    env, col = ("table*", "\\textwidth") if wide else ("table", "\\columnwidth")
    lines = [h.split("\n") for h in header]
    depth = max(len(x) for x in lines)
    head = [" & ".join("\\textbf{%s}" % x[i] if i < len(x) and x[i] else "" for x in lines) +
            " \\\\" for i in range(depth)]
    out = ["\\begin{%s}[%s]" % (env, place), "\\centering", "\\caption{%s}" % caption,
           "\\label{%s}" % label, "\\renewcommand{\\arraystretch}{1.2}",
           "\\resizebox{%s}{!}{%%" % width if width else
           # shrink the table only if it is wider than the text block
           "\\resizebox{\\ifdim\\width>%s %s\\else\\width\\fi}{!}{%%" % (col, col),
           "\\begin{tabular}{|%s|}" % "|".join(cols), "\\hline"]
    out += ([spanner + " \\\\", "\\hline"] if spanner else []) + head + ["\\hline"]
    for r in rows:
        out.append("\\hline" if r == "---" else " & ".join(r) + " \\\\")
    out += ["\\hline", "\\end{tabular}}"]
    if notes:
        out += ["\\par\\smallskip", "\\begin{minipage}{%s}\\footnotesize %s\\end{minipage}" % (
            col, notes)]
    out.append("\\end{%s}" % env)
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------- prevalence/impact

CORPORA = (("historical", "Historical", "H"), ("modern", "Modern", "M"))


def load_run(run):
    return (json.load(open(os.path.join(run, "stats.json"))),
            json.load(open(os.path.join(run, "estimates_summary.json"))))


def prevalence_table(runs):
    """Prevalence and applicability of the six patterns; runs: corpus -> run directory."""
    data = {c: load_run(r)[0] for c, r in runs.items()}
    used = [x for x in CORPORA if x[0] in runs]
    rows = []
    for p in PATTERN_NAMES:
        row = [SHORT[p]]
        for c, _, _ in used:
            s, N = data[c]["per_pattern"][p], data[c]["contracts"]
            row += ["%s (%.1f)" % (n(s["contracts"]), 100 * s["contracts"] / N),
                    n(s["instances"]), "%s / %s / %s" % (
                        n(s["instances"] - s["conditional"]), n(s["conditional"]),
                        n(s["rejected"]))]
        rows.append(row)
    rows.append("---")
    row = ["Any pattern"]
    for c, _, _ in used:
        st = data[c]
        cond = sum(x["conditional"] for x in st["per_pattern"].values())
        rej = sum(x["rejected"] for x in st["per_pattern"].values())
        row += ["%s (%.1f)" % (n(st["with_pattern"]), 100 * st["with_pattern"] / st["contracts"]),
                n(st["instances"]), "%s / %s / %s" % (n(st["instances"] - cond), n(cond), n(rej))]
    rows.append(row)
    top = "".join(" & \\multicolumn{3}{c|}{\\textbf{%s corpus (%s contracts)}}" % (
        label, n(data[c]["contracts"])) for c, label, _ in used)
    return table("Prevalence of the Six Patterns and Verdicts of the Applicability Checks",
                 "tab:prevalence", "l" + "rrr" * len(used),
                 ["Pattern"] + ["Contracts (\\%)", "Instances", "Safe / cond. / rejected"] *
                 len(used), rows,
                 "Contracts: number (\\%) of contracts with at least one reported instance. Rejected "
                 "candidates are not counted as instances. $^{\\dagger}$Reports existing clears for "
                 "information; not an optimization opportunity.", wide=True, spanner=top)


def mgas(x):
    """Total in millions of gas."""
    x = x / 1e6
    return n(x, 0 if abs(x) >= 100 else 1 if abs(x) >= 10 else 2)


def impact_table(runs):
    """Fixed constants against context-aware one-time and recurring savings."""
    rows = []
    for c, label, _ in CORPORA:
        if c not in runs:
            continue
        st, es = load_run(runs[c])
        pot = es["_totals"]["potential"]
        rows += [["\\multicolumn{7}{|l|}{\\emph{%s corpus (%s contracts)}}" % (
            label, n(st["contracts"]))], "---"]
        for p in PATTERN_NAMES:
            e = es.get(p) or {}
            if p in INFORMATIONAL_PATTERNS or not e.get("instances"):
                continue
            f = PATTERN_SAVINGS[p] * e["instances"]
            med = lambda part: "%s / %s" % (n(e["%s_median_off" % part]),     # noqa: E731
                                            n(e["%s_median_on" % part]))
            sm = lambda part: "%s / %s" % (mgas(e["%s_sum_off" % part]),      # noqa: E731
                                           mgas(e["%s_sum_on" % part]))
            once, rec = p in (PATTERN_NAMES[0], PATTERN_NAMES[-1]), p != PATTERN_NAMES[0]
            rows.append([SHORT[p], n(PATTERN_SAVINGS[p]), mgas(f),
                         med("once") if once else "--", sm("once") if once else "--",
                         med("recurring") if rec else "--", sm("recurring") if rec else "--"])
        rows.append(["Total", "", mgas(pot["fixed"]), "",
                     "%s / %s" % (mgas(pot["once_off"]), mgas(pot["once_on"])), "",
                     "%s / %s" % (mgas(pot["recurring_off"]), mgas(pot["recurring_on"]))])
        rows.append("---")
    if rows and rows[-1] == "---":
        rows.pop()
    header = ["Pattern", "Per instance", "Total (M)"] + ["Median", "Total (M)"] * 2
    return table("Potential Saving of the Reported Instances: Fixed Constants and Context-Aware "
                 "Estimates (Gas)", "tab:impact", "lrrrrrr", header, rows,
                 "Context-aware estimates for the newest compiler that each pragma admits, Cancun, "
                 "optimizer off / on. One-time savings are earned at deployment or when a "
                 "variable is first set; recurring savings are earned by every execution and counted "
                 "once per instance, with one loop iteration and a one-word argument. Medians are "
                 "per instance; totals are in millions of gas.", wide=True,
                 spanner=" & \\multicolumn{2}{c|}{\\textbf{Constants}} & "
                 "\\multicolumn{2}{c|}{\\textbf{Context-aware, one-time}} & "
                 "\\multicolumn{2}{c|}{\\textbf{Context-aware, recurring}}")


def prevalence_series(run):
    st = json.load(open(os.path.join(run, "stats.json")))
    N = st["contracts"]
    return {p: (st["per_pattern"][p]["instances"],
                100.0 * st["per_pattern"][p]["contracts"] / N) for p in PATTERN_NAMES}


def threshold_counts(run):
    """Contracts whose total potential saving exceeds 1,000 / 5,000 / 10,000 gas."""
    cols = {"fixed": None, "once_off": "once_off", "once_on": "once_on",
            "recurring_off": "recurring_off", "recurring_on": "recurring_on"}
    tot = {k: {} for k in cols}
    for r in csv.DictReader(read(os.path.join(run, "estimates.csv"))):
        if r["pattern"] in INFORMATIONAL_PATTERNS:
            continue
        for k, col in cols.items():
            x = PATTERN_SAVINGS[r["pattern"]] if col is None else float(r[col])
            tot[k][r["file"]] = tot[k].get(r["file"], 0) + x
    return {k: {t: sum(1 for v in d.values() if v > t) for t in (1000, 5000, 10000)}
            for k, d in tot.items()}


# ------------------------------------------------------------------------------------ recall

def recall_table(oracle):
    rj = json.load(open(os.path.join(oracle, "recall.json")))
    sm = json.load(open(os.path.join(oracle, "summary.json")))
    rows = []
    for p in PATTERN_NAMES:
        r = rj[p]
        tp, fn, fp = r["tp"], r["fn"], r["fp"]
        safe = "%d/%d" % (r["safe_agree"], r["safe_n"]) if r.get("safe_n") else "--"
        cond = "%d/%d" % (r["conditional_agree"], r["conditional_n"]) \
            if r.get("conditional_n") else "--"
        rows.append([SHORT[p].replace("$^{\\dagger}$", ""), n(tp + fn), n(tp + fp),
                     pct_ci(tp, tp + fn), pct_ci(tp, tp + fp), safe, cond])
    return table("Recall and Precision of GasWise Against the Compiler-Based Oracle (%d Held-Out "
                 "Modern Contracts)" % sm["_files"], "tab:recall", "lrrrrrr",
                 ["Pattern", "Oracle\ninstances", "GasWise\nfindings", "Recall (\\%)\n[95\\% CI]",
                  "Precision (\\%)\n[95\\% CI]", "Safe\nconfirmed", "Conditional\nconfirmed"], rows,
                 "Precision: share of GasWise's findings that are oracle instances. Safe and "
                 "conditional confirmed: findings with that verdict that are oracle instances. "
                 "Wilson intervals.", wide=True)


# ------------------------------------------------------------------------------- calibration

def calibration_table(path, fork="CANCUN"):
    recs = [r for r in json.load(open(path))
            if not r.get("evm_target") or r["evm_target"].endswith("(default)")]
    # a compiler whose default EVM target is newer than `fork` (0.8.30 targets Prague) was
    # measured only on later forks: show it on the earliest fork it was measured on
    forks_of = {}
    order_f = ["BERLIN", "LONDON", "SHANGHAI", "CANCUN", "PRAGUE"]
    for r in recs:
        forks_of.setdefault(r["solc"], set()).add(r["fork"])
    use = {v: fork if fork in forks_of.get(v, ()) else
           min(forks_of.get(v, {fork}), key=order_f.index) for v in VERSIONS}
    cells, order = {}, []
    for r in recs:
        if r["fork"] != use.get(r["solc"]):
            continue
        key = (r["pattern"], r["scenario"])
        if key not in order:
            order.append(key)
        cells[(key, r["solc"], r["optimizer"])] = r["saving"]
    rows = []
    last = None
    rank = lambda sc: SCENARIO_ORDER.index(sc) if sc in SCENARIO_ORDER else 99  # noqa: E731
    for key in sorted(order, key=lambda k: (PATTERN_NAMES.index(k[0]), rank(k[1]), k[1])):
        p, sc = key
        vals = []
        for v in VERSIONS:
            a, b = cells.get((key, v, False)), cells.get((key, v, True))
            vals.append("--" if a is None else "%s / %s" % (n(a), n(b)))
        rows.append([SHORT[p].replace("$^{\\dagger}$", "") if p != last else "",
                     SCENARIO_SHORT.get(sc, sc).replace("->", "$\\rightarrow$")
                     .replace("<<", "$\\ll$").replace(">>", "$\\gg$").replace("_", "\\_")]
                    + vals)
        last = p
    notes = ("Measured with anvil (Foundry 1.5.1) on the %s hard fork, one transaction per call; gas "
             "use is net of refunds and of the EIP-3529 cap. Each cell: optimizer off / on (200 "
             "runs). Memory to calldata: per call with a one-word argument. Storage-slot packing and "
             "storage reset: per transaction. Post increment and bit shifting: per executed "
             "operation. Constructor: per deployment. Negative values: the rewrite costs gas. "
             "--: not expressible in that version. Version 0.8.30 targets Prague by default and is "
             "shown on Prague, where the EIP-7623 calldata floor absorbs most calldata savings." %
             fork.capitalize())
    return table("Measured Saving of Each Rewrite by Compiler Version, Optimizer Setting, and "
                 "Execution Context (Gas)", "tab:calibration", "ll" + "r" * len(VERSIONS),
                 ["Pattern", "Context"] + ["solc %s%s" % (v, "" if use[v] == fork else
                                                          " (%s)" % use[v].capitalize())
                                            for v in VERSIONS], rows, notes, wide=True)


# ----------------------------------------------------------------------------- tool benchmark

def share_pair(v, tot, i):
    """Share in percent of component i (0 one-time, 2 recurring), optimizer off / on."""
    return "%.1f / %.1f" % tuple(100 * v[i + k] / tot[i + k] if tot[i + k] else 0
                                 for k in (0, 1))


def vsum(vs):
    vs = list(vs)
    return [sum(v[i] for v in vs) for i in range(4)] if vs else [0.0] * 4


def pair(c, d=1):
    """'precision / recall' in percent of one tool on one pattern."""
    if not c["covered"]:
        return "n/a"
    return " / ".join("%.*f" % (d, 100 * c["tp"] / (c["tp"] + c[x])) if c["tp"] + c[x] else "--"
                      for x in ("fp", "fn"))


def tool_name(t):
    return t.replace("SAFE only", "safe only")


def benchmark_tables(exp5):
    b = json.load(open(os.path.join(exp5, "benchmark.json")))
    tools = [t for t in b["all"] if not t.startswith("_")]
    pots = b["all"].get("_potential_per_pattern", {})
    sh = vsum(pots[x] for x in SHARED if x in pots)
    rows = []
    for p in PATTERN_NAMES:
        g = b["all"]["GasWise"]["per_pattern"][p]
        rows.append([SHORT[p].replace("$^{\\dagger}$", ""), n(g["tp"] + g["fn"])] +
                    [pair(b["all"][t]["per_pattern"][p]) for t in tools])
    pr = table("Precision / Recall (\\%%) of Each Tool Against the Oracle on the Shared Benchmark "
               "(%d Contracts)" % b["all"]["GasWise"]["files"], "tab:benchmark-pr",
               "lr" + "r" * len(tools), ["Pattern", "Oracle lines"] + [tool_name(t) for t in tools],
               rows, "Scored per pattern and source line; packing per contract. n/a: the tool has no "
               "rule for the pattern. A contract that a tool fails to analyze counts as missed "
               "instances. The scores on the %d contracts that every tool analyzed are in the "
               "replication package." % b["common_files"], wide=True)
    tot = b["potential"]
    rows = []
    for t in tools:
        r = b["all"][t]
        cov = sum(1 for c in r["per_pattern"].values() if c["covered"])
        own = vsum(r["per_pattern"][x]["impact"] for x in SHARED)
        rows.append([tool_name(t), "%d of %d" % (cov, len(PATTERN_NAMES)),
                     "%d/%d" % (r["analysed"], r["files"]),
                     "%.2f / %.2f" % (r["mean_seconds"], r["median_seconds"])
                     if r["mean_seconds"] is not None else "--",
                     share_pair(r["impact"], tot, 0), share_pair(r["impact"], tot, 2),
                     share_pair(own, sh, 2), n(r["other_findings"])])
    eff = table("Coverage, Runtime, and Optimization Impact on the Shared Benchmark",
                "tab:benchmark-impact", "lrrrrrrr",
                ["Tool", "Patterns\ncovered", "Contracts\nanalyzed", "Runtime (s),\nmean / median",
                 "One-time\nimpact (\\%)", "Recurring\nimpact (\\%)",
                 "Recurring impact,\nshared patterns (\\%)", "Other gas\nfindings"], rows,
                "Impact: measured saving of the tool's correct findings as a share of the saving of all "
                "oracle instances, optimizer off / on. All instances together offer %s / %s gas once "
                "and %s / %s gas with every execution. Shared patterns: memory to calldata, post "
                "increment, and bit shifting (%s / %s gas), which another tool also covers. Other gas "
                "findings lie outside the six patterns and were not adjudicated." % (
                    tuple(n(x) for x in tot) + (n(sh[2]), n(sh[3]))), wide=True)
    return pr, eff


# ------------------------------------------------------------------------ estimate validation

def validation_table(runs):
    """runs: corpus -> exp7 output directory with summary.json (exp7_report.py)."""
    x = lambda v, f="%.2f": "--" if v is None else (f % v).replace("-", "$-$")   # noqa: E731
    rows = []
    for c, label, _ in CORPORA:
        if c not in runs:
            continue
        s = json.load(open(os.path.join(runs[c], "summary.json")))
        rows += [["\\multicolumn{10}{|l|}{\\emph{%s corpus (%s contracts)}}" % (
            label, n(s["contracts"].get("measured", 0)))], "---"]
        for p, d in s["patterns"].items():
            for o in ("off", "on"):
                r = d[o]
                if not r["transactions"]:
                    continue
                rows.append([
                    (SHORT[p] + (", deployment" if p == PATTERN_NAMES[-1] else ""))
                    if o == "off" else "", o, "%s / %s" % (n(r["contracts"]),
                                                          n(r["transactions"])),
                    n(r["measured"]), x(r["estimate_ratio"]), x(r["fixed_ratio"]),
                    x(100 * r["within10"], "%.0f"), x(100 * r["fixed_within10"], "%.0f"),
                    n(r["median_error"]), n(r["fixed_median_error"])])
        rows.append("---")
    if rows and rows[-1] == "---":
        rows.pop()
    return table("Estimated and Measured Savings on Real Contracts", "tab:validation",
                 "llrrrrrrrr", ["Pattern", "Opt.", "Contracts /\ntransactions",
                                "Measured\nsaving (gas)"] + ["Context-\naware", "Constant"] * 3,
                 rows,
                 "All rewrites of a pattern applied to a contract at once. Transactions: those that "
                 "execute at least one rewritten instance. Estimate / measured: ratio of the totals "
                 "(1.00 is exact). Within 10\\%: share of the transactions whose estimate lies within "
                 "10\\% of the measured saving. Median error: median absolute error per transaction.",
                 wide=True, spanner="\\multicolumn{4}{|c|}{} & "
                 "\\multicolumn{2}{c|}{\\textbf{Estimate / measured}} & "
                 "\\multicolumn{2}{c|}{\\textbf{Within 10\\% (\\%)}} & "
                 "\\multicolumn{2}{c|}{\\textbf{Median error (gas)}}")


def gassaver_table(exp6):
    s = json.load(open(os.path.join(exp6, "summary.json")))
    rc = s["recompile_check"]

    def g(o, a, oc):
        return rc.get("%s: %s, %s" % (o, a, oc), 0)

    rows = []
    for o, label in (("also reported by GasSaver", "GasSaver and GasWise"),
                     ("GasWise only", "GasWise only")):
        nc = sum(v for k, v in rc.items() if k.startswith(o + ":") and
                 ("standalone" in k or "pragma" in k or "rewritable" in k))
        rows.append([label, n(g(o, "safe", "compiles")), n(g(o, "safe", "fails")),
                     n(g(o, "conditional", "compiles")), n(g(o, "conditional", "fails")), n(nc)])
    return table("Memory-to-Calldata Candidates on the PeCatch Benchmark: Does the Rewrite Compile?",
                 "tab:gassaver", "lrrrrr",
                 ["Reported by", "Safe,\ncompiles", "Safe,\nfails", "Conditional,\ncompiles",
                  "Conditional,\nfails", "Not\nchecked"], rows,
                 "Nine open-source projects, %d source files without tests and mocks. Safe and "
                 "conditional: GasWise's verdict. Each candidate was changed to calldata on its own and "
                 "the project file recompiled. Not checked: the file itself does not compile outside "
                 "its project." % s["files_analysed"])


def bytecode_table(path):
    """Bytecode sizes of the paper's example pairs (exp3b_bytecode_size.py)."""
    recs = json.load(open(path))
    rows = []
    for o in (False, True):
        for r in recs:
            if r["optimizer"] != o:
                continue
            cells = [n(r["creation_before"]), n(r["creation_after"]),
                     n(r["creation_after"] - r["creation_before"]), n(r["runtime_before"]),
                     n(r["runtime_after"]), n(r["runtime_after"] - r["runtime_before"])]
            name = r["transformation"].replace("->", "$\\rightarrow$").replace(
                "<<", "$\\ll$").replace(">>", "$\\gg$").replace("*", "$\\ast$")
            rows.append([str(r["pattern"]), name, "on" if o else "off"] + cells)
        rows.append("---")
    rows.pop()
    return table("Creation and Runtime Bytecode Sizes Before and After Each Rewrite (Bytes, "
                 "\\texttt{solc} %s)" % recs[0]["solc"], "tab:bytecode_usage", "clcrrrrrr",
                 ["Pattern", "Rewrite", "Opt."] + ["Before", "After", "$\\Delta$"] * 2, rows,
                 "The pairs are the examples of Figs.~\\ref{fig:p1}--\\ref{fig:p6}, compiled without "
                 "the metadata trailer.", wide=True,
                 spanner="\\multicolumn{3}{|c|}{} & \\multicolumn{3}{c|}{\\textbf{Creation code}} & "
                 "\\multicolumn{3}{c|}{\\textbf{Runtime code}}")


def compiler_table(path):
    """Compiler version, optimizer and bytecode size (exp3_compiler_study.py)."""
    d = json.load(open(path))
    rows = [["solc " + k.split()[0], k.split()[1], n(v[0], 1), n(v[1], 1)]
            for k, v in d["mean"].items()]
    return table("Effect of Compiler Version and Optimizer on Emitted Bytecode (%d Contracts)" %
                 d["measured"], "tab:compiler", "lcrr",
                 ["Compiler", "Optimizer", "Mean creation\nbytecode (B)",
                  "Mean runtime\nbytecode (B)"], rows,
                 "Contracts of the shared benchmark whose pragma admits both versions. Sizes are "
                 "summed over the contracts of a file. Optimizer on: 200 runs.")


def scalability_table(path):
    """Runtime and memory use by corpus size (exp4_scalability.py)."""
    rows = [[n(r["contracts"]), n(r["seconds"], 2), n(r["ms_per_contract"], 1),
             n(r["peak_rss_mb"], 1)] for r in json.load(open(path))]
    return table("Runtime Scalability of GasWise", "tab:scalability", "rrrr",
                 ["Contracts", "Total\nruntime (s)", "Average per\ncontract (ms)",
                  "Peak RSS\n(MB)"], rows)


COLORS = ("%% needs pgfplots (compat=1.18) and the colors\n"
          "%% \\definecolor{corpusHistorical}{RGB}{49,105,163}\n"
          "%% \\definecolor{corpusModern}{RGB}{224,135,57}\n")


def scalability_figure(path):
    """Total runtime against corpus size, in the style of the other figures (pgfplots)."""
    d = json.load(open(path))
    pts = " ".join("(%d, %.1f)" % (r["contracts"], r["seconds"]) for r in d)
    last = d[-1]
    top = int(last["seconds"] * 1.1 / 100 + 1) * 100
    return (COLORS + "\\begin{figure}[t]\n\\centering\n\\begin{tikzpicture}\n\\begin{axis}[\n"
            "    width=\\columnwidth, height=5.6cm, xmin=0, ymin=0, xmax=2600, ymax=%d,\n"
            "    xlabel={Number of contracts analyzed}, ylabel={Total runtime (s)},\n"
            "    label style={font=\\footnotesize}, tick label style={font=\\footnotesize},\n"
            "    %s, /pgfplots/.cd, scaled ticks=false,\n"
            "    ymajorgrids=true, major grid style={gray!25},\n"
            "    axis x line*=bottom, axis y line*=left, axis line style={gray!55},\n"
            "    tick style={gray!55},\n"
            "    legend style={at={(0.03,0.97)}, anchor=north west, font=\\footnotesize,\n"
            "                  draw=none}, legend cell align=left]\n"
            "\\addplot[gray, dashed] coordinates {(0, 0) (%d, %.1f)};\n"
            "\\addlegendentry{Perfectly linear reference}\n"
            "\\addplot[corpusHistorical, thick, mark=*, mark size=1.6pt] coordinates {%s};\n"
            "\\addlegendentry{Measured}\n\\end{axis}\n\\end{tikzpicture}\n"
            "\\caption{Total analysis runtime against corpus size, with a perfectly linear "
            "reference through the origin and the full-corpus point.}\n"
            "\\label{fig:scalability}\n\\end{figure}\n" % (
                top, TEXT_DIGITS, last["contracts"], last["seconds"], pts))


def historical_tools_table(path):
    """Coverage and runtime on 100 legacy contracts (exp5b_historical_tools.py)."""
    d = json.load(open(path))
    sec = lambda x: "--" if x is None else "%.2f" % x                        # noqa: E731
    rows = [[t, "%d/%d" % (r["analysed"], r["contracts"]),
             "%s / %s" % (sec(r["mean_seconds"]), sec(r["median_seconds"])) if r["analysed"]
             else "--", n(r["findings_six_patterns"]) if r["analysed"] else "--",
             n(r["other_gas_findings"]) if r["analysed"] else "--"] for t, r in d.items()]
    return table("Coverage and Runtime of the Four Tools on 100 Historical Contracts",
                 "tab:measured_comparison", "lrrrr",
                 ["Tool", "Contracts\nanalyzed", "Runtime (s),\nmean / median",
                  "Findings,\nsix patterns", "Other gas\nfindings"], rows,
                 "One analysis at a time, limit of 60 s per contract and tool. The findings were not "
                 "adjudicated.")


FIG_LABEL = {
    "non_payable_constructor": "Non-Payable Constructor",
    "inefficient_memory_usage": "Memory to Calldata",
    "post_increment": "Post Increment",
    "potential_bitshift_optimization": "Bit Shifting",
    "gas_refund": "Storage Reset",
    "inefficient_storage_slots": "Storage Slot Packing",
}


TEXT_DIGITS = "/pgf/number format/.cd, assume math mode=true, fixed, 1000 sep={,}"


def bar_panel(series, key, order, xlabel, caption, label, pct=False):
    """Half-width panel: horizontal bars, one pair (historical, modern) per pattern. `series` maps
    corpus name -> {pattern: (instances, contracts_pct)}; key 0 = instances, 1 = percent."""
    top = max(series[c][p][key] for c in series for p in order)
    style = {"historical": ("corpusHistorical", "Historical ($N=2{,}503$)"),
             "modern": ("corpusModern", "Modern ($N=2{,}831$)")}
    digits = TEXT_DIGITS + (", fixed zerofill, precision=1" if pct else "")
    plots = "\n".join(
        "\\addplot[fill=%s, draw=none] coordinates {%s};\n\\addlegendentry{%s}" % (
            style[c][0], " ".join(("(%.1f,%s)" if pct else "(%d,%s)") %
                                  (series[c][p][key], FIG_LABEL[p]) for p in order), style[c][1])
        for c in ("modern", "historical") if c in series)       # the first one is drawn lowest
    return ("\\begin{minipage}[t]{0.485\\textwidth}\n\\centering\n\\begin{tikzpicture}\n"
            "\\begin{axis}[\n"
            "    xbar=1pt, bar width=6pt, scale only axis, width=5.25cm, height=5.3cm,\n"
            "    xmin=0, xmax=%d, enlarge y limits=0.1, ytick=data,\n"
            "    symbolic y coords={%s},\n"
            "    xlabel={%s}, label style={font=\\footnotesize},\n"
            "    tick label style={font=\\footnotesize}, scaled ticks=false,\n"
            "    xticklabel style={%s},\n"
            "    xmajorgrids=true, major grid style={gray!25}, axis on top=false,\n"
            "    axis x line*=bottom, axis y line*=left, axis line style={gray!55},\n"
            "    tick style={gray!55}, ytick style={draw=none},\n"
            "    legend style={at={(0.5,1.03)}, anchor=south, legend columns=2, draw=none,\n"
            "        font=\\footnotesize, /tikz/every even column/.append style={column sep=8pt}},\n"
            "    reverse legend, legend image code/.code={\\fill[#1] (0cm,-0.09cm) rectangle (0.3cm,0.11cm);},\n"
            "    nodes near coords, every node near coord/.append style={\n"
            "        font=\\fontsize{6.2}{7}\\selectfont,\n"
            "        inner sep=1.5pt, color=black!75, %s},\n"
            "]\n%s\n\\end{axis}\n\\end{tikzpicture}\n\\caption{%s}\n\\label{%s}\n"
            "\\end{minipage}" % (
                100 if pct else int(top * 1.14 / 500 + 1) * 500,
                ",".join(FIG_LABEL[p] for p in reversed(order)), xlabel, TEXT_DIGITS, digits, plots, caption,
                label))


def corpora_figure(series):
    """Occurrences and prevalence side by side, with the patterns in the same order."""
    order = sorted(PATTERN_NAMES, key=lambda p: -series.get("historical", series["modern"])[p][0])
    return (COLORS + "\\begin{figure*}[t]\n%s\\hfill\n%s\n\\end{figure*}\n" % (
        bar_panel(series, 0, order, "Reported occurrences",
                  "Reported occurrences of the six patterns in both corpora. Rejected candidates "
                  "are excluded, and storage resets are reported for information only.",
                  "fig:gas_cases"),
        bar_panel(series, 1, order, "Contracts affected (\\%)",
                  "Percentage of contracts with at least one reported occurrence of each pattern.",
                  "fig:corpora", pct=True)))


def fmt_pct(x, d=1):
    return ("%%.%df" % d) % (100 * x) + "\\%"


def contracts_with(run, keep):
    """Contracts with at least one non-informational instance for which keep(row) holds."""
    return len({r["file"] for r in csv.DictReader(read(os.path.join(run, "detections.csv")))
                if r["pattern"] not in INFORMATIONAL_PATTERNS and keep(r)})


def rng(vals, sep="--"):
    """'lo--hi' of a list of numbers; negative ends are set in math mode."""
    f = lambda x: "$-%s$" % n(-x) if round(x) < 0 else n(abs(x))             # noqa: E731
    lo, hi = min(vals), max(vals)
    if round(lo) < 0:
        return "%s to %s" % (f(lo), f(hi))
    return f(lo) if round(lo) == round(hi) else "%s%s%s" % (f(lo), sep, f(hi))


def corpus_numbers(v, run, k):
    """Counts, medians, totals and shares of one corpus; placeholder prefix k (H or M)."""
    st, es = load_run(run)
    N, pot = st["contracts"], es["_totals"]["potential"]
    v[k + "_N"] = n(N)
    v[k + "_CLEAN"] = n(st["clean_parse"])
    v[k + "_ANY"], v[k + "_ANY_PCT"] = n(st["with_pattern"]), fmt_pct(st["with_pattern"] / N, 2)
    v[k + "_INST"] = n(st["instances"])
    a, b = contracts_with(run, lambda r: True), contracts_with(
        run, lambda r: r["applicability"] == "safe")
    v[k + "_ACT"], v[k + "_ACT_PCT"] = n(a), fmt_pct(a / N)
    v[k + "_ACTSAFE"], v[k + "_ACTSAFE_PCT"] = n(b), fmt_pct(b / N)
    for i, p in enumerate(PATTERN_NAMES, 1):
        s, e, q = st["per_pattern"][p], es.get(p) or {}, "%s_P%d" % (k, i)
        v[q + "_CON"], v[q + "_PCT"] = n(s["contracts"]), fmt_pct(s["contracts"] / N)
        v[q + "_INST"], v[q + "_COND"] = n(s["instances"]), n(s["conditional"])
        v[q + "_SAFE"] = n(s["instances"] - s["conditional"])
        v[q + "_REJ"] = n(s["rejected"])
        for part, tag in (("once", "ONCE"), ("recurring", "REC")):
            for o in ("off", "on"):
                key, tot = "%s_%s" % (part, o), pot["%s_%s" % (part, o)]
                x = e.get("%s_sum_%s" % (part, o), 0)
                if p in INFORMATIONAL_PATTERNS:
                    continue
                v["%s_%s_%s" % (q, tag, o.upper())] = mgas(x)
                v["%s_%s_%s_SHARE" % (q, tag, o.upper())] = fmt_pct(x / tot if tot else 0)
                v["%s_%s_%s_MED" % (q, tag, o.upper())] = n(e.get("%s_median_%s" % (part, o)))
        if p not in INFORMATIONAL_PATTERNS:
            v[q + "_FIXED_SHARE"] = fmt_pct(PATTERN_SAVINGS[p] * s["instances"] / pot["fixed"])
    v[k + "_FIXED"] = mgas(pot["fixed"])
    for o in ("off", "on"):
        for part, tag in (("once", "ONCE"), ("recurring", "REC")):
            v["%s_%s_%s" % (k, tag, o.upper())] = mgas(pot["%s_%s" % (part, o)])
        # executions of every finding after which the recurring saving exceeds the one-time one
        v["%s_BREAK_%s" % (k, o.upper())] = n(
            math.floor(pot["once_%s" % o] / pot["recurring_%s" % o]) + 1)
    for name, d in threshold_counts(run).items():
        name = name.upper().replace("RECURRING", "REC")
        v["%s_OVER5K_%s" % (k, name)] = fmt_pct(d[5000] / N)
        v["%s_OVER1K_%s" % (k, name)] = fmt_pct(d[1000] / N)
    # instances whose estimate is positive / a cost of more than 10 gas
    sign = {}
    for r in csv.DictReader(read(os.path.join(run, "estimates.csv"))):
        i = PATTERN_NAMES.index(r["pattern"]) + 1
        for part, tag in (("once", "ONCE"), ("recurring", "REC")):
            for o in ("off", "on"):
                x = float(r["%s_%s" % (part, o)])
                q = "%s_P%d_%s_%s" % (k, i, tag, o.upper())
                sign[q + "_POS"] = sign.get(q + "_POS", 0) + (x > 0)
                sign[q + "_COST"] = sign.get(q + "_COST", 0) + (x < -10)
    v.update({q: n(x) for q, x in sign.items()})


def calibration_numbers(v, path):
    """Ranges of the measured savings on Cancun (0.8.30 on Prague is excluded)."""
    recs = json.load(open(path))
    v["CAL_N"] = n(len(recs))
    use = [r for r in recs if r["fork"] == "CANCUN" and
           (not r.get("evm_target") or r["evm_target"].endswith("(default)"))]

    def sel(p, sc, o, vs=None, field="saving"):
        return [r[field] for r in use if r["pattern"] == p and r["optimizer"] == o and
                sc(r["scenario"]) and (vs is None or r["solc"] in vs)]
    p1, p2, p3, p4, p5, p6 = PATTERN_NAMES
    dep = lambda sc: sc in ("standalone", "derived contract made payable")   # noqa: E731
    v["CAL_P1"] = rng(sel(p1, dep, False) + sel(p1, dep, True))
    base = lambda sc: sc.startswith("only base")                             # noqa: E731
    v["CAL_P1_BASE"] = rng(sel(p1, base, False) + sel(p1, base, True))
    anyp = lambda sc: True                                                   # noqa: E731
    per_word = [r.get("per_word", 0) for r in use if r["pattern"] == p2]
    v["CAL_P2_OFF"], v["CAL_P2_ON"] = rng(sel(p2, anyp, False)), rng(sel(p2, anyp, True))
    v["CAL_P2_WORD"] = rng(per_word)
    twice = [r["per_word"] for r in use if r["pattern"] == p2 and
             r["scenario"].startswith("address[]") and r["scenario"].endswith("twice")]
    v["CAL_P2_ADDR2_COST"] = rng([-x for x in twice])
    st = lambda x: x.startswith("bytes") and x.endswith("storage")           # noqa: E731
    v["CAL_P2_STORED"] = rng(sel(p2, st, False) + sel(p2, st, True))
    old, new = ("0.4.26", "0.5.17", "0.6.12", "0.7.6"), ("0.8.20", "0.8.26")
    is_ = lambda *names: (lambda sc: sc in names)                            # noqa: E731
    v["CAL_P3_LOCAL_OFF"] = rng(sel(p3, is_("local loop counter"), False))
    v["CAL_P3_STOR_OFF"] = rng(sel(p3, is_("storage loop counter"), False))
    v["CAL_P3_STOR_ON_NEW"] = rng(sel(p3, is_("storage loop counter"), True, new))
    v["CAL_P3_STMT_ON_NEW"] = rng(sel(p3, is_("local counter, separate statement"), True, new))
    wrap = lambda sc: sc.endswith("unchecked/wrapping")                      # noqa: E731
    call = lambda sc: sc.endswith("computed by a call")                      # noqa: E731
    later = ("0.5.17",) + old[2:] + new
    v["CAL_P4_WRAP"] = rng([x for o in (False, True) for f in (wrap, call)
                            for x in sel(p4, f, o, later)])
    v["CAL_P4_OLD_COST"] = rng([-x for x in sel(p4, wrap, False, ("0.4.26",))])
    v["CAL_P4_OLD_COST_CALL"] = rng([-x for x in sel(p4, call, True, ("0.4.26",))])
    for tag, sc in (("MUL", "x*2 -> x<<1, checked"), ("DIV", "x/2 -> x>>1, checked")):
        for o in (False, True):
            v["CAL_P4_%s_CHK_%s" % (tag, "ON" if o else "OFF")] = rng(sel(p4, is_(sc), o))
    for tag, sc in (("BOTH", "initialise both co-located variables (zero->nonzero)"),
                    ("FIRST", "first write of one variable, neighbour already set "
                              "(zero->nonzero)"),
                    ("UPDATE", "update both (nonzero->nonzero)"), ("READ", "read both"),
                    ("ONE", "update one variable only")):
        v["CAL_P6_" + tag] = rng(sel(p6, is_(sc), False) + sel(p6, is_(sc), True))
    one = is_("update one variable only")
    v["CAL_P6_ONE_MAX"] = n(max(sel(p6, one, False) + sel(p6, one, True)))
    clear = is_("clear one variable, neighbour stays set (nonzero->zero)")
    v["CAL_P6_CLEAR_COST"] = rng([-x for x in sel(p6, clear, False) + sel(p6, clear, True)])
    for tag, sc in (("WARM", "clear a nonzero slot that is already read in the transaction "
                             "(warm)"),
                    ("COLD", "clear a nonzero slot that is not otherwise accessed (cold)")):
        v["CAL_P5_" + tag] = rng(sel(p5, is_(sc), False) + sel(p5, is_(sc), True))
        v["CAL_P5_%s_COST" % tag] = rng([-x for x in sel(p5, is_(sc), False) +
                                         sel(p5, is_(sc), True)])
    # deployed bytes per access to a packed variable that does not start its slot
    size = json.load(open(os.path.join(os.path.dirname(path), "code_size.json")))
    v["CAL_SIZE_N"] = n(2 * len(size))              # each record compares two contracts
    for tag, r, w in (("READ", 1, 0), ("WRITE", 0, 1)):
        for age, pick in (("OLD", lambda x: x == "0.4.26"), ("NEW", lambda x: x != "0.4.26")):
            v["CAL_SIZE_%s_%s" % (age, tag)] = rng([
                x["bytes_added"] for x in size if x["optimizer"] and x["reads"] == r and
                x["writes"] == w and pick(x["solc"])])


def validation_numbers(v, run, k):
    s = json.load(open(os.path.join(run, "summary.json")))
    two = lambda x: "--" if x is None else ("%.2f" % x).replace("-", "$-$")  # noqa: E731
    v[k + "V_FILES"], v[k + "V_CON"] = n(s["files"]), n(s["contracts"].get("measured", 0))
    v[k + "V_NOTCOMP"] = n(s["skipped"].get("does not compile", 0))
    for i, p in enumerate(PATTERN_NAMES, 1):
        d = s["patterns"].get(p)
        if not d:
            continue
        for o in ("off", "on"):
            r, q = d[o], "%sV_P%d_%s" % (k, i, o.upper())
            v[q + "_CON"], v[q + "_TX"] = n(r["contracts"]), n(r["transactions"])
            v[q + "_EST"], v[q + "_FIX"] = two(r["estimate_ratio"]), two(r["fixed_ratio"])
            if r["fixed_ratio"] is not None:
                v[q + "_FIX_PCT"] = "%.0f\\%%" % (100 * r["fixed_ratio"])
            if r["transactions"]:
                v[q + "_W10"] = "%.0f\\%%" % (100 * r["within10"])
                v[q + "_FW10"] = "%.0f\\%%" % (100 * r["fixed_within10"])
                v[q + "_MED"], v[q + "_FMED"] = n(r["median_error"]), n(r["fixed_median_error"])
                v[q + "_SUM"], v[q + "_MEAS"] = n(r["estimate"]), n(r["measured"])
                w = r["largest_error"]                 # the transaction with the largest error
                v[q + "_WEXEC"] = n(w["executions"])
                v[q + "_WEST"], v[q + "_WMEAS"] = n(w["estimate"]), n(w["measured"])
                v[q + "_REST"] = two(r["estimate_ratio_without_largest_error"])
    for o, c in s["constructor_parts"].items():     # shares of the measured constructor saving
        for part, tag in (("check", "CHECK"), ("deployed_code", "CODE"), ("other", "OTHER")):
            v["%sV_P1_%s_%s" % (k, o.upper(), tag)] = "%.0f\\%%" % (
                100 * c[part] / c["measured"] if c["measured"] else 0)
        v["%sV_P1_%s_ABOVE" % (k, o.upper())] = n(c["more_than_100_above_estimate"])
        v["%sV_P1_%s_BELOW" % (k, o.upper())] = n(c["more_than_10_below_estimate"])
        v["%sV_P1_%s_NEG" % (k, o.upper())] = n(c["costs_gas"])
        v["%sV_P1_%s_N" % (k, o.upper())] = n(c["contracts"])
        v["%sV_P1_%s_WORST" % (k, o.upper())] = n(max(0, -c["min"]))
    # smallest and largest ratio of the totals over the patterns with at least 10 transactions
    for o in ("off", "on"):
        rs = [d[o] for d in s["patterns"].values() if d[o]["transactions"] >= 10]
        for key, tag in (("estimate_ratio", "EST"), ("fixed_ratio", "FIX")):
            xs = [r[key] for r in rs if r[key] is not None]
            for f, end in ((min, "MIN"), (max, "MAX")):
                v["%sV_%s_%s_%s" % (k, tag, o.upper(), end)] = two(f(xs))
            if o == "on":                             # the same without post increment
                xs = [d[o][key] for p, d in s["patterns"].items() if p != "post_increment" and
                      d[o]["transactions"] >= 10 and d[o][key] is not None]
                v["%sV_%s_ON4_MIN" % (k, tag)] = two(min(xs))
                v["%sV_%s_ON4_MAX" % (k, tag)] = two(max(xs))
    pk = s["patterns"][PATTERN_NAMES[-1]]
    v[k + "V_PACK_STORAGE_ON"] = two(pk["on"]["storage_only_ratio"])
    size = pk["on"]["code_bytes_added"] or {}
    v[k + "V_PACK_BYTES_ON"] = n(size.get("median"))
    f, r = pk["off"]["first_write"], pk["off"]["recurring"]
    v[k + "V_FIRST_EXP"], v[k + "V_FIRST_OBS"] = n(f["expected"]), n(f["observed"])
    v[k + "V_FIRST_UNEXP"] = n(f["unexpected"])
    v[k + "V_REC_EXP"], v[k + "V_REC_OBS"] = n(r["expected"]), n(r["observed"])
    for i, p in enumerate(PATTERN_NAMES, 1):
        d = s["deployment_side_effect"].get(p)
        if d:
            for o in ("off", "on"):
                q = "%sV_P%d_DEP_%s" % (k, i, o.upper())
                v[q], v[q + "_N"] = rng([d[o]["median"]]), n(d[o]["contracts"])
                v[q + "_NEG"], v[q + "_WORST"] = n(d[o]["costs_gas"]), n(max(0, -d[o]["min"]))
    for verdict in ("safe", "conditional"):
        b = s["behaviour"].get(verdict, {})
        v["%sV_BEH_%s" % (k, verdict.upper())] = n(sum(b.values()))
        v["%sV_BEH_%s_DIFF" % (k, verdict.upper())] = n(b.get("different", 0))
        v["%sV_BEH_%s_RUN" % (k, verdict.upper())] = n(
            s["behaviour_rewrite_executed"].get(verdict, 0))
    # transactions left out because they read values that differ between the two contracts
    v[k + "V_EXCL"] = n(sum(x["transactions"] for x in s["excluded"].values()))
    v[k + "V_EXCL_CON"] = n(len({c for x in s["excluded"].values() for c in x["contracts"]}))


def validation_comparison(v, runs):
    """Context-aware estimates against constants, over every pattern, corpus and optimizer
    setting with measured transactions."""
    two = lambda x: ("%.2f" % x).replace("-", "$-$")                         # noqa: E731
    cells = {}
    for k, run in runs.items():
        for p, d in json.load(open(os.path.join(run, "summary.json")))["patterns"].items():
            cells.update({(k, p, o): d[o] for o in ("off", "on") if d[o]["transactions"]})
    err = {c: (abs(r["estimate"] - r["measured"]), abs(r["fixed"] - r["measured"]))
           for c, r in cells.items()}
    closer = [c for c, (e, f) in err.items() if e < f]
    rest = [c for c in cells if c not in closer]
    v["V_CELLS"], v["V_CLOSER"], v["V_REST"] = n(len(cells)), n(len(closer)), n(len(rest))
    # where the constants are closer: by how much, relative to the measured saving
    v["V_REST_GAP"] = "%.1f\\%%" % max(
        [100 * (err[c][0] - err[c][1]) / abs(cells[c]["measured"]) for c in rest] or [0])
    off = [r["estimate_ratio"] for (_, _, o), r in cells.items() if o == "off"]
    v["V_OFF_MIN"], v["V_OFF_MAX"] = two(min(off)), two(max(off))
    # effect of the single transaction with the largest error on the ratio of the totals
    shift = {c: abs(r["estimate_ratio"] - r["estimate_ratio_without_largest_error"])
             for c, r in cells.items() if r["estimate_ratio_without_largest_error"] is not None}
    shift.pop(("M", "post_increment", "on"))                  # discussed separately in the text
    v["V_MAX_SHIFT"] = two(max(shift.values()))


def benchmark_numbers(v, exp5):
    b = json.load(open(os.path.join(exp5, "benchmark.json")))
    tot, pots = b["potential"], b["all"]["_potential_per_pattern"]
    sh = vsum(pots[x] for x in SHARED if x in pots)
    tags = {"GasWise": "GW", "GasWise (SAFE only)": "GWS", "Slither": "SL", "solhint": "SH",
            "4naly3er": "AN"}
    best = {}
    for t, tag in tags.items():
        r = b["all"][t]
        own = vsum(r["per_pattern"][x]["impact"] for x in SHARED)
        for i, part in ((0, "ONCE"), (2, "REC")):
            for j, o in ((0, "OFF"), (1, "ON")):
                x = r["impact"][i + j] / tot[i + j]
                v["B_%s_%s_%s" % (tag, part, o)] = fmt_pct(x)
                if not tag.startswith("GW"):
                    best[(part, o)] = max(best.get((part, o), 0), x)
        for j, o in ((0, "OFF"), (1, "ON")):
            v["B_%s_SHARED_%s" % (tag, o)] = fmt_pct(own[2 + j] / sh[2 + j])
        if r["mean_seconds"] is not None:
            v["B_%s_TIME" % tag] = "%.2f" % r["mean_seconds"]
        v["B_%s_DONE" % tag], v["B_FILES"] = n(r["analysed"]), n(r["files"])
        for i, p in enumerate(PATTERN_NAMES, 1):
            c = r["per_pattern"][p]
            if c["covered"] and c["tp"] + c["fp"] and c["tp"] + c["fn"]:
                v["B_%s_P%d_PREC" % (tag, i)] = fmt_pct(c["tp"] / (c["tp"] + c["fp"]))
                v["B_%s_P%d_REC" % (tag, i)] = fmt_pct(c["tp"] / (c["tp"] + c["fn"]))
    for (part, o), x in best.items():
        v["B_BEST_%s_%s" % (part, o)] = fmt_pct(x)
    # false positives of the other tools by category (exp5_fp_categories.py)
    fp = json.load(open(os.path.join(exp5, "fp_categories.json")))
    for tool, tag in (("solhint", "SH"), ("4naly3er", "AN")):
        for i, p in ((2, SHARED[0]), (3, SHARED[1]), (4, SHARED[2])):
            c = fp.get("%s: %s" % (tool, p), {})
            q = "FP_%s_P%d" % (tag, i)
            v[q] = n(sum(c.values()))
            for key, name in (("value used", "USED"), ("no body", "NOBODY"),
                              ("does not compile", "NOCOMP")):
                v["%s_%s" % (q, name)] = n(c.get(key, 0))
        mine = [c for k, c in fp.items() if k.startswith(tool + ":")]
        v["FP_%s_COMMENT" % tag] = n(sum(c.get("comment or string", 0) for c in mine))
        v["FP_%s_LINE" % tag] = n(sum(c.get("line attribution", 0) for c in mine))


def failing_conditional(oracle, run):
    """Conditional calldata findings that do not compile after the rewrite, and those among them
    whose stated reason includes that the public function is also called internally."""
    p2 = "inefficient_memory_usage"
    fail = {(os.path.basename(r["file"]), r["key"]) for r in
            csv.DictReader(read(os.path.join(oracle, "comparison.csv")))
            if r["pattern"] == p2 and int(r["fp"] or 0)}
    inner = {(os.path.basename(d["file"]), d["line"]) for d in
             csv.DictReader(read(os.path.join(run, "detections.csv")))
             if d["pattern"] == p2 and "also called internally" in d["reason"]}
    return len(fail), len(fail & inner)


def paper_numbers(a):
    """Every number the replacement text cites, keyed by its @@PLACEHOLDER@@ name."""
    v = {}
    for run, k in ((a.historical, "H"), (a.modern, "M")):
        if run:
            corpus_numbers(v, run, k)
    # applicability counts on the modern corpus (Table tab:applicability)
    for i in range(1, len(PATTERN_NAMES) + 1):
        v["APP_P%d" % i] = "%s / %s / %s" % tuple(v["M_P%d_%s" % (i, x)]
                                                  for x in ("SAFE", "COND", "REJ"))
    calibration_numbers(v, a.calibration)
    for run, k in ((a.validation_historical, "H"), (a.validation_modern, "M")):
        if run:
            validation_numbers(v, run, k)
    if a.validation_historical and a.validation_modern:         # both samples together
        num = lambda key: sum(int(v[k + key].replace(",", "")) for k in "HM")  # noqa: E731
        for key in ("V_CON", "V_BEH_SAFE", "V_BEH_SAFE_DIFF", "V_BEH_SAFE_RUN",
                    "V_BEH_CONDITIONAL", "V_BEH_CONDITIONAL_DIFF", "V_BEH_CONDITIONAL_RUN",
                    "V_EXCL"):
            v["ALL" + key] = n(num(key))
        v["ALLV_BEH"] = n(num("V_BEH_SAFE") + num("V_BEH_CONDITIONAL"))
        v["ALLV_BEH_REST"] = n(num("V_BEH_SAFE") + num("V_BEH_CONDITIONAL") -
                               num("V_BEH_SAFE_RUN") - num("V_BEH_CONDITIONAL_RUN"))
        for key in ("FIRST_EXP", "FIRST_OBS", "REC_EXP", "REC_OBS"):
            v["V_" + key] = n(num("V_" + key))
        validation_comparison(v, {"H": a.validation_historical, "M": a.validation_modern})
    # recall (held-out) and calldata verdicts (held-out + development)
    if a.oracle:
        rj = json.load(open(os.path.join(a.oracle, "recall.json")))
        sj = json.load(open(os.path.join(a.oracle, "summary.json")))
        rec = {p: rj[p]["tp"] / (rj[p]["tp"] + rj[p]["fn"]) for p in PATTERN_NAMES}
        v["RECALL_MIN"] = "%.1f" % (100 * min(rec.values()))
        v["HO_SKIPPED"] = n(sj["_skipped"])
        v["HO_P4_RECALL"] = fmt_pct(rec["potential_bitshift_optimization"])
        v["HO_P5_RECALL"] = fmt_pct(rec["gas_refund"])
        v["HO_P4_MISS"] = n(rj["potential_bitshift_optimization"]["fn"])
        c = rj["inefficient_memory_usage"]
        v["HO_SAFE_P2"] = "%d/%d" % (c["safe_agree"], c["safe_n"])
        v["HO_COND_P2"] = "%d/%d" % (c["conditional_agree"], c["conditional_n"])
        fail, inner = failing_conditional(a.oracle, a.modern)
        assert fail == c["conditional_n"] - c["conditional_agree"], "reasons not matched"
        v["HO_COND_FAIL"], v["HO_COND_FAIL_INT"] = n(fail), n(inner)
        v["HO_SAFE_N"] = n(c["safe_n"])
        k, m = c["safe_agree"], c["safe_n"]
        if a.oracle_dev:
            d = json.load(open(os.path.join(a.oracle_dev, "recall.json")))["inefficient_memory_usage"]
            v["DEV_SAFE_P2"] = "%d/%d" % (d["safe_agree"], d["safe_n"])
            v["DEV_COND_P2"] = "%d/%d" % (d["conditional_agree"], d["conditional_n"])
            k, m = k + d["safe_agree"], m + d["safe_n"]
        lo, hi = wilson(k, m)
        v["SAFE_CALLDATA"], v["SAFE_CALLDATA_N"] = "%d of %d" % (k, m), n(m)
        v["SAFE_CALLDATA_CI"] = "%d/%d = %.0f\\%% (95\\%% CI [%.1f\\%%, %.1f\\%%])" % (
            k, m, 100 * k / m, 100 * lo, 100 * hi)
    if a.benchmark:
        benchmark_numbers(v, a.benchmark)
    if a.adjudicated:
        d = json.load(open(a.adjudicated))["total"]
        kept = d.get("safe", 0) + d.get("conditional", 0)
        lo, _ = wilson(kept, kept)
        v["ADJ_N"], v["ADJ_KEPT"] = n(sum(d.values())), n(kept)
        v["ADJ_REJ"], v["ADJ_KEPT_LO"] = n(d.get("rejected", 0)), "%.1f\\%%" % (100 * lo)
    if a.bytecode:
        for r in json.load(open(a.bytecode)):
            k = "BC_P%d_%s" % (r["pattern"], "ON" if r["optimizer"] else "OFF")
            v[k + "_CRE"] = n(abs(r["creation_after"] - r["creation_before"]))
            v[k + "_RUN"] = n(abs(r["runtime_after"] - r["runtime_before"]))
    if a.compiler:
        d = json.load(open(a.compiler))
        v["CS_N"], v["CS_FILES"] = n(d["measured"]), n(d["files"])
        for k, key in (("CS_VER_OFF", "version_effect_off"), ("CS_VER_ON", "version_effect_on"),
                       ("CS_OPT", "optimizer_effect_0.8.20")):
            v[k] = fmt_pct(-d[key])                       # reductions, as positive numbers
    if a.scalability:
        d = json.load(open(a.scalability))
        ms, rss = [r["ms_per_contract"] for r in d], [r["peak_rss_mb"] for r in d]
        v["SC_FACTOR"] = n(d[-1]["seconds"] / d[0]["seconds"], 1)
        v["SC_MS"], v["SC_RSS"] = rng(ms), rng(rss)
        v["SC_FULL"] = n(d[-1]["seconds"])
        v["SC_RSS_FIRST"], v["SC_RSS_LAST"] = n(rss[0]), n(rss[-1])
    if a.historical_tools:
        d = json.load(open(a.historical_tools))
        for t, tag in (("GasWise", "GW"), ("Slither", "SL"), ("solhint", "SH"),
                       ("4naly3er", "AN")):
            v["HT_%s_DONE" % tag], x = n(d[t]["analysed"]), d[t]["mean_seconds"]
            v["HT_%s_TIME" % tag] = "--" if x is None else "%.2f" % x
    if a.fixed_block_hash:
        d = json.load(open(a.fixed_block_hash))
        v["FBH_FILES"], v["FBH_TX"] = n(len(d)), n(sum(x["transactions"] for x in d))
        v["FBH_DIFF"] = n(sum(x["different"] for x in d))
    if a.gassaver:
        sg = json.load(open(os.path.join(a.gassaver, "summary.json")))
        dg = json.load(open(os.path.join(a.gassaver, "details.json")))
        byt = {}
        for key, cnt in sg["gassaver_findings_by_type"].items():
            t = key.split(" / ")[1]
            byt[t] = byt.get(t, 0) + cnt
        v["GS_TOTAL"] = n(sum(byt.values()))
        v["GS_EXT"] = n(byt.get("external-function", 0))
        v["GS_PARAMS"] = n(sg["gassaver_memory_params"])
        v["GS_SAFE"] = n(sg["gaswise_found_of_gassaver_safe"])
        v["GS_EXTRA"] = n(sg["gaswise_extra_candidates"])
        both = [c for c in dg["gaswise_memory_to_calldata"] if c.get("also_gassaver")]
        fails = [c for c in both if c.get("compiles") is False]
        v["GS_FAILS"] = n(len(fails))
        v["GS_COMPILES"] = n(sum(1 for c in both if c.get("compiles") is True))
        v["GS_UNCHECKED"] = n(sum(1 for c in both if c.get("compiles") is None))
        v["GS_FAILS_OVERRIDE"] = n(sum(1 for c in fails if "overriding" in
                                       (c.get("compile_error") or "")))
        v["GS_FAILS_SAFE"] = n(sum(1 for c in fails if c["applicability"] == "safe"))
    return v


def markdown_tables(v, a):
    """Recall and benchmark tables in Markdown."""
    name = {p: x.replace("$^{\\dagger}$", "") for p, x in SHORT.items()}
    if a.oracle:
        rj = json.load(open(os.path.join(a.oracle, "recall.json")))
        md = ["| Pattern | Oracle instances | Recall % | Precision % |", "|---|---|---|---|"]
        for p in PATTERN_NAMES:
            tp, fn, fp = rj[p]["tp"], rj[p]["fn"], rj[p]["fp"]
            agree = pct_ci(tp, tp + fp)
            if rj[p].get("conditional_n") and p == SHARED[0]:
                agree = "safe: %s; conditional: %s" % (
                    pct_ci(rj[p]["safe_agree"], rj[p]["safe_n"]),
                    pct_ci(rj[p]["conditional_agree"], rj[p]["conditional_n"]))
            md.append("| %s | %s | %s | %s |" % (name[p], n(tp + fn), pct_ci(tp, tp + fn), agree))
        v["RECALL_MD"] = "\n".join(md)
    if a.benchmark:
        b = json.load(open(os.path.join(a.benchmark, "benchmark.json")))
        tools = [t for t in b["all"] if not t.startswith("_")]
        md = ["| Pattern | Oracle lines | " + " | ".join(map(tool_name, tools)) + " |",
              "|---|---|" + "---|" * len(tools)]
        for p in PATTERN_NAMES:
            g = b["all"]["GasWise"]["per_pattern"][p]
            row = [name[p], n(g["tp"] + g["fn"])]
            for t in tools:
                c = b["all"][t]["per_pattern"][p]
                row.append("n/a" if not c["covered"] else "%.1f / %.1f" % (
                    100 * c["tp"] / (c["tp"] + c["fp"]), 100 * c["tp"] / (c["tp"] + c["fn"])))
            md.append("| " + " | ".join(row) + " |")
        v["BENCH_PR_MD"] = "\n".join(md)
        md = ["| Tool | Analyzed | Mean runtime (s) | One-time impact % | Recurring impact % | "
              "Other gas findings |", "|---|---|---|---|---|---|"]
        for t in tools:
            r = b["all"][t]
            md.append("| %s | %d/%d | %.2f | %s | %s | %s |" % (
                tool_name(t), r["analysed"], r["files"], r["mean_seconds"],
                share_pair(r["impact"], b["potential"], 0),
                share_pair(r["impact"], b["potential"], 2), n(r["other_findings"])))
        v["BENCH_EFF_MD"] = "\n".join(md)


def check_claims(a):
    """Statements the text makes without a number. A failed one stops the script."""
    bad = []

    def claim(ok, what):
        if not ok:
            bad.append(what)
    if a.oracle:
        rj = json.load(open(os.path.join(a.oracle, "recall.json")))
        full = [p for p in PATTERN_NAMES if rj[p]["fn"] == 0]
        claim(sorted(full) == sorted(set(PATTERN_NAMES) - {
            "potential_bitshift_optimization", "gas_refund"}), "complete recall on four patterns")
        claim(rj["gas_refund"]["fn"] == 3 and rj["gas_refund"]["fp"] == 0 and
              rj["potential_bitshift_optimization"]["fp"] == 1,
              "the listed held-out detector errors")
        runs = [rj] + ([json.load(open(os.path.join(a.oracle_dev, "recall.json")))]
                       if a.oracle_dev else [])
        claim(all(r[SHARED[0]]["safe_agree"] == r[SHARED[0]]["safe_n"] for r in runs),
              "every SAFE calldata candidate compiles")
    if a.benchmark:
        b = json.load(open(os.path.join(a.benchmark, "benchmark.json")))["all"]
        for p in PATTERN_NAMES:
            c, g = b["GasWise (SAFE only)"]["per_pattern"][p], b["GasWise"]["per_pattern"][p]
            claim(c["fp"] == 0, "SAFE findings have full precision on " + p)
            others = {t: b[t]["per_pattern"][p]["tp"] for t in b
                      if not t.startswith(("_", "GasWise"))}
            claim(g["tp"] >= max(others.values()), "no tool has a higher recall on " + p)
            claim([t for t, tp in others.items() if tp == g["tp"]] ==
                  (["solhint"] if p == "post_increment" else []),
                  "only solhint matches the recall of GasWise, and only on post increment: " + p)
        secs = [b[t]["mean_seconds"] for t in ("GasWise", "Slither", "solhint")]
        claim(max(secs) < 1.75 * min(secs) and max(secs) < 1,
              "GasWise, Slither and solhint need similar times, less than a second on average")
        claim(b["4naly3er"]["mean_seconds"] > 2.5 * max(secs), "4naly3er takes the longest")
        claim(not any(c["covered"] for c in b["Slither"]["per_pattern"].values()),
              "Slither covers none of the patterns")
    if a.historical_tools:
        d = json.load(open(a.historical_tools))
        claim([d[t]["analysed"] for t in ("GasWise", "Slither", "solhint", "4naly3er")] ==
              [100, 100, 99, 0], "coverage of the four tools on the historical contracts")
    runs = {k: r for k, r in (("H", a.validation_historical), ("M", a.validation_modern)) if r}
    data = {k: json.load(open(os.path.join(r, "summary.json"))) for k, r in runs.items()}
    if len(data) == 2:
        worse = [(k, p, o) for k, d in data.items() for p, x in d["patterns"].items()
                 for o in ("off", "on") if x[o]["transactions"] and
                 abs(x[o]["estimate"] - x[o]["measured"]) >= abs(x[o]["fixed"] - x[o]["measured"])]
        claim(sorted(worse) == [("H", "non_payable_constructor", "on"),
                                ("H", "post_increment", "off")],
              "the two cases in which the constants are at least as close")
        claim(all(not d["behaviour"].get("conditional", {}).get("different") for d in
                  data.values()) and not data["M"]["behaviour"]["safe"].get("different"),
              "behaviour differs only for safe rewrites in the historical sample")
        claim(data["H"]["constructor_parts"]["on"]["costs_gas"] == 0 and
              all(d["constructor_parts"]["off"]["costs_gas"] == 0 for d in data.values()) and
              all(d["constructor_parts"]["on"]["other"] > 0 for d in data.values()),
              "a payable constructor costs gas only in modern contracts with the optimizer")
        dep = data["M"]["deployment_side_effect"]["inefficient_memory_usage"]
        claim(dep["off"]["min"] < dep["on"]["min"] < 0 and
              dep["off"]["contracts"] == dep["on"]["contracts"],
              "largest increase of the deployment cost by a calldata rewrite")
    if a.fixed_block_hash:
        claim(not any(x["different"] for x in json.load(open(a.fixed_block_hash))),
              "no behaviour difference is left with a fixed block hash")
    share = load_run(a.modern)[1]
    claim(all(share["post_increment"]["recurring_sum_" + o] <
              0.01 * share["_totals"]["potential"]["recurring_" + o] for o in ("off", "on")),
          "post increment contributes less than 1% of the recurring saving in modern contracts")
    if a.gassaver:
        d = json.load(open(os.path.join(a.gassaver, "details.json")))["gaswise_memory_to_calldata"]
        claim(not any(c.get("compiles") is False and c["applicability"] == "safe" for c in d),
              "no SAFE candidate of the PeCatch benchmark fails to compile")
    if bad:
        raise SystemExit("statements of the text that the data do not support:\n  " +
                         "\n  ".join(bad))


def plain(x):
    """A number formatted for LaTeX, as plain text."""
    x = re.sub(r"\$-\$|\$-(?=[\d.])", "\u2212", x).replace("$", "")
    return x.replace("\\%", "%").replace("--", "\u2013")


def fill_template(template, out, values):
    text_only = template.endswith(".md")
    text = open(template, encoding="utf-8").read()
    missing = sorted(set(re.findall(r"@@([A-Z0-9_]+)@@", text)) - set(values))
    if missing:
        raise SystemExit("no value for placeholders: %s" % ", ".join(missing))
    for k, val in values.items():
        text = text.replace("@@%s@@" % k, plain(val) if text_only and "\n" not in val else val)
    open(out, "w", encoding="utf-8").write(text)


# where revision/results keeps the input of each option
PUBLISHED = {
    "modern": "modern_corpus_results", "historical": "historical_corpus_results",
    "oracle": "recall_holdout", "oracle_dev": "recall",
    "validation_modern": "validation/modern", "validation_historical": "validation/historical",
    "fixed_block_hash": "validation/fixed_block_hash.json",
    "benchmark": "tool_benchmark", "historical_tools": "historical_tools/summary.json",
    "gassaver": "gassaver_pecatch", "adjudicated": "adjudicated_sample/adjudicated_sample.json",
    "bytecode": "bytecode_size/bytecode_size.json",
    "compiler": "compiler_study/compiler_study.json",
    "scalability": "scalability/scalability.json",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", help="folder with the published results: sets every option "
                                      "below that is not given")
    ap.add_argument("--modern")
    ap.add_argument("--historical")
    ap.add_argument("--oracle")
    ap.add_argument("--oracle-dev", help="development oracle run (calldata verdicts)")
    ap.add_argument("--validation-modern", help="exp7 output directory, modern corpus")
    ap.add_argument("--validation-historical", help="exp7 output directory, historical corpus")
    ap.add_argument("--fixed-block-hash", help="fixed_block_hash.json of exp7c")
    ap.add_argument("--fill", nargs=2, action="append", default=[], metavar=("TEMPLATE", "OUTPUT"),
                    help="text whose @@NAME@@ placeholders are to be filled (repeatable)")
    ap.add_argument("--benchmark")
    ap.add_argument("--gassaver")
    ap.add_argument("--bytecode", help="bytecode_size.json of exp3b_bytecode_size.py")
    ap.add_argument("--compiler", help="compiler_study.json of exp3_compiler_study.py")
    ap.add_argument("--scalability", help="scalability.json of exp4_scalability.py")
    ap.add_argument("--historical-tools", help="summary.json of exp5b_historical_tools.py")
    ap.add_argument("--adjudicated", help="adjudicated_sample.json of exp1b")
    ap.add_argument("--calibration", default=os.path.join(HERE, "calibration",
                                                          "calibration.json"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.results:
        for option, where in PUBLISHED.items():
            if getattr(a, option) is None:
                setattr(a, option, os.path.join(a.results, *where.split("/")))
    if not a.modern:
        ap.error("--results or --modern is required")
    os.makedirs(a.out, exist_ok=True)

    def w(name, text):
        open(os.path.join(a.out, name), "w").write(text)
        print("wrote", name)

    runs = {"modern": a.modern}
    if a.historical:
        runs["historical"] = a.historical
    w("tab_prevalence.tex", prevalence_table(runs))
    w("tab_impact.tex", impact_table(runs))
    series = {c: prevalence_series(r) for c, r in runs.items()}
    json.dump({c: threshold_counts(r) for c, r in runs.items()},
              open(os.path.join(a.out, "threshold_counts.json"), "w"), indent=2)
    with open(os.path.join(a.out, "fig_occurrences_prevalence.csv"), "w", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["pattern"] + ["%s_%s" % (c, k) for c in series
                                   for k in ("instances", "contracts_pct")])
        for p in PATTERN_NAMES:
            wr.writerow([p] + [x for c in series for x in
                               (series[c][p][0], "%.1f" % series[c][p][1])])
    w("fig_corpora.tex", corpora_figure(series))
    w("tab_calibration.tex", calibration_table(a.calibration))
    if a.oracle:
        w("tab_recall.tex", recall_table(a.oracle))
    if a.benchmark:
        pr, eff = benchmark_tables(a.benchmark)
        w("tab_benchmark_pr.tex", pr)
        w("tab_benchmark_impact.tex", eff)
    if a.gassaver:
        w("tab_gassaver.tex", gassaver_table(a.gassaver))
    if a.bytecode:
        w("tab_bytecode.tex", bytecode_table(a.bytecode))
    if a.compiler:
        w("tab_compiler.tex", compiler_table(a.compiler))
    if a.scalability:
        w("tab_scalability.tex", scalability_table(a.scalability))
        w("fig_scalability.tex", scalability_figure(a.scalability))
    if a.historical_tools:
        w("tab_historical_tools.tex", historical_tools_table(a.historical_tools))
    val = {c: r for c, r in (("historical", a.validation_historical),
                             ("modern", a.validation_modern)) if r}
    if val:
        w("tab_validation.tex", validation_table(val))
    check_claims(a)
    values = paper_numbers(a)
    markdown_tables(values, a)
    json.dump(values, open(os.path.join(a.out, "numbers.json"), "w"), indent=2, sort_keys=True)
    print("wrote numbers.json (%d values)" % len(values))
    for template, out in a.fill:
        fill_template(template, out, values)
        print("wrote", out)


if __name__ == "__main__":
    main()
