"""
Experiment 5: GasWise, Slither, solhint and 4naly3er on a shared
benchmark, scored against the solc-AST oracle (recall/oracle_solc.py).

Benchmark: the contracts of a held-out oracle run (default: 300 modern contracts never used to
change GasWise). Ground truth: the oracle's instances of the six patterns.

Scoring is at the level of (pattern, source line), the finest granularity every tool reports:
4naly3er reports a line once however many instances it holds, and solhint reports a calldata
parameter at its function's first line (mapped here to the parameter's own line through the
parameter name in its message). Storage Slot Packing is scored per contract.

Rules mapped to the six patterns (all other gas findings are counted as "other"):
    GasWise    every pattern (SAFE and CONDITIONAL detections)
    Slither    none: its Optimization detectors (constable-states, immutable-states,
               external-function, cache-array-length, var-read-using-this) target other
               inefficiencies
    solhint    gas-calldata-parameters -> memory to calldata
               gas-increment-by-one (on a ++/-- line) -> post increment
    4naly3er   "Use calldata instead of memory ..." -> memory to calldata
               "`++i` costs less gas ..." -> post increment
               "Use shift right/left ..." -> bit shifting

Optimisation impact: each true-positive line is credited with the context-aware measured saving
of the instances on it (estimator.py, Cancun, optimizer off and on), so a tool's impact is the
measured gas its correct findings would save. Storage Reset is informational in the revision
and carries no saving.

    python3 exp5_tool_benchmark.py --oracle-run RUN --out OUT        # resumable
    python3 exp5_tool_benchmark.py --oracle-run RUN --out OUT --report
"""

import argparse
import collections
import csv
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from gaswise_core import GasWise, PATTERN_NAMES, DISPLAY_NAMES, INFORMATIONAL_PATTERNS  # noqa
from estimator import Estimator  # noqa: E402

SOLC_DIR = os.environ.get("SOLC_DIR", "/home/user/solc")
SLITHER = os.environ.get("SLITHER", "slither")
SOLHINT = os.environ.get("SOLHINT", "/home/user/tools/solhint/node_modules/.bin/solhint")
ANALYZER = os.environ.get("FOURNALYZER", "/home/user/tools/4naly3er")
TIMEOUT = 60

TOOLS = ["GasWise", "Slither", "solhint", "4naly3er"]
REPORTED = ["GasWise", "GasWise (SAFE only)", "Slither", "solhint", "4naly3er"]
COVERS = {
    "GasWise": set(PATTERN_NAMES),
    "GasWise (SAFE only)": set(PATTERN_NAMES),
    "Slither": set(),
    "solhint": {"inefficient_memory_usage", "post_increment"},
    "4naly3er": {"inefficient_memory_usage", "post_increment", "potential_bitshift_optimization"},
}
SOLHINT_RULES = {"gas-calldata-parameters": "warn", "gas-increment-by-one": "warn",
                 "gas-struct-packing": "warn", "gas-custom-errors": "warn",
                 "gas-indexed-events": "warn", "gas-length-in-loops": "warn",
                 "gas-multitoken1155": "warn", "gas-named-return-values": "warn",
                 "gas-small-strings": "warn", "gas-strict-inequalities": "warn"}
NALYZER_MAP = [("Use calldata instead of memory", "inefficient_memory_usage"),
               ("`++i` costs less gas", "post_increment"),
               ("Use shift right/left instead of division/multiplication", "potential_bitshift_optimization")]


# ---------------------------------------------------------------------------------- tools

def timed(cmd, cwd=None, stdout=subprocess.PIPE):
    """Runs one tool to its exit: (seconds, exit code, stdout, stderr), or None at the time limit.
    The tool gets its own process group, so that the limit also stops the processes it started; a
    child that survives would slow down every later measurement."""
    t = time.time()
    p = subprocess.Popen(cmd, cwd=cwd, stdout=stdout, stderr=subprocess.PIPE, text=True,
                         start_new_session=True)
    try:
        out, err = p.communicate(timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        return None
    return time.time() - t, p.returncode, out, err


def run_gaswise(path, _version, _tmp):
    # timed like the other tools: one process per contract, from its start to its exit
    r = timed([sys.executable, os.path.join(HERE, "gaswise.py"), path, "--json"])
    if not r:
        return dict(ok=False, seconds=TIMEOUT, error="timeout", lines={}, other=0, total=0)
    dt, code, _, err = r
    if code:
        return dict(ok=False, seconds=dt, error=err[-200:], lines={}, other=0, total=0)
    # the same analysis in this process, for the contexts that value the findings
    g = GasWise()
    t = time.time()
    g.analyze_file(path)
    inner = time.time() - t
    lines = collections.defaultdict(set)
    safe_lines = collections.defaultdict(set)
    packing = safe_packing = 0
    for d in g.detections:
        safe = d["applicability"] == "safe"
        if d["pattern"] == "inefficient_storage_slots":
            packing += 1
            safe_packing += safe
        else:
            lines[d["pattern"]].add(int(d["line"]))
            if safe:
                safe_lines[d["pattern"]].add(int(d["line"]))
    return dict(ok=True, seconds=dt, analysis_seconds=inner,
                lines={k: sorted(v) for k, v in lines.items()},
                packing=packing, other=0, total=len(g.detections),
                safe=dict(lines={k: sorted(v) for k, v in safe_lines.items()},
                          packing=safe_packing),
                version_range=[list(x) if x else None for x in g.version_range],
                detections=[{"pattern": d["pattern"], "line": d["line"],
                             "features": d["features"]} for d in g.detections])


def run_slither(path, version, tmp):
    out = os.path.join(tmp, "slither.json")
    if os.path.exists(out):
        os.unlink(out)
    r = timed([SLITHER, path, "--solc", os.path.join(SOLC_DIR, "solc-" + version), "--json", out],
              cwd=tmp)
    if not r:
        return dict(ok=False, seconds=TIMEOUT, error="timeout", lines={}, other=0, total=0)
    dt = r[0]
    try:
        d = json.load(open(out))
    except (OSError, ValueError):
        return dict(ok=False, seconds=dt, error="no output", lines={}, other=0, total=0)
    if not d.get("success"):
        return dict(ok=False, seconds=dt, error=(d.get("error") or "")[:200], lines={},
                    other=0, total=0)
    dets = d.get("results", {}).get("detectors", [])
    opt = collections.Counter(x["check"] for x in dets if x.get("impact") == "Optimization")
    return dict(ok=True, seconds=dt, lines={}, other=sum(opt.values()), total=len(dets),
                other_by_rule=dict(opt))


def run_solhint(path, _version, tmp):
    cfg = os.path.join(tmp, "solhint.json")
    json.dump({"rules": SOLHINT_RULES}, open(cfg, "w"))
    src = open(path, encoding="utf-8", errors="replace").read().split("\n")
    # solhint accepts only paths relative to its working directory
    shutil.copy(path, os.path.join(tmp, "C.sol"))
    # to a file: solhint exits before a pipe has taken more than 64 KiB of its output
    out = os.path.join(tmp, "solhint_out.json")
    with open(out, "w") as f:
        r = timed([SOLHINT, "-c", cfg, "-f", "json", "C.sol"], cwd=tmp, stdout=f)
    if not r:
        return dict(ok=False, seconds=TIMEOUT, error="timeout", lines={}, other=0, total=0)
    dt, _, _, err = r
    text = open(out, encoding="utf-8", errors="replace").read()
    try:
        if not text.strip():
            raise ValueError("no output")
        items = [x for x in json.loads(text) if x.get("ruleId")]
    except ValueError:
        return dict(ok=False, seconds=dt, error=(text + err)[:200], lines={},
                    other=0, total=0)
    if any(x.get("ruleId") == "parse-error" or x.get("severity") == "Error" and
           "Parse error" in (x.get("message") or "") for x in items):
        return dict(ok=False, seconds=dt, error="parse error", lines={}, other=0, total=0)
    lines = collections.defaultdict(set)
    other = collections.Counter()
    for x in items:
        rule, ln, msg = x["ruleId"], int(x.get("line") or 0), x.get("message") or ""
        if rule == "gas-calldata-parameters":
            m = re.search(r"\[(\w+)\] argument", msg)
            # the rule reports the function line; find the parameter's own declaration line
            target = ln
            if m:
                pat = re.compile(r"\bmemory\s+" + re.escape(m.group(1)) + r"\b")
                for k in range(ln - 1, min(ln + 40, len(src))):
                    if pat.search(src[k]):
                        target = k + 1
                        break
            lines["inefficient_memory_usage"].add(target)
        elif rule == "gas-increment-by-one" and ln and re.search(r"\+\+|--", src[ln - 1]):
            lines["post_increment"].add(ln)
        else:
            other[rule] += 1
    return dict(ok=True, seconds=dt, lines={k: sorted(v) for k, v in lines.items()},
                other=sum(other.values()), total=len(items), other_by_rule=dict(other))


def run_4naly3er(path, version, tmp):
    base = os.path.join(tmp, "src")
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base)
    shutil.copy(path, os.path.join(base, "C.sol"))
    report = os.path.join(ANALYZER, "report.md")
    if os.path.exists(report):
        os.unlink(report)
    r = timed(["npx", "ts-node", "src/index.ts", base + "/"], cwd=ANALYZER)
    if not r:
        return dict(ok=False, seconds=TIMEOUT, error="timeout", lines={}, other=0, total=0)
    dt, _, stdout, err = r
    if not os.path.exists(report):
        return dict(ok=False, seconds=dt, error=(err or stdout)[-200:], lines={},
                    other=0, total=0)
    lines = collections.defaultdict(set)
    other = collections.Counter()
    pattern, title, total = None, None, 0
    for row in open(report, encoding="utf-8", errors="replace"):
        h = re.match(r'### <a name="([A-Z]+)-\d+"></a>\[[A-Z]+-\d+\] (.*)', row)
        if h:
            title = h.group(2).strip()
            pattern = None
            if h.group(1) == "GAS":
                pattern = next((p for k, p in NALYZER_MAP if title.startswith(k)), "other")
            continue
        m = re.match(r"(\d+): ", row)
        if m and pattern:
            total += 1
            if pattern == "other":
                other[title[:60]] += 1
            else:
                lines[pattern].add(int(m.group(1)))
    # compiled AST available? (AST-based rules such as calldata need it)
    ast = "Compilation failed" not in (stdout or "") and "Error" not in (err or "")[:500]
    return dict(ok=True, seconds=dt, lines={k: sorted(v) for k, v in lines.items()},
                other=sum(other.values()), total=total, other_by_rule=dict(other), ast=ast)


RUNNERS = {"GasWise": run_gaswise, "Slither": run_slither, "solhint": run_solhint,
           "4naly3er": run_4naly3er}


# ------------------------------------------------------------------------------ benchmark

def load_truth(oracle_run):
    files, truth, packing = {}, collections.defaultdict(set), {}
    for r in csv.DictReader(open(os.path.join(oracle_run, "comparison.csv"))):
        if r["kind"] == "file":
            files[r["file"]] = r["solc"]
        elif r["kind"] == "inst" and int(r["oracle"] or 0) > 0:
            if r["pattern"] == "inefficient_storage_slots":
                packing[(r["file"], r["key"])] = int(r["oracle"])
            else:
                truth[(r["file"], r["pattern"])].add(int(r["key"]))
    return files, truth, packing


def run(a):
    files, _, _ = load_truth(a.oracle_run)
    os.makedirs(a.out, exist_ok=True)
    ck = os.path.join(a.out, "checkpoint.json")
    done = json.load(open(ck)) if os.path.exists(ck) else {}
    tmp = tempfile.mkdtemp(prefix="exp5_")
    items = sorted(files.items())
    if a.limit:
        items = items[:a.limit]
    for i, (path, version) in enumerate(items):
        if path in done and all(t in done[path] for t in TOOLS):
            continue
        res = done.setdefault(path, {})
        for tool in TOOLS:
            if tool not in res:
                res[tool] = RUNNERS[tool](path, version, tmp)
        done[path] = res
        json.dump(done, open(ck, "w"))
        print("%d/%d %s" % (i + 1, len(files), os.path.basename(path)), flush=True)
    shutil.rmtree(tmp, ignore_errors=True)


def wilson(k, n, z=1.959964):
    if n == 0:
        return None
    p, d = k / n, 1 + z * z / n
    c, h = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def fmt(k, n):
    if n == 0:
        return "-"
    lo, hi = wilson(k, n)
    return "%.1f%% [%.1f, %.1f]" % (100 * k / n, 100 * lo, 100 * hi)


ZERO = (0.0, 0.0, 0.0, 0.0)      # one-time off, on; recurring off, on


def add(a, b, times=1):
    return tuple(x + times * y for x, y in zip(a, b))


def total(vs):
    out = ZERO
    for v in vs:
        out = add(out, v)
    return out


def mean(vs):
    return tuple(x / len(vs) for x in total(vs))


def shares(v, tot, i):
    """'gas off / gas on (share off / share on)' for component i (0 one-time, 2 recurring)."""
    if not tot[i]:
        return "0"
    return "%.0f / %.0f (%.1f%% / %.1f%%)" % (v[i], v[i + 1], 100 * v[i] / tot[i],
                                              100 * v[i + 1] / tot[i + 1] if tot[i + 1] else 0)


def report(a):
    files, truth, packing_truth = load_truth(a.oracle_run)
    res = json.load(open(os.path.join(a.out, "checkpoint.json")))
    files = {p: v for p, v in files.items() if p in res}
    packing_truth = {k: v for k, v in packing_truth.items() if k[0] in res}
    # "GasWise (SAFE only)": the same run, keeping only detections whose rewrite GasWise
    # judged behaviour-preserving without further conditions
    for p in res:
        g = res[p]["GasWise"]
        res[p]["GasWise (SAFE only)"] = dict(g, lines=g["safe"]["lines"],
                                             packing=g["safe"]["packing"])
    est = Estimator()

    # measured value of each (file, pattern, line), from GasWise's context features
    value, pack_value = {}, {}
    for path, r in res.items():
        g = r["GasWise"]
        vr = tuple(tuple(x) if x else None for x in g.get("version_range") or (None, None))
        for d in g.get("detections", []):
            if d["pattern"] in INFORMATIONAL_PATTERNS:
                continue
            # one-time and recurring savings are kept apart (see estimator.py)
            v = [est.estimate(d, vr, optimizer=o)[part] for part in ("one_time", "recurring")
                 for o in (False, True)]
            if d["pattern"] == "inefficient_storage_slots":
                pack_value.setdefault(path, []).append(v)
                continue
            key = (path, d["pattern"], int(d["line"]))
            value[key] = add(value.get(key, ZERO), v)
    all_pack = [v for vs in pack_value.values() for v in vs]
    # An oracle instance GasWise did not detect has no context features of its own; value it at
    # the benchmark mean for its pattern, as packing slots are, so that another tool's correct
    # finding that GasWise missed still counts towards that tool's impact.
    by_pat = collections.defaultdict(list)
    for (_, pat, _), v in value.items():
        by_pat[pat].append(v)
    mean_val = {pat: mean(vs) for pat, vs in by_pat.items()}

    def val(p, pat, ln):
        return value.get((p, pat, ln)) or mean_val.get(pat, ZERO)

    def pack_mean(p):
        """Mean measured value of a packed slot in file p (benchmark mean if GasWise has none)."""
        return mean(pack_value.get(p) or all_pack or [ZERO])

    def score(subset):
        rows = {}
        for tool in REPORTED:
            ok = [p for p in subset if res[p][tool].get("ok")]
            secs = [res[p][tool]["seconds"] for p in ok]
            per = {}
            for pat in PATTERN_NAMES:
                imp = ZERO
                tp = fn = fp = 0
                cov = pat in COVERS[tool]
                for p in subset:
                    if pat == "inefficient_storage_slots":
                        want = sum(v for (f, _), v in packing_truth.items() if f == p)
                        got = res[p][tool].get("packing", 0) if cov and p in ok else 0
                        hit = min(want, got)
                        tp, fn, fp = tp + hit, fn + want - hit, fp + got - hit
                        if hit:
                            imp = add(imp, pack_mean(p), hit)
                        continue
                    want = truth.get((p, pat), set())
                    got = set(res[p][tool]["lines"].get(pat, [])) if cov and p in ok else set()
                    hit = want & got
                    tp, fn, fp = tp + len(hit), fn + len(want - got), fp + len(got - want)
                    if pat not in INFORMATIONAL_PATTERNS:
                        for ln in hit:
                            imp = add(imp, val(p, pat, ln))
                per[pat] = dict(tp=tp, fn=fn, fp=fp, covered=cov, impact=imp)
            rows[tool] = dict(analysed=len(ok), files=len(subset),
                              failures=collections.Counter(
                                  "timeout" if res[p][tool].get("error") == "timeout"
                                  else "error" for p in subset if not res[p][tool].get("ok")),
                              mean_seconds=sum(secs) / len(secs) if secs else None,
                              median_seconds=sorted(secs)[len(secs) // 2] if secs else None,
                              other_findings=sum(res[p][tool].get("other", 0) for p in ok),
                              per_pattern=per, impact=total(c["impact"] for c in per.values()))
        pot = collections.defaultdict(lambda: ZERO)
        for p in subset:
            for pat in PATTERN_NAMES:
                if pat in INFORMATIONAL_PATTERNS or pat == "inefficient_storage_slots":
                    continue
                for ln in truth.get((p, pat), set()):
                    pot[pat] = add(pot[pat], val(p, pat, ln))
            want = sum(v for (f, _), v in packing_truth.items() if f == p)
            if want:
                pot["inefficient_storage_slots"] = add(pot["inefficient_storage_slots"],
                                                       pack_mean(p), want)
        rows["_potential_per_pattern"] = dict(pot)
        return rows, total(pot.values())

    def pr_table(rows):
        out = ["| Pattern | Oracle | " + " | ".join("%s P | %s R" % (t, t) for t in REPORTED)
               + " |", "|---|---|" + "---|---|" * len(REPORTED)]
        for pat in PATTERN_NAMES:
            g = rows["GasWise"]["per_pattern"][pat]
            cells = []
            for t in REPORTED:
                c = rows[t]["per_pattern"][pat]
                if not c["covered"]:
                    cells += ["n/a", "n/a"]
                else:
                    cells += [fmt(c["tp"], c["tp"] + c["fp"]), fmt(c["tp"], c["tp"] + c["fn"])]
            out.append("| %s | %d | %s |" % (DISPLAY_NAMES[pat], g["tp"] + g["fn"],
                                              " | ".join(cells)))
        return out

    allf = sorted(files)
    common = [p for p in allf if all(res[p][t].get("ok") for t in TOOLS)]
    rows_all, tot = score(allf)
    rows_common, _ = score(common)

    md = ["# Shared-benchmark comparison", "",
          "Benchmark: %d held-out modern contracts; ground truth from the solc-AST oracle. "
          "Scored per (pattern, source line); packing per contract. P = precision, R = recall, "
          "95%% Wilson intervals. n/a = the tool has no rule for the pattern. Every tool had the "
          "same %d s limit per contract." % (len(allf), TIMEOUT), "",
          "## A. All %d contracts (a failed analysis counts as missed instances)" % len(allf), ""]
    md += pr_table(rows_all)
    md += ["", "## B. The %d contracts every tool analysed" % len(common), ""]
    md += pr_table(rows_common)
    md += ["", "## C. Coverage, efficiency and optimisation impact (all contracts)", "",
           "Impact: measured saving of the tool's correct findings, optimizer off / on, in gas "
           "and as a share of the benchmark's potential. One-time savings are earned at "
           "deployment or when a variable is first set, recurring ones by every execution.", "",
           "| Tool | Patterns covered (of 6) | Contracts analysed | Failures | Mean / median "
           "runtime (s/contract) | Other gas findings | One-time impact (off / on) | Recurring "
           "impact (off / on) |", "|---|---|---|---|---|---|---|---|"]
    for t in REPORTED:
        r = rows_all[t]
        md.append("| %s | %d | %d/%d | %s | %s | %d | %s | %s |" % (
            t, len(COVERS[t]), r["analysed"], r["files"],
            "; ".join("%s: %d" % kv for kv in r["failures"].items()) or "-",
            "%.2f / %.2f" % (r["mean_seconds"], r["median_seconds"])
            if r["mean_seconds"] is not None else "-",
            r["other_findings"], shares(r["impact"], tot, 0), shares(r["impact"], tot, 2)))
    pots = rows_all["_potential_per_pattern"]
    md += ["", "## D. Measured saving of correct findings per pattern (all contracts; one-time "
           "off / on; recurring off / on, gas)", "",
           "| Pattern | Benchmark potential | " + " | ".join(REPORTED) + " |",
           "|---|---|" + "---|" * len(REPORTED)]
    for pat in PATTERN_NAMES:
        if pat in INFORMATIONAL_PATTERNS:
            continue
        four = lambda v: "%.0f / %.0f; %.0f / %.0f" % tuple(v)                # noqa: E731
        po = pots.get(pat, ZERO)
        cells = []
        for t in REPORTED:
            c = rows_all[t]["per_pattern"][pat]
            cells.append("n/a" if not c["covered"] else four(c["impact"]))
        md.append("| %s | %s | %s |" % (DISPLAY_NAMES[pat], four(po), " | ".join(cells)))
    shared = ["inefficient_memory_usage", "post_increment", "potential_bitshift_optimization"]
    sh = total(pots.get(x, ZERO) for x in shared)
    md += ["", "On the three patterns that some other tool also covers (memory to calldata, post "
           "increment, bit shifting; recurring potential %.0f / %.0f gas), the correct findings "
           "capture: %s." % (sh[2], sh[3], "; ".join("%s %s" % (t, shares(total(
               rows_all[t]["per_pattern"][x]["impact"] for x in shared), sh, 2))
               for t in REPORTED))]
    md += ["", "Measured potential saving of the benchmark (every oracle instance, valued by the "
           "context-aware estimator, Cancun; Storage Reset excluded as informational): one-time "
           "%.0f gas with the optimizer off and %.0f with it on; recurring %.0f and %.0f gas per "
           "execution of every instance. An instance is valued from GasWise's "
           "context features for it; an instance GasWise did not detect, and every packed slot "
           "of a contract where GasWise found none, at the benchmark mean for its pattern. "
           "GasWise (SAFE only) runtime is the same run as GasWise." % tuple(tot), "",
           "\"Other gas findings\" are gas findings outside the six patterns (Slither: its "
           "Optimization detectors; solhint: other gas-* rules; 4naly3er: other GAS issues). "
           "They were not adjudicated, so no precision is claimed for them."]
    json.dump({"all": rows_all, "common": rows_common, "potential": tot,
               "common_files": len(common)},
              open(os.path.join(a.out, "benchmark.json"), "w"), indent=2, default=dict)
    open(os.path.join(a.out, "benchmark.md"), "w").write("\n".join(md) + "\n")
    print("\n".join(md))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--oracle-run", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="first N contracts only (pilot)")
    a = ap.parse_args()
    report(a) if a.report else run(a)


if __name__ == "__main__":
    main()
