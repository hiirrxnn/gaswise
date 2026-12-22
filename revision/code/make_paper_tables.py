"""
Regenerate every table and figure series of the revised paper from the experiment outputs.

    python3 make_paper_tables.py --modern RUN --historical RUN \
        --oracle HOLDOUT_RUN --oracle-dev DEV_RUN --validation-modern EXP7_DIR \
        --validation-historical EXP7_DIR --benchmark EXP5_DIR --gasaver EXP6_DIR \
        --template text.in.tex --filled text.tex \
        --out ../paper/generated

RUN directories come from run_corpus.py followed by estimate_corpus.py; the oracle runs from
recall/oracle_solc.py followed by recall/summarize_recall.py; the validation runs from
exp7_validate_estimates.py followed by exp7_report.py; EXP5_DIR from exp5_tool_benchmark.py
--report; EXP6_DIR from exp6_gasaver_pecatch.py. Every table is written as a LaTeX fragment
(standard tabular plus \\resizebox from graphicx) and the figure series as CSV. Numbers cited in
the text are written to numbers.json and substituted for the @@PLACEHOLDERS@@ of the template;
a placeholder without a value stops the script.
"""

import argparse
import csv
import json
import math
import os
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
    "clear a nonzero slot that is already read in the transaction (warm)": "warm slot",
    "clear a nonzero slot that is not otherwise accessed (cold)": "cold slot",
    "initialise both co-located variables (zero->nonzero)": "first write of both together",
    "first write of one variable, neighbour already set (zero->nonzero)":
        "first write of one, neighbour set",
    "update both (nonzero->nonzero)": "update both",
    "read both": "read both",
    "update one variable only": "update one",
    "clear one variable, neighbour stays set (nonzero->zero)": "clear one, neighbour set",
    "deployment (variables not initialised)": "deployment, neither set",
}
SCENARIO_ORDER = list(SCENARIO_SHORT)
SHARED = ["inefficient_memory_usage", "post_increment", "potential_bitshift_optimization"]
VERSIONS = ["0.4.26", "0.5.17", "0.6.12", "0.7.6", "0.8.20", "0.8.26", "0.8.30"]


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


def table(caption, label, cols, header, rows, notes="", wide=False):
    env = "table*" if wide else "table"
    width = "\\textwidth" if wide else "\\columnwidth"
    out = ["\\begin{%s}[t]" % env, "\\centering", "\\caption{%s}" % caption,
           "\\label{%s}" % label, "\\footnotesize",
           # scale down only if wider than the text block (needs graphicx)
           "\\resizebox{\\ifdim\\width>%s %s\\else\\width\\fi}{!}{%%" % (width, width),
           "\\begin{tabular}{%s}" % cols, "\\hline"]
    out += [" & ".join(header) + " \\\\", "\\hline"]
    for r in rows:
        out.append("\\hline" if r == "---" else " & ".join(r) + " \\\\")
    out += ["\\hline", "\\end{tabular}}"]
    if notes:
        out += ["\\par\\smallskip", "\\begin{minipage}{%s}\\scriptsize %s\\end{minipage}" % (
            "0.95\\textwidth" if wide else "0.95\\columnwidth", notes)]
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
    head = "\\multicolumn{1}{l}{}" + "".join(
        " & \\multicolumn{3}{c}{%s corpus (%s contracts)}" % (label, n(data[c]["contracts"]))
        for c, label, _ in used) + " \\\\\n" + "Pattern"
    header = [head] + ["Contracts (\\%)", "Instances", "SAFE / COND. / rejected"] * len(used)
    return table("Prevalence of the six patterns and verdicts of the applicability checks",
                 "tab:prevalence", "l" + "rrr" * len(used), header, rows,
                 "Contracts: number (\\%) of contracts with at least one reported instance. "
                 "SAFE / COND. / rejected: verdicts of the applicability checks; rejected "
                 "candidates are not counted as instances. $^{\\dagger}$Storage reset reports "
                 "existing clears for information; it is not an optimization opportunity.",
                 wide=True)


def mgas(x):
    """Total in millions of gas."""
    x = x / 1e6
    return "%.0f" % x if abs(x) >= 100 else "%.1f" % x if abs(x) >= 10 else "%.2f" % x


def impact_table(runs):
    """Fixed constants against context-aware one-time and recurring savings."""
    rows = []
    for c, label, _ in CORPORA:
        if c not in runs:
            continue
        st, es = load_run(runs[c])
        pot = es["_totals"]["potential"]
        rows.append(["\\multicolumn{7}{l}{\\emph{%s corpus (%s contracts)}}" % (
            label, n(st["contracts"]))])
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
    header = ["Pattern", "Constant", "Total, constants (M)", "One-time: median",
              "total (M)", "Recurring: median", "total (M)"]
    return table("Potential saving of the reported instances: fixed constants against "
                 "context-aware estimates (gas)", "tab:impact", "lrrrrrr", header, rows,
                 "Context-aware estimates for the newest compiler each pragma admits, Cancun, "
                 "optimizer off / on. One-time savings are earned at deployment or when a "
                 "variable is first set; recurring savings by every execution, counted once per "
                 "instance with one loop iteration and a one-word argument. Medians per "
                 "instance; totals in millions of gas. Constant: the fixed saving per instance "
                 "used by a constant-based estimate.", wide=True)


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
    for r in csv.DictReader(open(os.path.join(run, "estimates.csv"))):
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
    notes = ("Held-out sample of %d modern contracts that compile as single files, disjoint from "
             "the sample used during development. The oracle re-implements each pattern on the "
             "solc typed AST and storage layout and shares no code with GasWise; a memory-to-"
             "calldata candidate counts only if the rewritten contract compiles, and packing is "
             "compared with the exact optimum. Recall and agreement with 95\\%% Wilson "
             "intervals. SAFE and CONDITIONAL columns: GasWise detections of that class that "
             "the oracle confirms." % sm["_files"])
    return table("Recall and agreement of GasWise against an independent compiler-based oracle",
                 "tab:recall", "lrrrrrr",
                 ["Pattern", "Oracle", "GasWise", "Recall \\% [CI]", "Agreement \\% [CI]",
                  "SAFE", "COND."], rows, notes, wide=True)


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
    notes = ("Measured with anvil (Foundry 1.5.1), %s hard fork, one transaction per call; "
             "receipt gas is net of refunds and the EIP-3529 cap. Each cell: optimizer off / on "
             "(200 runs). Memory to calldata: per call with a one-word argument; storage-slot "
             "packing and storage reset: per transaction; post increment and bit shifting: per "
             "executed operation; constructor: per deployment. Negative: the rewrite costs gas. "
             "-- = rewrite not expressible in that version. solc 0.8.30 targets Prague by default "
             "and is shown on Prague, where the EIP-7623 calldata floor absorbs most calldata "
             "savings. All %s measurements (Berlin to Prague) are in the replication package." % (
                 fork.capitalize(), n(len(json.load(open(path))))))
    return table("Measured saving of each rewrite by compiler version, optimizer setting and "
                 "execution context (gas)", "tab:calibration", "ll" + "r" * len(VERSIONS),
                 ["Pattern", "Context"] + ["solc %s%s" % (v, "" if use[v] == fork else
                                                          " (%s)" % use[v].capitalize())
                                            for v in VERSIONS], rows, notes,
                 wide=True)


# ----------------------------------------------------------------------------- tool benchmark

def share_pair(v, tot, i):
    """Share in percent of component i (0 one-time, 2 recurring), optimizer off / on."""
    return "%.1f / %.1f" % tuple(100 * v[i + k] / tot[i + k] if tot[i + k] else 0
                                 for k in (0, 1))


def vsum(vs):
    vs = list(vs)
    return [sum(v[i] for v in vs) for i in range(4)] if vs else [0.0] * 4


def benchmark_tables(exp5):
    b = json.load(open(os.path.join(exp5, "benchmark.json")))
    tools = [t for t in b["all"] if not t.startswith("_")]
    pots = b["all"].get("_potential_per_pattern", {})
    sh = vsum(pots[x] for x in SHARED if x in pots)
    rows = []
    for p in PATTERN_NAMES:
        g = b["all"]["GasWise"]["per_pattern"][p]
        row = [SHORT[p].replace("$^{\\dagger}$", ""), n(g["tp"] + g["fn"])]
        for t in tools:
            c = b["all"][t]["per_pattern"][p]
            if not c["covered"]:
                row.append("n/a")
            else:
                prec = "%.1f" % (100 * c["tp"] / (c["tp"] + c["fp"])) if c["tp"] + c["fp"] else "--"
                rec = "%.1f" % (100 * c["tp"] / (c["tp"] + c["fn"])) if c["tp"] + c["fn"] else "--"
                row.append("%s / %s" % (prec, rec))
        rows.append(row)
    pr = table("Precision / recall (\\%%) of each tool against the oracle on the shared benchmark "
               "(%d held-out contracts)" % b["all"]["GasWise"]["files"], "tab:benchmark-pr",
               "lr" + "r" * len(tools), ["Pattern", "Oracle lines"] + tools, rows,
               "Scored per (pattern, source line); packing per contract. n/a: the tool has no "
               "rule for the pattern. A failed or timed-out analysis counts as missed instances; "
               "the scores restricted to the %d contracts every tool analysed are in the "
               "replication package." % b["common_files"], wide=True)
    tot = b["potential"]
    rows = []
    for t in tools:
        r = b["all"][t]
        cov = sum(1 for c in r["per_pattern"].values() if c["covered"])
        fails = r["failures"] or {}
        own = vsum(r["per_pattern"][x]["impact"] for x in SHARED)
        rows.append([t, "%d/6" % cov, "%d/%d" % (r["analysed"], r["files"]),
                     ", ".join("%s %d" % kv for kv in sorted(fails.items())) or "--",
                     "%.2f / %.2f" % (r["mean_seconds"], r["median_seconds"])
                     if r["mean_seconds"] is not None else "--",
                     n(r["other_findings"]), share_pair(r["impact"], tot, 0),
                     share_pair(r["impact"], tot, 2), share_pair(own, sh, 2)])
    eff = table("Coverage, efficiency and optimization impact on the shared benchmark",
                "tab:benchmark-impact", "lrrrrrrrr",
                ["Tool", "Patterns", "Analysed", "Failures", "Runtime s (mean / median)",
                 "Other gas findings", "One-time impact \\%", "Recurring impact \\%",
                 "Recurring, shared patterns \\%"], rows,
                "Impact: measured saving of the tool's correct findings as a share of the saving "
                "of all oracle instances, each valued in its context by the estimator (Cancun; "
                "optimizer off / on). The benchmark's potential is %s / %s gas one-time and "
                "%s / %s gas recurring per execution of every instance. Shared patterns: the "
                "three that another tool also covers (memory to calldata, post increment, bit "
                "shifting; %s / %s gas). Other gas findings fall outside the six patterns and "
                "were not adjudicated. Every tool had the same 60 s limit per contract." % (
                    tuple(n(x) for x in tot) + (n(sh[2]), n(sh[3]))), wide=True)
    return pr, eff


# ------------------------------------------------------------------------ estimate validation

def validation_table(runs):
    """runs: corpus -> exp7 output directory with summary.json (exp7_report.py)."""
    x = lambda v, f="%.2f": "--" if v is None else f % v                     # noqa: E731
    rows = []
    for c, label, _ in CORPORA:
        if c not in runs:
            continue
        s = json.load(open(os.path.join(runs[c], "summary.json")))
        rows.append(["\\multicolumn{8}{l}{\\emph{%s corpus (%s contracts measured)}}" % (
            label, n(s["contracts"].get("measured", 0)))])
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
                    "%.0f / %.0f" % (100 * r["within10"], 100 * r["fixed_within10"]),
                    "%s / %s" % (n(r["median_error"]), n(r["fixed_median_error"]))])
        rows.append("---")
    if rows and rows[-1] == "---":
        rows.pop()
    return table("Estimated against measured saving on real contracts", "tab:validation",
                 "llrrrrrr", ["Pattern", "Opt.", "Contracts / transactions", "Measured (gas)",
                              "Context-aware / measured", "Constant / measured",
                              "Within 10\\% (\\%)", "Median error (gas)"], rows,
                 "All rewrites of a pattern applied to a contract; the original and the "
                 "rewritten contract deployed to the same address and called with identical "
                 "transactions. Transactions that execute at least one rewritten instance. "
                 "Context-aware / measured and constant / measured: ratio of the totals "
                 "(1.00 = exact). Within 10\\%: share of transactions whose estimate lies "
                 "within 10\\% of the measured saving, context-aware / constant. Median "
                 "error: median absolute error per transaction, context-aware / constant.",
                 wide=True)


def gasaver_table(exp6):
    s = json.load(open(os.path.join(exp6, "summary.json")))
    rc = s["recompile_check"]

    def g(o, a, oc):
        return rc.get("%s: %s, %s" % (o, a, oc), 0)

    rows = []
    for o, label in (("also reported by GaSaver", "Reported by GaSaver and GasWise"),
                     ("GasWise only", "Reported by GasWise only")):
        nc = sum(v for k, v in rc.items() if k.startswith(o + ":") and
                 ("standalone" in k or "pragma" in k or "rewritable" in k))
        rows.append([label, n(g(o, "safe", "compiles")), n(g(o, "safe", "fails")),
                     n(g(o, "conditional", "compiles")), n(g(o, "conditional", "fails")), n(nc)])
    notes = ("Nine open-source projects of the PeCatch benchmark (%d source files without tests "
             "and mocks). GaSaver reported %d memory parameters (external-function findings), all "
             "adjudicated true by the PeCatch authors; GasWise reports %d of them (%d SAFE) and "
             "%d further candidates. Each candidate was checked by recompiling the project file "
             "with that single parameter changed to calldata." % (
                 s["files_analysed"], s["gasaver_memory_params"], s["gaswise_found_of_gasaver"],
                 s["gaswise_found_of_gasaver_safe"], s["gaswise_extra_candidates"]))
    return table("Memory-to-calldata candidates of GasWise and GaSaver on the PeCatch benchmark: "
                 "does the rewrite compile?", "tab:gasaver", "lrrrrr",
                 ["Candidates", "SAFE: compiles", "SAFE: fails", "COND.: compiles",
                  "COND.: fails", "Not checkable"], rows, notes)


FIG_LABEL = {
    "non_payable_constructor": "Non-Payable Constructor",
    "inefficient_memory_usage": "Memory to Calldata",
    "post_increment": "Post Increment",
    "potential_bitshift_optimization": "Bit Shifting",
    "gas_refund": "Storage Reset",
    "inefficient_storage_slots": "Storage Slot Packing",
}


def figure(series, key, ylabel, ymax, caption, label, pct=False):
    """pgfplots grouped bar chart in the style of the submitted Figs. 9 and 10. `series` maps
    corpus name -> {pattern: (instances, contracts_pct)}; key 0 = instances, 1 = percent."""
    order = sorted(PATTERN_NAMES, key=lambda p: series.get("historical", series["modern"])[p][key])
    coords = ", ".join(FIG_LABEL[p] for p in order)
    fmt = (lambda v: "%.1f" % v) if pct else (lambda v: "%d" % v)
    plots = []
    style = {"historical": ("corpusHistorical", "Historical corpus ($N=2{,}503$)"),
             "modern": ("corpusModern", "Modern corpus ($N=2{,}831$)")}
    for c in ("historical", "modern"):
        if c not in series:
            continue
        pts = " ".join("(%s, %s)" % (FIG_LABEL[p], fmt(series[c][p][key])) for p in order)
        plots.append("        \\addplot[fill=%s, draw=none] coordinates { %s };\n"
                     "        \\addlegendentry{%s}" % (style[c][0], pts, style[c][1]))
    return ("%% requires: \\usepackage{pgfplots} \\pgfplotsset{compat=1.18}\n"
            "%% \\definecolor{corpusHistorical}{HTML}{4169E1} "
            "\\definecolor{corpusModern}{HTML}{C2410C}\n"
            "\\begin{figure*}[t]\n\\centering\n\\resizebox{\\linewidth}{!}{%%\n"
            "\\begin{tikzpicture}\n\\begin{axis}[\n"
            "    width=17.4cm, height=7.6cm, ybar=6pt, bar width=9pt, ymin=0, ymax=%s,\n"
            "    enlarge x limits=0.14, symbolic x coords={%s}, xtick=data,\n"
            "    x tick label style={rotate=20, anchor=north east, align=right, font=\\footnotesize},\n"
            "    ylabel={%s}, ylabel style={font=\\footnotesize},\n"
            "    y tick label style={font=\\footnotesize}, scaled y ticks=false,\n"
            "    yticklabel style={/pgf/number format/fixed, /pgf/number format/1000 sep={{,}}},\n"
            "    ymajorgrids=true, major grid style={dashed, gray!30},\n"
            "    axis line style={gray!55}, tick style={gray!55},\n"
            "    legend style={at={(0.02,0.97)}, anchor=north west, font=\\footnotesize,\n"
            "                  draw=gray!40, fill=white, fill opacity=0.9, text opacity=1},\n"
            "    legend cell align=left, nodes near coords,\n"
            "    nodes near coords style={font=\\tiny, inner sep=2pt, rotate=90, anchor=west,\n"
            "        /pgf/number format/fixed, /pgf/number format/1000 sep={}, color=black!70},\n"
            "]\n%s\n\\end{axis}\n\\end{tikzpicture}\n}\n\\caption{%s}\n\\label{%s}\n"
            "\\end{figure*}\n" % (ymax, coords, ylabel, "\n".join(plots), caption, label))


def fmt_pct(x, d=1):
    return ("%%.%df" % d) % (100 * x) + "\\%"


def contracts_with(run, keep):
    """Contracts with at least one non-informational instance for which keep(row) holds."""
    return len({r["file"] for r in csv.DictReader(open(os.path.join(run, "detections.csv")))
                if r["pattern"] not in INFORMATIONAL_PATTERNS and keep(r)})


def rng(vals, sep="--"):
    """'lo--hi' of a list of numbers; negative ends are set in math mode."""
    f = lambda x: "$%s$" % n(x) if round(x) < 0 else n(x)                    # noqa: E731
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
    for part, tag in (("once", "ONCE"), ("recurring", "REC")):
        for o in ("off", "on"):
            v["%s_%s_%s" % (k, tag, o.upper())] = mgas(pot["%s_%s" % (part, o)])
    thr = threshold_counts(run)
    for name, d in thr.items():
        v["%s_OVER5K_%s" % (k, name.upper())] = fmt_pct(d[5000] / N)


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
    v["CAL_P2_ADDR2_WORD"] = rng(twice)
    st = lambda x: x.startswith("bytes") and x.endswith("storage")           # noqa: E731
    v["CAL_P2_STORED"] = rng(sel(p2, st, False) + sel(p2, st, True))
    old, new = ("0.4.26", "0.5.17", "0.6.12", "0.7.6"), ("0.8.20", "0.8.26")
    is_ = lambda *names: (lambda sc: sc in names)                            # noqa: E731
    v["CAL_P3_LOCAL_OFF"] = rng(sel(p3, is_("local loop counter"), False))
    v["CAL_P3_STOR_OFF"] = rng(sel(p3, is_("storage loop counter"), False))
    v["CAL_P3_STOR_ON_NEW"] = rng(sel(p3, is_("storage loop counter"), True, new))
    v["CAL_P3_STMT_ON_NEW"] = rng(sel(p3, is_("local counter, separate statement"), True, new))
    wrap = lambda sc: sc.endswith("unchecked/wrapping")                      # noqa: E731
    v["CAL_P4_WRAP"] = rng(sel(p4, wrap, False, ("0.5.17",) + old[2:] + new) +
                           sel(p4, wrap, True, ("0.5.17",) + old[2:] + new))
    v["CAL_P4_OLD_COST"] = rng([-x for x in sel(p4, wrap, False, ("0.4.26",))])
    for tag, sc in (("BOTH", "initialise both co-located variables (zero->nonzero)"),
                    ("FIRST", "first write of one variable, neighbour already set "
                              "(zero->nonzero)"),
                    ("UPDATE", "update both (nonzero->nonzero)"), ("READ", "read both"),
                    ("ONE", "update one variable only")):
        v["CAL_P6_" + tag] = rng(sel(p6, is_(sc), False) + sel(p6, is_(sc), True))
    clear = is_("clear one variable, neighbour stays set (nonzero->zero)")
    v["CAL_P6_CLEAR_COST"] = rng([-x for x in sel(p6, clear, False) + sel(p6, clear, True)])
    for tag, sc in (("WARM", "clear a nonzero slot that is already read in the transaction "
                             "(warm)"),
                    ("COLD", "clear a nonzero slot that is not otherwise accessed (cold)")):
        v["CAL_P5_" + tag] = rng(sel(p5, is_(sc), False) + sel(p5, is_(sc), True))


def validation_numbers(v, run, k):
    s = json.load(open(os.path.join(run, "summary.json")))
    two = lambda x: "--" if x is None else "%.2f" % x                        # noqa: E731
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
            if r["transactions"]:
                v[q + "_W10"] = "%.0f\\%%" % (100 * r["within10"])
                v[q + "_FW10"] = "%.0f\\%%" % (100 * r["fixed_within10"])
                v[q + "_MED"], v[q + "_FMED"] = n(r["median_error"]), n(r["fixed_median_error"])
    pk = s["patterns"][PATTERN_NAMES[-1]]
    for o in ("off", "on"):
        v["%sV_PACK_STORAGE_%s" % (k, o.upper())] = two(pk[o]["storage_part"]["estimate_ratio"])
    f, r = pk["off"]["first_write"], pk["off"]["recurring"]
    v[k + "V_FIRST_EXP"], v[k + "V_FIRST_OBS"] = n(f["expected"]), n(f["observed"])
    v[k + "V_FIRST_UNEXP"] = n(f["unexpected"])
    v[k + "V_REC_EXP"], v[k + "V_REC_OBS"] = n(r["expected"]), n(r["observed"])
    for i, p in enumerate(PATTERN_NAMES, 1):
        d = s["deployment_side_effect"].get(p)
        if d:
            for o in ("off", "on"):
                v["%sV_P%d_DEP_%s" % (k, i, o.upper())] = rng([d[o]["median"]])
    for verdict in ("safe", "conditional"):
        b = s["behaviour"].get(verdict, {})
        v["%sV_BEH_%s" % (k, verdict.upper())] = n(sum(b.values()))
        v["%sV_BEH_%s_DIFF" % (k, verdict.upper())] = n(b.get("different", 0))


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
        v["B_%s_DONE" % tag] = n(r["analysed"])
        for i, p in enumerate(PATTERN_NAMES, 1):
            c = r["per_pattern"][p]
            if c["covered"] and c["tp"] + c["fp"] and c["tp"] + c["fn"]:
                v["B_%s_P%d_PREC" % (tag, i)] = fmt_pct(c["tp"] / (c["tp"] + c["fp"]))
                v["B_%s_P%d_REC" % (tag, i)] = fmt_pct(c["tp"] / (c["tp"] + c["fn"]))
    for (part, o), x in best.items():
        v["B_BEST_%s_%s" % (part, o)] = fmt_pct(x)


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
        k, m = c["safe_agree"], c["safe_n"]
        if a.oracle_dev:
            d = json.load(open(os.path.join(a.oracle_dev, "recall.json")))["inefficient_memory_usage"]
            v["DEV_SAFE_P2"] = "%d/%d" % (d["safe_agree"], d["safe_n"])
            v["DEV_COND_P2"] = "%d/%d" % (d["conditional_agree"], d["conditional_n"])
            k, m = k + d["safe_agree"], m + d["safe_n"]
        lo, hi = wilson(k, m)
        v["SAFE_CALLDATA"] = "%d of %d" % (k, m)
        v["SAFE_CALLDATA_CI"] = "%d/%d = %.0f\\%% (95\\%% CI [%.1f\\%%, %.1f\\%%])" % (
            k, m, 100 * k / m, 100 * lo, 100 * hi)
    if a.benchmark:
        benchmark_numbers(v, a.benchmark)
    if a.gasaver:
        sg = json.load(open(os.path.join(a.gasaver, "summary.json")))
        dg = json.load(open(os.path.join(a.gasaver, "details.json")))
        byt = {}
        for key, cnt in sg["gasaver_findings_by_type"].items():
            t = key.split(" / ")[1]
            byt[t] = byt.get(t, 0) + cnt
        v["GS_TOTAL"] = n(sum(byt.values()))
        v["GS_EXT"] = n(byt.get("external-function", 0))
        v["GS_PARAMS"] = n(sg["gasaver_memory_params"])
        v["GS_SAFE"] = n(sg["gaswise_found_of_gasaver_safe"])
        v["GS_EXTRA"] = n(sg["gaswise_extra_candidates"])
        both = [c for c in dg["gaswise_memory_to_calldata"] if c.get("also_gasaver")]
        fails = [c for c in both if c.get("compiles") is False]
        v["GS_FAILS"] = n(len(fails))
        v["GS_COMPILES"] = n(sum(1 for c in both if c.get("compiles") is True))
        v["GS_UNCHECKED"] = n(sum(1 for c in both if c.get("compiles") is None))
        v["GS_FAILS_OVERRIDE"] = n(sum(1 for c in fails if "overriding" in
                                       (c.get("compile_error") or "")))
        v["GS_FAILS_SAFE"] = n(sum(1 for c in fails if c["applicability"] == "safe"))
    return v


def fill_template(template, out, values):
    import re as _re
    text = open(template).read()
    missing = sorted(set(_re.findall(r"@@([A-Z0-9_]+)@@", text)) - set(values))
    if missing:
        raise SystemExit("no value for placeholders: %s" % ", ".join(missing))
    for k, val in values.items():
        text = text.replace("@@%s@@" % k, val)
    open(out, "w").write(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modern", required=True)
    ap.add_argument("--historical")
    ap.add_argument("--oracle")
    ap.add_argument("--oracle-dev", help="development oracle run (calldata verdicts)")
    ap.add_argument("--validation-modern", help="exp7 output directory, modern corpus")
    ap.add_argument("--validation-historical", help="exp7 output directory, historical corpus")
    ap.add_argument("--template", help="LaTeX text to fill")
    ap.add_argument("--filled", help="where to write the filled text")
    ap.add_argument("--benchmark")
    ap.add_argument("--gasaver")
    ap.add_argument("--calibration", default=os.path.join(HERE, "calibration",
                                                          "calibration.json"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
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
    top = max(v[0] for c in series.values() for v in c.values())
    w("fig_occurrences.tex", figure(
        series, 0, "Reported occurrences", int(top * 1.25 / 500 + 1) * 500,
        "Occurrences of the six patterns reported by GasWise (\\textsc{safe} and "
        "\\textsc{conditional}; rejected candidates excluded) in the historical and modern "
        "corpora. Storage reset is informational and not credited with a saving.",
        "fig:occurrences"))
    w("fig_prevalence.tex", figure(
        series, 1, "Contracts affected (\\%)", 100,
        "Percentage of contracts with at least one reported instance of each pattern, "
        "normalized by corpus size.", "fig:prevalence", pct=True))
    w("tab_calibration.tex", calibration_table(a.calibration))
    if a.oracle:
        w("tab_recall.tex", recall_table(a.oracle))
    if a.benchmark:
        pr, eff = benchmark_tables(a.benchmark)
        w("tab_benchmark_pr.tex", pr)
        w("tab_benchmark_impact.tex", eff)
    if a.gasaver:
        w("tab_gasaver.tex", gasaver_table(a.gasaver))
    val = {c: r for c, r in (("historical", a.validation_historical),
                             ("modern", a.validation_modern)) if r}
    if val:
        w("tab_validation.tex", validation_table(val))
    values = paper_numbers(a)
    json.dump(values, open(os.path.join(a.out, "numbers.json"), "w"), indent=2, sort_keys=True)
    print("wrote numbers.json (%d values)" % len(values))
    if a.template and a.filled:
        fill_template(a.template, a.filled, values)
        print("wrote", a.filled)


if __name__ == "__main__":
    main()
