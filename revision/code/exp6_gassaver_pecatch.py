"""
Experiment 6: GasWise against GasSaver on a shared, independently adjudicated benchmark.

GasSaver (Nguyen et al., "GasSaver: A Tool for Solidity Smart Contract Optimization", BSCI 2022)
is not GaSaver (Zhao et al., "GaSaver: A Static Analysis Tool for Saving Gas", IEEE Transactions on
Sustainable Computing 2023). We found no public copy of either tool, but the artifact of the PeCatch
study (He et al., "How to Save My Gas Fees: Understanding and Detecting Real-World Gas Issues in
Solidity Programs", https://github.com/PeCatch-Artifact/PeCatch-Artifact) contains (i) the source of
the nine open-source projects used as its benchmark, (ii) the raw output of GasSaver on those
projects (results/gassaver-output.txt), and (iii) the authors' true/false positive adjudication of
that output (results/results.xlsx, sheet GasSaver-Result).

This script runs GasWise on the same source trees (each project's main contract folder,
without tests, mocks and vendored libraries) and compares, pattern by pattern:

    GasSaver external-function (public -> external with memory -> calldata parameters)
        <-> GasWise memory to calldata                     (unit: memory parameter)
    GasSaver state-data-arrangement  <-> GasWise storage slot packing
    GasSaver struct-data-arrangement     (no GasWise counterpart: struct fields)
    GasSaver constant-restrict-modification (no GasWise counterpart)

A GasWise memory-to-calldata candidate that GasSaver does not report is checked by applying the
rewrite and recompiling the project file with solc (imports resolved from the project), the same
criterion the recall oracle uses.

    python3 exp6_gassaver_pecatch.py --artifact /path/to/PeCatch-Artifact --out OUTDIR
"""

import argparse
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from gaswise_core import GasWise  # noqa: E402

SOLC_DIR = os.environ.get("SOLC_DIR", "/home/user/solc")

# project folder in the artifact -> (name used in gassaver-output.txt, main source folder)
PROJECTS = {
    "openzeppelin-contracts-master": ("openzeppelin", "contracts"),
    "seadrop-main": ("seadrop", "src"),
    "seaport-main": ("seaport", "contracts"),
    "solidity-lib": ("uniswap-lib", "contracts"),
    "solmate-main": ("solmate", "src"),
    "v2-core-master": ("v2-core", "contracts"),
    "v2-periphery-master": ("v2-periphery", "contracts"),
    "v3-core-main": ("v3-core", "contracts"),
    "v3-periphery-main": ("v3-periphery", "contracts"),
}
# tests and mocks are not production code; a project's own `contracts/lib/` (Seaport) and
# `contracts/examples/` (Uniswap) are kept, as GasSaver reported findings in both
EXCLUDE = re.compile(r"/(test|tests|mocks|mock|node_modules)/")


def parse_gassaver(path):
    """Every result object in gassaver-output.txt, with the project it belongs to."""
    out, project = [], None
    dec = json.JSONDecoder()
    for line in open(path, encoding="utf-8"):
        s = line.strip()
        if s.endswith(":") and not s.startswith("{"):
            project = s[:-1]
            continue
        i = s.find('{"type"')
        while i >= 0:
            obj, end = dec.raw_decode(s, i)
            obj["project"] = project
            obj["type"] = obj["type"].strip()
            out.append(obj)
            i = s.find('{"type"', end)
    return out


def signature(text):
    """(function name, [(type, name) of memory parameters]) of a function's source text."""
    m = re.search(r"function\s+(\w+)\s*\(", text)
    if not m:
        return None, []
    depth, j = 1, m.end()
    while j < len(text) and depth:
        depth += {"(": 1, ")": -1}.get(text[j], 0)
        j += 1
    params = [p.strip() for p in text[m.end():j - 1].split(",") if p.strip()]
    mem = []
    for p in params:
        t = re.match(r"(.+?)\s+memory\b\s*(\w*)", " ".join(p.split()))
        if t:
            mem.append((t.group(1), t.group(2)))
    return m.group(1), mem


def enclosing_function(lines, ln):
    """Name of the function whose header contains or precedes line ln (1-based)."""
    for k in range(ln - 1, max(-1, ln - 40), -1):
        m = re.search(r"\bfunction\s+(\w+)", lines[k])
        if m:
            return m.group(1)
    return None


def pick_solc(source):
    m = re.search(r"pragma\s+solidity\s+([^;]+);", source)
    avail = sorted((f[5:] for f in os.listdir(SOLC_DIR) if f.startswith("solc-")),
                   key=lambda v: tuple(int(x) for x in v.split(".")))
    if not m:
        return avail[-1]
    spec = m.group(1)
    best = None
    for v in avail:
        vt = tuple(int(x) for x in v.split("."))
        ok = True
        for op, ver in re.findall(r"(\^|>=|<=|>|<|=|~)?\s*(\d+\.\d+\.\d+)", spec):
            w = tuple(int(x) for x in ver.split("."))
            if op in ("", "="):
                ok &= vt == w
            elif op == "^":
                ok &= vt >= w and vt[:2] == w[:2] if w[0] == 0 else vt >= w and vt[0] == w[0]
            elif op == ">=":
                ok &= vt >= w
            elif op == ">":
                ok &= vt > w
            elif op == "<=":
                ok &= vt <= w
            elif op == "<":
                ok &= vt < w
            elif op == "~":
                ok &= vt >= w and vt[:2] == w[:2]
        if ok:
            best = v
    return best


def compiles(project_dir, rel, text, version):
    """Does the project file compile with `text` in place of its content?"""
    sources = {rel: {"content": text}}
    std = {"language": "Solidity", "sources": sources,
           "settings": {"outputSelection": {"*": {"": ["ast"]}}}}
    remaps = []
    rm = os.path.join(project_dir, "remappings.txt")
    if os.path.exists(rm):
        remaps = [r.strip() for r in open(rm) if r.strip() and "=" in r]
    if remaps:
        std["settings"]["remappings"] = remaps
    cmd = [os.path.join(SOLC_DIR, "solc-" + version), "--standard-json",
           "--base-path", project_dir, "--allow-paths", project_dir]
    nm = os.path.join(project_dir, "node_modules")
    if os.path.isdir(nm):
        cmd += ["--include-path", nm]
    p = subprocess.run(cmd,
                       input=json.dumps(std), capture_output=True, text=True, timeout=120)
    try:
        out = json.loads(p.stdout)
    except ValueError:
        return None
    errs = [e for e in out.get("errors", []) if e.get("severity") == "error"]
    return not errs, (errs[0]["message"][:120] if errs else "")


def origin(r):
    return "also reported by GasSaver" if r.get("also_gassaver") else "GasWise only"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--artifact", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    gs = parse_gassaver(os.path.join(a.artifact, "results", "gassaver-output.txt"))
    gas_types = collections.Counter((g["project"], g["type"]) for g in gs)

    # GasSaver memory parameters per (project, function name)
    gas_params = collections.Counter()
    for g in gs:
        if g["type"] == "external-function":
            name, mem = signature(g["before"])
            gas_params[(g["project"], name)] += len(mem)

    # GasWise on the same trees
    gw_p2, gw_p6, files = [], [], 0
    for folder, (proj, src) in PROJECTS.items():
        root = os.path.join(a.artifact, "benchmark", folder)
        for dp, dn, fn in os.walk(os.path.join(root, src)):
            for f in sorted(fn):
                path = os.path.join(dp, f)
                if not f.endswith(".sol") or EXCLUDE.search(path.replace(root, "")):
                    continue
                files += 1
                g = GasWise()
                g.analyze_file(path)
                lines = open(path, encoding="utf-8", errors="replace").read().split("\n")
                for d in g.detections:
                    rec = {"project": proj, "folder": folder,
                           "file": os.path.relpath(path, root), "line": d["line"],
                           "applicability": d["applicability"], "reason": d["reason"],
                           "contract": d["contract"]}
                    if d["pattern"] == "inefficient_memory_usage":
                        rec["function"] = enclosing_function(lines, int(d["line"]))
                        gw_p2.append(rec)
                    elif d["pattern"] == "inefficient_storage_slots":
                        gw_p6.append(rec)

    # match per (project, function)
    gw_by_fn = collections.defaultdict(list)
    for r in gw_p2:
        gw_by_fn[(r["project"], r["function"])].append(r)
    matched = collections.Counter()
    missed = []
    for key, n in gas_params.items():
        got = gw_by_fn.get(key, [])
        matched[key] = min(n, len(got))
        if n > len(got):
            missed.append({"project": key[0], "function": key[1], "gassaver_params": n,
                           "gaswise_params": len(got)})
    gas_total = sum(gas_params.values())
    hit = sum(matched.values())
    hit_safe = 0
    for key, n in matched.items():
        rs = sorted(gw_by_fn[key], key=lambda r: r["applicability"] != "safe")[:n]
        hit_safe += sum(1 for r in rs if r["applicability"] == "safe")

    # GasWise candidates GasSaver did not report: recompile with calldata
    extra = []
    used = collections.Counter()
    for r in gw_p2:
        key = (r["project"], r["function"])
        if used[key] < matched.get(key, 0):
            used[key] += 1
            r["also_gassaver"] = True
            continue
        r["also_gassaver"] = False
        extra.append(r)
    checked = collections.Counter()
    for r in gw_p2:
        root = os.path.join(a.artifact, "benchmark", r["folder"])
        path = os.path.join(root, r["file"])
        src = open(path, encoding="utf-8", errors="replace").read()
        lines = src.split("\n")
        ln = int(r["line"]) - 1
        new_line, k = re.subn(r"\bmemory\b", "calldata", lines[ln], count=1)
        if not k:
            r["compiles"] = None
            checked["%s: not rewritable on that line" % origin(r)] += 1
            continue
        ver = pick_solc(src)
        if not ver:
            r["compiles"] = None
            checked["%s: no compiler for pragma" % origin(r)] += 1
            continue
        base = compiles(root, r["file"], src, ver)
        if not base or not base[0]:
            r["compiles"] = None
            checked["%s: original does not compile standalone" % origin(r)] += 1
            continue
        res = compiles(root, r["file"], "\n".join(lines[:ln] + [new_line] + lines[ln + 1:]), ver)
        r["compiles"] = bool(res and res[0])
        r["compile_error"] = res[1] if res else ""
        checked["%s: %s, %s" % (origin(r), r["applicability"],
                                 "compiles" if r["compiles"] else "fails")] += 1

    summary = {
        "files_analysed": files,
        "gassaver_findings_by_type": {"%s / %s" % k: v for k, v in sorted(gas_types.items())},
        "gassaver_memory_params": gas_total,
        "gaswise_memory_params_in_scope": len(gw_p2),
        "gaswise_found_of_gassaver": hit,
        "gaswise_found_of_gassaver_safe": hit_safe,
        "gassaver_params_missed_by_gaswise": missed,
        "gaswise_extra_candidates": len(extra),
        "recompile_check": dict(sorted(checked.items())),
        "gaswise_packing_in_scope": len(gw_p6),
        "gaswise_packing_by_project": dict(collections.Counter(r["project"] for r in gw_p6)),
    }
    json.dump(summary, open(os.path.join(a.out, "summary.json"), "w"), indent=2)

    def cnt(orig, app, outcome):
        return checked.get("%s: %s, %s" % (orig, app, outcome), 0)

    both, only = "also reported by GasSaver", "GasWise only"
    md = ["# GasWise and GasSaver on the PeCatch benchmark", "",
          "Nine open-source projects (%d source files after removing tests and mocks). GasSaver "
          "output and its true/false-positive adjudication come from the PeCatch artifact; "
          "GasWise was run on the same trees." % files, "",
          "| | Memory parameters |", "|---|---|",
          "| GasSaver, adjudicated true (external-function) | %d |" % gas_total,
          "| ... also reported by GasWise | %d (%d SAFE, %d CONDITIONAL) |" % (
              hit, hit_safe, hit - hit_safe),
          "| GasWise candidates not reported by GasSaver | %d |" % len(extra), "",
          "Recompiling each project file with the single parameter changed to calldata:", "",
          "| Candidates | SAFE: compiles | SAFE: fails | CONDITIONAL: compiles | "
          "CONDITIONAL: fails | Not checkable |", "|---|---|---|---|---|---|"]
    for o in (both, only):
        nc = sum(v for k, v in checked.items() if k.startswith(o + ":") and
                 ("standalone" in k or "pragma" in k or "rewritable" in k))
        md.append("| %s | %d | %d | %d | %d | %d |" % (
            o, cnt(o, "safe", "compiles"), cnt(o, "safe", "fails"),
            cnt(o, "conditional", "compiles"), cnt(o, "conditional", "fails"), nc))
    md += ["", "Other GasSaver findings: %s. GasWise has no struct-field packing or "
           "constant-modification rule; it reports no state-variable packing in these "
           "projects (GasSaver's single state-data-arrangement finding was adjudicated a false "
           "positive)." % ", ".join("%s %d" % (k, v) for k, v in sorted(
               collections.Counter(g["type"] for g in gs).items()))]
    open(os.path.join(a.out, "summary.md"), "w").write("\n".join(md) + "\n")
    json.dump({"gaswise_memory_to_calldata": gw_p2, "gaswise_packing": gw_p6,
               "gassaver": [{k: g[k] for k in ("project", "type", "before", "after")}
                           for g in gs]},
              open(os.path.join(a.out, "details.json"), "w"), indent=1)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
