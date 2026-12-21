#!/usr/bin/env python3
"""
Measure the per-iteration gas cost of the `i++` -> `unchecked { ++i; }` rewrite.

Motivation
----------
The earlier implementation used an unsourced constant of 17 gas for the Post
Increment pattern. This script measures the saving directly; the result, 5 gas
per iteration, is the constant used in gaswise_core.PATTERN_SAVINGS.

Method
------
Contracts are identical in every respect except the loop increment form. The
loop body is identical and `unchecked` in every variant, so the only difference
in emitted code is the increment itself. Gas is measured at several loop counts
and the per-iteration cost is taken as the slope of gas vs. n, which cancels all
constant overhead (intrinsic cost, calldata, dispatch, memory expansion).

Four variants isolate the two effects the rewrite conflates:
    A  i++                (checked,   post-increment)
    B  ++i                (checked,   pre-increment)
    C  unchecked { ++i; } (unchecked, pre-increment)   <- the recommended form
    D  unchecked { i++; } (unchecked, post-increment)

    A - B  = the post -> pre effect
    B - C  = the checked -> unchecked effect
    A - C  = the combined saving the paper claims

Requirements
------------
    npm install solc@0.8.26
    npm install --prefix solc_076 solc@0.7.6
    pip install pyrevm

Run:
    python3 measure_post_increment.py
"""

import json
import os
import subprocess
import sys
from pathlib import Path

try:
    from pyrevm import EVM, AccountInfo
except ImportError:
    sys.exit("pip install pyrevm")

HERE = Path(__file__).resolve().parent
DEPLOYER = "0x1000000000000000000000000000000000000001"
COUNTS = [0, 100, 500, 1000, 2000]

BODY = "unchecked { s += 1; }"

VARIANTS_08 = {
    "A_checked_post":   f"for (uint256 i = 0; i < n; i++) {{ {BODY} }}",
    "B_checked_pre":    f"for (uint256 i = 0; i < n; ++i) {{ {BODY} }}",
    "C_unchecked_pre":  f"for (uint256 i = 0; i < n; ) {{ {BODY} unchecked {{ ++i; }} }}",
    "D_unchecked_post": f"for (uint256 i = 0; i < n; ) {{ {BODY} unchecked {{ i++; }} }}",
}

# Pre-0.8 has no automatic overflow check and no `unchecked` block, so only the
# post -> pre effect can be expressed there.
VARIANTS_07 = {
    "A_post": "for (uint256 i = 0; i < n; i++) { s += 1; }",
    "B_pre":  "for (uint256 i = 0; i < n; ++i) { s += 1; }",
}

# Loop counter held in storage rather than in a local.
VARIANTS_STORAGE = {
    "S_post": "for (i = 0; i < n; i++) { unchecked { s += 1; } }",
    "S_pre":  "for (i = 0; i < n; ) { unchecked { s += 1; ++i; } }",
}


def build_source(pragma, variants, storage=False):
    src = f"// SPDX-License-Identifier: MIT\npragma solidity {pragma};\n"
    for name, loop in variants.items():
        decl = "uint256 public i;" if storage else ""
        mut = "" if storage else "pure "
        src += (
            f"contract {name} {{ {decl} "
            f"function run(uint256 n) external {mut}returns (uint256) "
            f"{{ uint256 s; {loop} return s; }} }}\n"
        )
    return src


def compile_source(src, solc_pkg, optimize):
    """Compile via the npm solc package; returns {contract: {bytecode, selector}}."""
    settings = {
        "optimizer": {"enabled": bool(optimize), "runs": 200},
        "outputSelection": {"*": {"*": ["evm.bytecode.object", "evm.methodIdentifiers"]}},
    }
    std_input = {
        "language": "Solidity",
        "sources": {"a.sol": {"content": src}},
        "settings": settings,
    }
    (HERE / "_in.json").write_text(json.dumps(std_input))
    js = (
        f"const solc=require({solc_pkg!r});"
        f"const fs=require('fs');"
        f"fs.writeFileSync({str(HERE / '_out.json')!r},"
        f"solc.compile(fs.readFileSync({str(HERE / '_in.json')!r},'utf8')));"
    )
    r = subprocess.run(["node", "-e", js], cwd=HERE, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(r.stderr[:2000])
    out = json.loads((HERE / "_out.json").read_text())
    errs = [e for e in out.get("errors", []) if e["severity"] == "error"]
    if errs:
        sys.exit(errs)
    built = {}
    for _, contracts in out["contracts"].items():
        for cname, c in contracts.items():
            built[cname] = {
                "bytecode": c["evm"]["bytecode"]["object"],
                "selector": [v for k, v in c["evm"]["methodIdentifiers"].items()
                             if k.startswith("run(")][0],
            }
    return built


def gas_used(bytecode_hex, selector, n):
    evm = EVM()
    evm.insert_account_info(DEPLOYER, AccountInfo(balance=10 ** 20))
    addr = evm.deploy(DEPLOYER, bytes.fromhex(bytecode_hex))
    evm.message_call(DEPLOYER, addr, calldata=bytes.fromhex(selector + f"{n:064x}"))
    return evm.result.gas_used


def per_iteration(entry):
    """Least-squares slope of gas vs. loop count."""
    pts = [(n, gas_used(entry["bytecode"], entry["selector"], n)) for n in COUNTS]
    mx = sum(x for x, _ in pts) / len(pts)
    my = sum(y for _, y in pts) / len(pts)
    num = sum((x - mx) * (y - my) for x, y in pts)
    den = sum((x - mx) ** 2 for x, _ in pts)
    return num / den, pts


def report(title, src, solc_pkg, variants, labels, deltas):
    print("\n" + "=" * 72)
    print(title)
    print("=" * 72)
    for opt in (False, True):
        built = compile_source(src, solc_pkg, opt)
        slopes = {name: per_iteration(built[name])[0] for name in variants}
        print(f"\n  optimizer {'ON (200 runs)' if opt else 'OFF'} "
              f"— gas per loop iteration")
        for name in variants:
            print(f"    {labels[name]:<36} {slopes[name]:8.2f}")
        for desc, (a, b) in deltas.items():
            print(f"    -> {desc:<33} {slopes[a] - slopes[b]:8.2f} gas")


def main():
    report(
        "solc 0.8.26 — local loop counter",
        build_source("0.8.26", VARIANTS_08),
        "solc",
        list(VARIANTS_08),
        {
            "A_checked_post":   "i++            (checked,   post)",
            "B_checked_pre":    "++i            (checked,   pre)",
            "C_unchecked_pre":  "unchecked{++i} (unchecked, pre)",
            "D_unchecked_post": "unchecked{i++} (unchecked, post)",
        },
        {
            "post -> pre effect:":          ("A_checked_post", "B_checked_pre"),
            "checked -> unchecked effect:": ("B_checked_pre", "C_unchecked_pre"),
            "COMBINED (paper's rewrite):":  ("A_checked_post", "C_unchecked_pre"),
        },
    )

    report(
        "solc 0.7.6 — local loop counter (no automatic overflow check exists)",
        build_source("0.7.6", VARIANTS_07),
        os.environ.get("SOLC_076", str(HERE / "solc_076" / "node_modules" / "solc")),
        list(VARIANTS_07),
        {"A_post": "i++ (post)", "B_pre": "++i (pre)"},
        {"post -> pre effect:": ("A_post", "B_pre")},
    )

    report(
        "solc 0.8.26 — loop counter held in STORAGE",
        build_source("0.8.26", VARIANTS_STORAGE, storage=True),
        "solc",
        list(VARIANTS_STORAGE),
        {"S_post": "i++ (checked, post, storage)",
         "S_pre":  "unchecked{++i} (storage)"},
        {"COMBINED (paper's rewrite):": ("S_post", "S_pre")},
    )

    # Is the executable code of checked vs unchecked ++i actually different?
    built = compile_source(build_source("0.8.26", VARIANTS_08), "solc", False)
    b = built["B_checked_pre"]["bytecode"]
    c = built["C_unchecked_pre"]["bytecode"]
    # strip the trailing CBOR metadata (differs because the source text differs)
    def strip_meta(h):
        raw = bytes.fromhex(h)
        n = int.from_bytes(raw[-2:], "big")
        return raw[:-(n + 2)].hex()
    print("\n" + "=" * 72)
    print("Executable code: checked `++i` vs `unchecked { ++i; }` (metadata stripped)")
    print("=" * 72)
    print(f"  identical: {strip_meta(b) == strip_meta(c)}")

    for f in ("_in.json", "_out.json"):
        (HERE / f).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
