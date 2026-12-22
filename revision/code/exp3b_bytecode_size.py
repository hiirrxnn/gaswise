#!/usr/bin/env python3
"""
Bytecode sizes before and after each rewrite (paper Table 5).

The matched pairs are the examples of the paper's figures, with exactly the rewrite GasWise
suggests (i++ -> ++i, x*2 -> x<<1; no added `unchecked` or assembly). Sizes are the lengths of
evm.bytecode.object and evm.deployedBytecode.object, without the metadata trailer.

    SOLC_DIR=/path/to/solc-binaries python3 exp3b_bytecode_size.py [--solc 0.8.26] [--out DIR]
"""

import argparse
import json
import os
import subprocess

SOLC_DIR = os.environ.get("SOLC_DIR", "/home/user/solc")
H = "// SPDX-License-Identifier: MIT\npragma solidity ^0.8.0;\n"

CTOR = "contract C { address public owner; constructor() %s{ owner = msg.sender; } }"
DATA = ("contract C { function process(bytes %s inputData) external pure returns (uint256) "
        "{ uint256 length = inputData.length; return length; } }")
LOOP = """contract C {
  uint256[] private _arr = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];
  function getVal() public view returns (uint256) {
    uint256[] memory arr = _arr; uint length = arr.length; uint256 sum = 0;
    for (uint i = 0; i < length; %s) { sum += arr[i]; }
    return sum; } }"""
MATH = """contract C {
  function multiplyByTwo(uint256 x) public pure returns (uint256) { return x %s; }
  function divideByTwo(uint256 x) public pure returns (uint256) { return x %s; } }"""
CLEAR = """contract C { uint256 public sessionId; event Closed(uint256 id);
  function close() public { emit Closed(sessionId); %s; } }"""
PACK = """contract C { %s
  function set(uint128 x, uint256 y, uint128 z) external { a = x; b = y; c = z; } }"""

PAIRS = [
    (1, "non-payable -> payable constructor", CTOR % "", CTOR % "payable "),
    (2, "memory -> calldata", DATA % "memory", DATA % "calldata"),
    (3, "i++ -> ++i", LOOP % "i++", LOOP % "++i"),
    (4, "x*2, x/2 -> x<<1, x>>1", MATH % ("* 2", "/ 2"), MATH % ("<< 1", ">> 1")),
    (5, "x = 0 -> delete x", CLEAR % "sessionId = 0", CLEAR % "delete sessionId"),
    (6, "storage-slot packing", PACK % "uint128 public a; uint256 public b; uint128 public c;",
     PACK % "uint256 public b; uint128 public a; uint128 public c;"),
]


def sizes(src, version, optimize):
    inp = {"language": "Solidity", "sources": {"c.sol": {"content": H + src}},
           "settings": {"optimizer": {"enabled": optimize, "runs": 200},
                        "metadata": {"appendCBOR": False, "bytecodeHash": "none"},
                        "outputSelection": {"*": {"*": ["evm.bytecode.object",
                                                        "evm.deployedBytecode.object"]}}}}
    r = subprocess.run([os.path.join(SOLC_DIR, "solc-" + version), "--standard-json"],
                       input=json.dumps(inp), capture_output=True, text=True, check=True)
    out = json.loads(r.stdout)
    errors = [e["message"] for e in out.get("errors", []) if e["severity"] == "error"]
    assert not errors, errors
    c = out["contracts"]["c.sol"]["C"]["evm"]
    return len(c["bytecode"]["object"]) // 2, len(c["deployedBytecode"]["object"]) // 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--solc", default="0.8.26")
    ap.add_argument("--out")
    a = ap.parse_args()
    rows = []
    for p, name, before, after in PAIRS:
        for opt in (False, True):
            b, c = sizes(before, a.solc, opt), sizes(after, a.solc, opt)
            rows.append({"pattern": p, "transformation": name, "solc": a.solc, "optimizer": opt,
                         "creation_before": b[0], "creation_after": c[0],
                         "runtime_before": b[1], "runtime_after": c[1]})
    md = ["# Bytecode size before and after each rewrite, solc %s" % a.solc, "",
          "| Pattern | Transformation | Optimizer | Creation (B) | Change | Runtime (B) | Change |",
          "|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append("| %d | %s | %s | %d -> %d | %+d | %d -> %d | %+d |" % (
            r["pattern"], r["transformation"], "on" if r["optimizer"] else "off",
            r["creation_before"], r["creation_after"], r["creation_after"] - r["creation_before"],
            r["runtime_before"], r["runtime_after"], r["runtime_after"] - r["runtime_before"]))
    print("\n".join(md))
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        json.dump(rows, open(os.path.join(a.out, "bytecode_size.json"), "w"), indent=1)
        open(os.path.join(a.out, "bytecode_size.md"), "w").write("\n".join(md) + "\n")


if __name__ == "__main__":
    main()
