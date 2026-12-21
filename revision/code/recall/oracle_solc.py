#!/usr/bin/env python3
"""
Independent reference detector ("oracle") for the recall study.

GasWise works on a syntax tree without types. The oracle re-implements every pattern's
definition on what the Solidity COMPILER reports for the same file:

  * the typed AST (referencedDeclaration, stateVariable, typeDescriptions, contractKind,
    abstract, linearizedBaseContracts, kind == "constructor", storageLocation);
  * the compiler's own storage layout (slot, offset and numberOfBytes of every variable),
    with the optimal packing computed EXACTLY (dynamic programming over subsets) rather than by
    GasWise's first-fit-decreasing heuristic;
  * for memory -> calldata, applicability is decided by APPLYING the rewrite to the source and
    recompiling: a candidate is a positive only if the rewritten contract compiles.

The oracle shares no code with GasWise. Instances are matched to GasWise detections by
(pattern, source line), and storage-packing by (contract, number of slots saved).

Usage:
    python3 oracle_solc.py --corpus DIR --sample N --seed S --out OUTDIR
"""

import argparse
import csv
import functools
import hashlib
import json
import os
import random
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
SOLC_DIR = os.environ.get("SOLC_DIR", "/home/user/solc")

PATTERNS = ["non_payable_constructor", "inefficient_memory_usage", "post_increment",
            "potential_bitshift_optimization", "gas_refund", "inefficient_storage_slots"]


# ---------------------------------------------------------------------------
# compiler selection and compilation
# ---------------------------------------------------------------------------

def available_versions():
    vs = []
    for f in os.listdir(SOLC_DIR):
        m = re.match(r"solc-(\d+)\.(\d+)\.(\d+)$", f)
        if m:
            vs.append(tuple(int(x) for x in m.groups()))
    return sorted(vs, reverse=True)


def _satisfies(v, spec):
    for alt in spec.split("||"):
        ok = True
        found = False
        for op, a, b, c in re.findall(r"(\^|~|>=|<=|>|<|=)?\s*(\d+)\.(\d+)(?:\.(\d+))?", alt):
            found = True
            w = (int(a), int(b), int(c or 0))
            if op == "^" or op == "~":
                ok &= w <= v < (w[0], w[1] + 1, 0)
            elif op == ">=":
                ok &= v >= w
            elif op == ">":
                ok &= v > w
            elif op == "<":
                ok &= v < w
            elif op == "<=":
                ok &= v <= w
            else:
                ok &= v == w
        if found and ok:
            return True
    return False


def pick_compiler(src):
    specs = re.findall(r"pragma\s+solidity\s+([^;]+);", src)
    for v in available_versions():
        if all(_satisfies(v, s) for s in specs):
            return "%d.%d.%d" % v
    return None


def neutralise_spdx(src):
    """Flattened sources often repeat the SPDX comment, which solc rejects. Rename every marker
    in place (same line count, so line numbers still match the original file)."""
    return src.replace("SPDX-License-Identifier:", "SPDX-License-Identifie_:")


def compile_json(src, version, storage=True):
    sel = {"": ["ast"]}
    if storage:
        sel["*"] = ["storageLayout"]
    inp = {"language": "Solidity", "sources": {"c.sol": {"content": neutralise_spdx(src)}},
           "settings": {"optimizer": {"enabled": False}, "outputSelection": {"*": sel}}}
    r = subprocess.run([os.path.join(SOLC_DIR, "solc-" + version), "--standard-json"],
                       input=json.dumps(inp), capture_output=True, text=True, timeout=300)
    out = json.loads(r.stdout)
    errs = [e for e in out.get("errors", []) if e.get("severity") == "error"]
    return out, errs


# ---------------------------------------------------------------------------
# AST helpers
# ---------------------------------------------------------------------------

def walk(node, parent=None):
    if isinstance(node, dict):
        yield node, parent
        for k, v in node.items():
            if isinstance(v, (dict, list)):
                yield from walk(v, node)
    elif isinstance(node, list):
        for x in node:
            yield from walk(x, parent)


class Src:
    def __init__(self, text):
        self.bytes = text.encode("utf-8")
        self.nl = [i for i, b in enumerate(self.bytes) if b == 10]

    def line(self, src_attr):
        off = int(src_attr.split(":")[0])
        lo, hi = 0, len(self.nl)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.nl[mid] < off:
                lo = mid + 1
            else:
                hi = mid
        return lo + 1


def is_pow2_literal(n):
    if not isinstance(n, dict) or n.get("nodeType") != "Literal" or n.get("kind") != "number":
        return False
    v = n.get("value", "").replace("_", "")
    try:
        x = int(v, 16) if v.lower().startswith("0x") else int(v)
    except ValueError:
        return False
    return x >= 2 and x & (x - 1) == 0


def is_zero_literal(n):
    if not isinstance(n, dict) or n.get("nodeType") != "Literal" or n.get("kind") != "number":
        return False
    v = n.get("value", "").replace("_", "")
    try:
        return (int(v, 16) if v.lower().startswith("0x") else int(v)) == 0
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# exact optimal packing
# ---------------------------------------------------------------------------

def min_slots(sizes, residual=0):
    """Minimum slots for `sizes` (bytes, each < 32) after a prefix whose last slot has
    `residual` free bytes. Exact for up to 16 items (subset DP), else first-fit decreasing."""
    items = sorted(sizes, reverse=True)
    n = len(items)
    if n == 0:
        return 0
    if n > 16:
        bins = [residual] if residual else []
        new = 0
        for s in items:
            for i, b in enumerate(bins):
                if b >= s:
                    bins[i] -= s
                    break
            else:
                bins.append(32 - s)
                new += 1
        return new
    full = (1 << n) - 1
    total = [0] * (1 << n)
    for m in range(1, 1 << n):
        lb = m & -m
        total[m] = total[m ^ lb] + items[lb.bit_length() - 1]

    @functools.lru_cache(maxsize=None)
    def best(mask):          # min bins of 32 for the items in mask
        if mask == 0:
            return 0
        low = mask & -mask   # the bin containing the lowest item: enumerate its companions
        rest = mask ^ low
        res = 99
        sub = rest
        while True:
            grp = sub | low
            if total[grp] <= 32:
                res = min(res, 1 + best(mask ^ grp))
            if sub == 0:
                break
            sub = (sub - 1) & rest
        return res
    ans = best(full)
    if residual:
        sub = full
        while sub:
            if total[sub] <= residual:
                ans = min(ans, best(full ^ sub))
            sub = (sub - 1) & full
    best.cache_clear()
    return ans


# ---------------------------------------------------------------------------
# oracle
# ---------------------------------------------------------------------------

def oracle(src_text, version):
    out, errs = compile_json(src_text, version)
    if errs:
        return None, "compile error: " + errs[0].get("message", "")[:200]
    ast = out["sources"]["c.sol"]["ast"]
    S = Src(src_text)
    found = []
    nodes = {}
    for n, _ in walk(ast):
        if "id" in n:
            nodes[n["id"]] = n
    contracts = [n for n, _ in walk(ast) if n.get("nodeType") == "ContractDefinition"]
    bases = set()
    for c in contracts:
        bases.update(b for b in c.get("linearizedBaseContracts", [])[1:])

    def add(p, node, extra=""):
        found.append({"pattern": p, "line": S.line(node["src"]), "detail": extra})

    for c in contracts:
        cname = c["name"]
        # parent map within the contract
        for n, parent in walk(c):
            nt = n.get("nodeType")
            # P1: constructor of a deployable contract
            if nt == "FunctionDefinition" and n.get("kind") == "constructor" and \
                    n.get("stateMutability") != "payable" and \
                    c.get("contractKind") == "contract" and not c.get("abstract") and \
                    c["id"] not in bases:
                add("non_payable_constructor", n, cname)
            # P3: post-increment whose value is discarded
            if nt == "ExpressionStatement":
                e = n.get("expression") or {}
                if e.get("nodeType") == "UnaryOperation" and e.get("operator") in ("++", "--") \
                        and not e.get("prefix"):
                    add("post_increment", e)
            # P4: multiplication/division by a power-of-two literal, not constant-folded
            if nt == "BinaryOperation" and n.get("operator") in ("*", "/"):
                l, r = n.get("leftExpression"), n.get("rightExpression")
                tstr = (n.get("typeDescriptions") or {}).get("typeString", "")
                if tstr.startswith(("int_const", "rational_const")):
                    continue
                if n["operator"] == "*" and (is_pow2_literal(l) or is_pow2_literal(r)):
                    add("potential_bitshift_optimization", n, tstr)
                elif n["operator"] == "/" and is_pow2_literal(r):
                    if tstr.startswith("int"):
                        continue      # signed division: a shift is not equivalent
                    add("potential_bitshift_optimization", n, tstr)
            # P5: a storage location set to zero / deleted, outside constructors
            if nt in ("Assignment", "UnaryOperation"):
                if nt == "Assignment" and not (n.get("operator") == "=" and
                                               is_zero_literal(n.get("rightHandSide"))):
                    continue
                if nt == "UnaryOperation" and n.get("operator") != "delete":
                    continue
                target = n.get("leftHandSide") if nt == "Assignment" else n.get("subExpression")
                if _in_constructor(n, c):
                    continue
                if _is_storage_ref(target, nodes):
                    add("gas_refund", n)
        # P2: memory parameters of external/public functions whose rewrite compiles
        # (checked in a second pass, below)
    # P2 candidates
    p2 = []
    for c in contracts:
        if c.get("contractKind") == "interface":
            continue
        for fn in (x for x in c.get("nodes", []) if x.get("nodeType") == "FunctionDefinition"):
            if fn.get("visibility") not in ("external", "public") or not fn.get("implemented"):
                continue
            for prm in fn["parameters"]["parameters"]:
                if prm.get("storageLocation") == "memory":
                    p2.append(prm)
    for prm in p2:
        off, ln, _ = (int(x) for x in prm["src"].split(":"))
        decl = S.bytes[off:off + ln].decode("utf-8", "replace")
        new = re.sub(r"\bmemory\b", "calldata", decl, count=1)
        rewritten = (S.bytes[:off] + new.encode() + S.bytes[off + ln:]).decode("utf-8", "replace")
        _, e2 = compile_json(rewritten, version, storage=False)
        if not e2:
            add("inefficient_memory_usage", prm)
    # P6: exact packing from the compiler's storage layout
    layouts = out.get("contracts", {}).get("c.sol", {})
    for c in contracts:
        if c.get("contractKind") != "contract":
            continue
        lay = (layouts.get(c["name"]) or {}).get("storageLayout") or {}
        st = lay.get("storage") or []
        types = lay.get("types") or {}
        # storageLayout's "contract" field is the contract whose layout this is, not the
        # declaring one; map each variable to its declaration via astId.
        own_ids = {x["id"] for x in c.get("nodes", []) if x.get("nodeType") == "VariableDeclaration"}
        own = [v for v in st if v.get("astId") in own_ids]
        inh = [v for v in st if v.get("astId") not in own_ids]
        if len(own) < 2:
            continue
        size = lambda v: int(types[v["type"]]["numberOfBytes"])
        first_own = min(int(v["slot"]) for v in own)
        cur_slots = len({int(v["slot"]) + k for v in own
                         for k in range(max(1, (size(v) + 31) // 32))})
        # free bytes left in the prefix's last slot (if own vars could share it)
        inh_last = [v for v in inh if int(v["slot"]) == first_own]
        residual = 0
        prefix_end = max([int(v["slot"]) * 32 + int(v["offset"]) + size(v) for v in inh] or [0])
        if prefix_end % 32:
            residual = 32 - prefix_end % 32
        # current slots used only by own vars (exclude a slot shared with the prefix)
        own_only = len({int(v["slot"]) + k for v in own
                        for k in range(max(1, (size(v) + 31) // 32))} -
                       ({int(v["slot"]) for v in inh_last}))
        small = [size(v) for v in own if size(v) < 32]
        big_slots = sum((size(v) + 31) // 32 for v in own if size(v) >= 32)
        opt = big_slots + min_slots(small, residual)
        saving = own_only - opt
        del cur_slots
        for _ in range(max(0, saving)):
            found.append({"pattern": "inefficient_storage_slots", "line": 0, "detail": c["name"]})
    return found, None


def _in_constructor(node, contract):
    # find the enclosing function of `node` within contract
    for fn in contract.get("nodes", []):
        if fn.get("nodeType") == "FunctionDefinition":
            for n, _ in walk(fn):
                if n is node:
                    return fn.get("kind") == "constructor"
        if fn.get("nodeType") == "ModifierDefinition":
            for n, _ in walk(fn):
                if n is node:
                    return False
    return False


def _is_storage_ref(expr, nodes):
    """True if `expr` denotes a storage location (a state variable, an element or member of
    one, or a local storage pointer)."""
    while isinstance(expr, dict):
        nt = expr.get("nodeType")
        if nt == "Identifier":
            d = nodes.get(expr.get("referencedDeclaration"))
            if not d or d.get("nodeType") != "VariableDeclaration":
                return False
            return bool(d.get("stateVariable")) and not d.get("constant") and \
                d.get("mutability", "mutable") == "mutable" or d.get("storageLocation") == "storage"
        if nt == "IndexAccess":
            expr = expr.get("baseExpression")
        elif nt == "MemberAccess":
            expr = expr.get("expression")
        else:
            return False
    return False


# ---------------------------------------------------------------------------
# comparison with GasWise
# ---------------------------------------------------------------------------

def gaswise(path):
    from gaswise_core import GasWise
    g = GasWise()
    g.analyze_file(path)
    return g.detections, g.rejected


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--sample", type=int, default=300)
    ap.add_argument("--seed", type=int, default=20261221)
    ap.add_argument("--out", required=True)
    ap.add_argument("--exclude-run", help="an earlier oracle run whose files (analysed or "
                    "skipped) are left out, for a held-out sample disjoint from it")
    a = ap.parse_args()
    exclude = set()
    if a.exclude_run:
        with open(os.path.join(a.exclude_run, "comparison.csv")) as fh:
            exclude |= {r["file"] for r in csv.DictReader(fh)}
        with open(os.path.join(a.exclude_run, "skipped.txt")) as fh:
            exclude |= {line.split("\t")[0] for line in fh if line.strip()}
    os.makedirs(a.out, exist_ok=True)
    files, seen = [], set()
    for dp, dn, fn in os.walk(a.corpus):
        dn.sort()
        for f in sorted(fn):
            if f.endswith(".sol") and not f.startswith("._"):
                p = os.path.join(dp, f)
                h = hashlib.sha256(open(p, "rb").read()).hexdigest()
                if h not in seen:
                    seen.add(h)
                    files.append(p)
    rnd = random.Random(a.seed)
    rnd.shuffle(files)
    files = [f for f in files if f not in exclude]

    rows, skipped = [], []
    for path in files:
        if len([r for r in rows if r["kind"] == "file"]) >= a.sample:
            break
        text = open(path, encoding="utf-8", errors="replace").read()
        ver = pick_compiler(text)
        if not ver:
            skipped.append((path, "no compiler for pragma"))
            continue
        try:
            orc, err = oracle(text, ver)
        except subprocess.TimeoutExpired:
            skipped.append((path, "timeout"))
            continue
        if err:
            skipped.append((path, err))
            continue
        dets, rej = gaswise(path)
        rows.append({"kind": "file", "file": path, "solc": ver})
        for p in PATTERNS:
            if p == "inefficient_storage_slots":
                o = collections_count(x["detail"] for x in orc if x["pattern"] == p)
                g = collections_count(d["contract"] for d in dets if d["pattern"] == p)
                for cname in set(o) | set(g):
                    tp = min(o.get(cname, 0), g.get(cname, 0))
                    rows.append({"kind": "inst", "file": path, "pattern": p, "key": cname,
                                 "oracle": o.get(cname, 0), "gaswise": g.get(cname, 0),
                                 "tp": tp, "fn": o.get(cname, 0) - tp, "fp": g.get(cname, 0) - tp})
                continue
            o = collections_count(x["line"] for x in orc if x["pattern"] == p)
            g = collections_count(d["line"] for d in dets if d["pattern"] == p)
            for line in set(o) | set(g):
                tp = min(o.get(line, 0), g.get(line, 0))
                rows.append({"kind": "inst", "file": path, "pattern": p, "key": line,
                             "oracle": o.get(line, 0), "gaswise": g.get(line, 0),
                             "tp": tp, "fn": o.get(line, 0) - tp, "fp": g.get(line, 0) - tp})
        print("%d files  %s" % (len([r for r in rows if r["kind"] == "file"]), path),
              flush=True)

    with open(os.path.join(a.out, "comparison.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["kind", "file", "solc", "pattern", "key", "oracle",
                                           "gaswise", "tp", "fn", "fp"])
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(a.out, "skipped.txt"), "w") as fh:
        fh.write("\n".join("%s\t%s" % s for s in skipped))
    summary = {}
    for p in PATTERNS:
        tp = sum(r["tp"] for r in rows if r.get("pattern") == p)
        fn = sum(r["fn"] for r in rows if r.get("pattern") == p)
        fp = sum(r["fp"] for r in rows if r.get("pattern") == p)
        summary[p] = {"oracle": tp + fn, "gaswise": tp + fp, "tp": tp, "fn": fn, "fp": fp,
                      "recall": round(tp / (tp + fn), 4) if tp + fn else None,
                      "agreement_precision": round(tp / (tp + fp), 4) if tp + fp else None}
    summary["_files"] = len([r for r in rows if r["kind"] == "file"])
    summary["_skipped"] = len(skipped)
    json.dump(summary, open(os.path.join(a.out, "summary.json"), "w"), indent=2)
    print(json.dumps(summary, indent=2))


def collections_count(it):
    d = {}
    for x in it:
        d[x] = d.get(x, 0) + 1
    return d


if __name__ == "__main__":
    main()
