#!/usr/bin/env python3
"""
Why findings of solhint and 4naly3er on the shared benchmark are not oracle instances.

Reads the checkpoint of exp5_tool_benchmark.py and assigns every false positive to the first
category that applies:
  comment or string        the reported line holds nothing but comments or string literals
  value used               the value of the increment is used, so ++i would change behaviour
  no body                  parameter of a declaration without a body, which emits no code
  internal or private      parameter of a function that cannot take calldata from a caller
  does not compile         GasWise reports it as conditional; the oracle's rewrite fails
  parameter is written     GasWise rejects it; calldata is read-only
  not a power of two       an exponent literal such as 1e18
  line attribution         an oracle instance lies up to eight lines above (multi-line code)
  other                    none of these

    python3 exp5_fp_categories.py --oracle-run RUN --exp5 DIR
"""

import argparse
import collections
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from gaswise_core import GasWise  # noqa: E402

P2, P3, P4 = "inefficient_memory_usage", "post_increment", "potential_bitshift_optimization"
SPAN = re.compile(r"/\*.*?\*/|//[^\n]*|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'", re.S)
_CACHE, _WRITTEN = {}, {}


def written(path):
    """Lines of the parameters GasWise rejects because the function writes to them."""
    if path not in _WRITTEN:
        g = GasWise()
        g.analyze_file(path)
        _WRITTEN[path] = {int(d["line"]) for d in g.rejected if d["pattern"] == P2}
    return _WRITTEN[path]


def info(path):
    if path not in _CACHE:
        src = open(path, encoding="utf-8", errors="replace").read()
        lines, off = src.splitlines(True), [0]
        for x in lines:
            off.append(off[-1] + len(x))
        _CACHE[path] = (src, lines, off, [(m.start(), m.end()) for m in SPAN.finditer(src)])
    return _CACHE[path]


def not_code(path, ln):
    src, lines, off, spans = info(path)
    if not 1 <= ln <= len(lines):
        return False
    chars = [i for i in range(off[ln - 1], off[ln]) if not src[i].isspace()]
    return bool(chars) and all(any(s <= i < e for s, e in spans) for i in chars)


def signature(path, ln):
    """Text of the function header around line ln."""
    lines = info(path)[1]
    i = ln - 1
    while i > 0 and i > ln - 15 and not re.search(r"\bfunction\b", lines[i]):
        i -= 1
    j = ln - 1
    while j < len(lines) - 1 and j < ln + 15 and not re.search(r"[{;]", lines[j]):
        j += 1
    return "".join(lines[i:j + 1])


def category(path, pattern, ln, gaswise, near):
    lines = info(path)[1]
    if not_code(path, ln):
        return "comment or string"
    if pattern == P3:
        return "other" if ln in gaswise else "value used"
    if pattern == P2:
        sig = signature(path, ln)
        if "{" not in sig:
            return "no body"
        if re.search(r"\b(internal|private)\b", sig.split("{")[0]):
            return "internal or private"
        if ln in gaswise:
            return "does not compile"
        if ln in written(path):
            return "parameter is written"
    if pattern == P4 and re.search(r"\b\d+e\d+\b", lines[ln - 1] if ln <= len(lines) else ""):
        return "not a power of two"
    return "line attribution" if near else "other"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--oracle-run", required=True)
    ap.add_argument("--exp5", required=True)
    a = ap.parse_args()
    res = json.load(open(os.path.join(a.exp5, "checkpoint.json")))
    truth = collections.defaultdict(set)
    for r in csv.DictReader(open(os.path.join(a.oracle_run, "comparison.csv"))):
        if r["kind"] == "inst" and int(r["oracle"] or 0) > 0 and \
                r["pattern"] != "inefficient_storage_slots":
            truth[(r["file"], r["pattern"])].add(int(r["key"]))
    out, others = collections.defaultdict(collections.Counter), []
    for tool in ("solhint", "4naly3er"):
        for path, r in sorted(res.items()):
            if not r.get(tool, {}).get("ok"):
                continue
            for p in (P2, P3, P4):
                want = truth[(path, p)]
                for ln in r[tool]["lines"].get(p, []):
                    if ln in want:
                        continue
                    c = category(path, p, ln, set(r["GasWise"]["lines"].get(p, [])),
                                 any(0 < ln - t <= 8 for t in want))
                    out["%s: %s" % (tool, p)][c] += 1
                    if c == "other":
                        others.append("%s %s %s:%d" % (tool, p, os.path.basename(path), ln))
    md = ["| Tool and pattern | False positives | Categories |", "|---|---|---|"]
    for k, c in out.items():
        md.append("| %s | %d | %s |" % (k, sum(c.values()), "; ".join(
            "%s %d" % kv for kv in c.most_common())))
    md += ["", "Other:", ""] + ["- " + x for x in others]
    print("\n".join(md))
    json.dump(out, open(os.path.join(a.exp5, "fp_categories.json"), "w"), indent=1)
    open(os.path.join(a.exp5, "fp_categories.md"), "w").write("\n".join(md) + "\n")


if __name__ == "__main__":
    main()
