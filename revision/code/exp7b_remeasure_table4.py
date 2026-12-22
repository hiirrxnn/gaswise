#!/usr/bin/env python3
"""
Re-measurement of the seven contracts of the submitted Table 4 (RQ3).

The submitted values were read by hand in Remix. This script repeats the seven measurements with
the rewrite the paper describes for each pattern, the optimizer off and the Shanghai fork:
non-payable -> payable constructor, i++ -> ++i, x = 0 -> delete x, and reordering of the state
variables. Files pinned to a compiler older than 0.4.26 are compiled with that compiler if it is
in $SOLC_DIR (0.4.18 and 0.4.11 are in the official GitHub releases of Solidity).

Usage:  SOLC_DIR=... python3 exp7b_remeasure_table4.py --corpus HISTORICAL --out DIR
"""

import argparse
import glob
import json
import os
import re

import exp7_validate_estimates as E

ROWS = [  # file, pattern, occurrences / estimate / measured saving / cost type as submitted
    ("587.sol", E.P1, 2, 400, 193, "Deployment"), ("6811.sol", E.P1, 2, 400, 210, "Deployment"),
    ("33501.sol", E.P3, 14, 70, 1022, "Deployment"),
    ("571.sol", E.P3, 13, 65, 4329, "Deployment"),
    ("31565.sol", "gas_refund", 4, 19200, 19393, "Execution"),
    ("1654.sol", E.P6, 1, 20000, 20980, "Deployment"),
    ("1155.sol", E.P6, 1, 20000, 20759, "Deployment")]
SWARM = re.compile(r"a165627a7a72305820[0-9a-f]{64}0029")


def clear_saving(build, version):
    """Gas saved per clear of a nonzero mapping element by `delete m[a]` instead of `m[a] = 0`,
    the statement of 31565.sol, whose functions need an elaborate state to be called."""
    src = ("pragma solidity ^0.4.11;\ncontract C { mapping(address => uint256) m;\n"
           "function set(address a) public { m[a] = 5; }\n"
           "function clear(address a) public { %s; } }")
    used = []
    for stmt in ("m[a] = 0", "delete m[a]"):
        c = build(src % stmt, version, False)[0]["contracts"]["c.sol"]["C"]
        node = E.Node("SHANGHAI")
        try:
            to = node.send({"data": "0x" + c["evm"]["bytecode"]["object"]})["contractAddress"]
            for f in ("set(address)", "clear(address)"):
                r = node.send({"to": to, "data": "0x" + c["evm"]["methodIdentifiers"][f] +
                               "11" * 32})
                assert r["status"] == "0x1"
            used.append(int(r["gasUsed"], 16))
        finally:
            node.close()
    return used[0] - used[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    real_build = E.build

    def build(src, version, optimize, want_ast=False):
        # documentation comments with a wrong @param are an error; make them ordinary comments
        src = src.replace("/**", "/* ").replace("///", "// ")
        return real_build(src, version, optimize, want_ast)
    E.build = build
    out = []
    for name, pattern, occ, est, meas, kind in ROWS:
        path = glob.glob(os.path.join(a.corpus, "**", name), recursive=True)[0]
        src = open(path, encoding="utf-8", errors="replace").read()
        rec = {"file": name, "pattern": pattern, "submitted_occurrences": occ, "cost": kind,
               "submitted_estimate": est, "submitted_measured": meas, "results": []}
        specs = re.findall(r"pragma\s+solidity\s+([^;]+);", src)
        vs = [v for v in E.O.available_versions() if all(E.O._satisfies(v, s) for s in specs)]
        version = "%d.%d.%d" % vs[0]
        rec["solc"] = version
        if pattern == "gas_refund":
            new = re.sub(r"(?m)^(\s*)([A-Za-z_][\w\[\].]*)\s*=\s*0\s*;", r"\1delete \2;", src)
            rec["lines_changed"] = sum(x != y for x, y in zip(src.split("\n"), new.split("\n")))
            b, e1 = build(src, version, False)
            c, e2 = build(new, version, False)
            assert not e1 and not e2, (e1, e2)
            rec["saving_per_clear"] = clear_saving(build, version)
            for cn, x in b["contracts"]["c.sol"].items():
                y = c["contracts"]["c.sol"][cn]
                bx, by = (SWARM.sub("", z["evm"]["bytecode"]["object"]) for z in (x, y))
                if bx and x["evm"]["bytecode"]["object"]:
                    rec["results"].append({"contract": cn, "tx": "any", "measured":
                                           0 if bx == by else None,
                                           "note": "identical bytecode" if bx == by
                                           else "bytecode differs"})
        else:
            ast_version = version
            if version != "0.4.26":
                # 0.4.11 has no compact syntax tree: place the edits with 0.4.26, then compile
                # both versions with the pinned compiler
                ast_version = "0.4.26"
                src = re.sub(r"pragma\s+solidity\s+([\d.]+)\s*;", r"pragma solidity ^\1;", src)
            tmp = os.path.join(a.out, "_" + name)
            os.makedirs(a.out, exist_ok=True)
            open(tmp, "w").write(src)
            E.pick = lambda _s, v=ast_version: (v, "SHANGHAI")
            rows, info = E.analyse(tmp)
            os.remove(tmp)
            rec["measured_with"] = ast_version
            if info.get("skipped"):
                rec["note"] = info["skipped"]
            for r in rows:
                if r["pattern"] == pattern and r["optimizer"] == "off" and \
                        r["status"] == "ok" and (r["tx"] == "deployment" or r.get("executions") or
                                                 (pattern == E.P6 and abs(r["measured"]) > 0)):
                    rec["results"].append({k: r.get(k) for k in (
                        "contract", "tx", "profile", "executions", "measured", "estimate")})
        out.append(rec)
        print(json.dumps(rec, indent=1)[:1800], flush=True)
    json.dump(out, open(os.path.join(a.out, "table4_remeasured.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
