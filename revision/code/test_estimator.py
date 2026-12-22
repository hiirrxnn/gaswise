"""
Tests of the execution contexts GasWise extracts and of the estimates looked up for them.

    python3 test_estimator.py

Each case is a contract small enough to check by hand. Expected savings are read from
calibration/calibration.json, so the tests state which measurement must be used, not its value.
"""

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from estimator import Estimator  # noqa: E402
from gaswise_core import GasWise  # noqa: E402

P2, P3, P4, P6 = ("inefficient_memory_usage", "post_increment",
                  "potential_bitshift_optimization", "inefficient_storage_slots")
FAILED, CHECKS = [], [0]


def check(name, got, want):
    CHECKS[0] += 1
    if got != want:
        FAILED.append("%s: expected %r, got %r" % (name, want, got))


def analyse(source):
    g = GasWise()
    with tempfile.NamedTemporaryFile("w", suffix=".sol", delete=False) as fh:
        fh.write(source)
    try:
        g.analyze_file(fh.name)
    finally:
        os.unlink(fh.name)
    return g


def dets(g, pattern):
    return [d for d in g.detections if d["pattern"] == pattern]


E = Estimator()
MEASURED = {(r["pattern"], r["scenario"], r["solc"], r["optimizer"]): r["saving"]
            for r in json.load(open(os.path.join(HERE, "calibration", "calibration.json")))
            if r["fork"] == "CANCUN" and (r.get("evm_target") or "(default)").endswith("(default)")}


def measured(pattern, scenario, solc="0.8.26", opt=False):
    return MEASURED[(pattern, scenario, solc, opt)]


BOTH = "initialise both co-located variables (zero->nonzero)"
APART = "first write of one variable, neighbour already set (zero->nonzero)"

# ------------------------------------------------------------------ storage-slot packing
g = analyse("""pragma solidity ^0.8.20;
contract A { address owner = address(1); uint256 x; bool on = true; uint256 y; }""")
d = dets(g, P6)
check("initial values: one slot saved", len(d), 1)
check("initial values are written at deployment", d[0]["features"]["co_written_init"], True)
check("initial values: estimate", E.estimate(d[0], solc="0.8.26")["one_time"], measured(P6, BOTH))

g = analyse("""pragma solidity ^0.8.20;
contract A { address owner; uint256 x; bool open; uint256 y;
  constructor() { owner = msg.sender; } function start() external { open = true; } }""")
f = dets(g, P6)[0]["features"]
check("set later beside a set neighbour", (f["co_written_init"], f["co_set_apart"]), (False, True))
check("set later: estimate", E.estimate(dets(g, P6)[0], solc="0.8.26")["one_time"],
      measured(P6, APART))

g = analyse("""pragma solidity ^0.8.20;
contract O { address owner; address next; uint96 pad; constructor() { owner = msg.sender; }
  function propose(address n) external { next = n; } }
contract A is O { uint64 fee = 3; uint256 x; bool on = true; }""")
f = [x["features"] for x in dets(g, P6) if x["contract"] == "A"]
check("the last inherited slot is full: own variables share a new slot",
      [x["co_written_init"] for x in f], [True])

g = analyse("""pragma solidity ^0.8.20;
contract O { address owner; constructor() { owner = msg.sender; } }
contract A is O { uint256 x; bool on = true; }""")
f = [x["features"] for x in dets(g, P6) if x["contract"] == "A"]
check("own variables may join the last inherited slot",
      [x["co_written_init"] for x in f], [True])

g = analyse("""pragma solidity ^0.4.24;
contract O { address owner; address next; function O() public { owner = msg.sender; }
  function propose(address n) public { next = n; } }
contract A is O { uint256 x; uint8 d = 18; uint256 y; }""")
f = [x for x in dets(g, P6) if x["contract"] == "A"]
check("first write in an inherited function counts", f and f[0]["features"]["co_set_apart"], True)

g = analyse("""pragma solidity ^0.8.20;
contract A { enum S { Off, On } address o = address(1); uint256 x; S s = S.Off; uint256 y; }""")
check("the first member of an enum is zero", dets(g, P6)[0]["features"]["co_written_init"], False)

g = analyse("""pragma solidity ^0.8.20;
contract A { address o = address(1); uint8 a = 1; uint256 x; uint64 b = 2; uint64 c = 3;
  uint256 y; bool d; function go() external { d = true; } }""")
f = dets(g, P6)
check("separating present neighbours is not a saving at deployment",
      [x["features"]["co_written_init"] for x in f], [False] * len(f))

g = analyse("""pragma solidity ^0.8.20;
contract A { address o; uint256 x; bool b; uint256 y;
  function r() external view returns (bool) { return b; }
  function s() external { if (b) { x = 1; } b = false; } }""")
f = dets(g, P6)[0]["features"]
check("accesses to a moved variable", (f["moved_reads"], f["moved_writes"]), (2, 1))
check("no extra code without the optimizer", E.estimate(dets(g, P6)[0], solc="0.8.26")["code_cost"],
      0)
check("extra code with the optimizer costs gas",
      E.estimate(dets(g, P6)[0], solc="0.8.26", optimizer=True)["code_cost"] > 0, True)
check("clearing loses the refund", E.estimate(dets(g, P6)[0], solc="0.8.26")["low"] < 0, True)

# ------------------------------------------------------------------ memory to calldata
g = analyse("""pragma solidity ^0.8.20;
contract A { string base; uint256 s; enum M { X, Y }
  function a(address[] memory v) external { for (uint i = 0; i < v.length; ++i) { s += uint160(v[i]); } }
  function b(uint256[] memory v) external { s = v[0] + v[1]; }
  function c(string memory v) external { base = v; }
  function d(M[] memory v) external { s = v.length; } }""")
f = {x["snippet"]: x["features"] for x in dets(g, P2)}
check("address elements are validated on every read", f["address[]memoryv"]["kind"], "validated")
check("enum elements too", f["M[]memoryv"]["kind"], "validated")
check("two reads of an element", f["uint256[]memoryv"]["element_reads"], 2)
check("byte string copied to storage", f["stringmemoryv"]["stored"], True)
x = next(x for x in dets(g, P2) if x["snippet"] == "stringmemoryv")
check("copied to storage: scenario", E.estimate(x, solc="0.8.26")["scenario"],
      "bytes param, function copies it to storage")

# ------------------------------------------------------------------ post increment
g = analyse("""pragma solidity ^0.8.20;
contract A { uint256 n;
  function a(uint256 k) external { for (uint256 i = 0; i < k; i++) { n = i; } }
  function b(uint256 k) external { while (k > 0) { unchecked { k--; } } }
  function c(uint256 k) external returns (uint256 d) { while (k > 0) { d++; k /= 10; } }
  function e() external { n++; } }""")
f = {x["snippet"]: E.estimate(x, solc="0.8.26", optimizer=True) for x in dets(g, P3)}
check("loop update", f["i++"]["scenario"], "local loop counter")
check("unchecked block", f["k--"]["scenario"], "local counter, unchecked")
check("unchecked, optimizer on: nothing to save", f["k--"]["value"], 0.0)
check("statement", f["d++"]["scenario"], "local counter, separate statement")
check("storage counter", f["n++"]["scenario"], "storage loop counter")

# ------------------------------------------------------------------ bit shifting
g = analyse("""pragma solidity ^0.4.24;
contract A { function add(uint256 a, uint256 b) internal pure returns (uint256) { return a + b; }
  function f(uint256 x, uint256 z) public pure returns (uint256) { return add(x / z, z) / 2; }
  function h(uint256 x) public pure returns (uint256) { return uint256(x) / 2; } }""")
f = {x["snippet"]: E.estimate(x, solc="0.4.26", optimizer=True) for x in dets(g, P4)}
check("shift of a computed operand", [v["scenario"] for k, v in f.items() if "add" in k],
      ["x/2 -> x>>1, unchecked/wrapping, operand computed by a call"])
check("a type conversion is not a call", [v["scenario"] for k, v in f.items() if "add" not in k],
      ["x/2 -> x>>1, unchecked/wrapping"])
check("without shift opcodes the rewrite costs gas",
      all(v["value"] < 0 for v in f.values()), True)

# ------------------------------------------------------------------ units and ranges
for g_ in (g,):
    for x in g_.detections:
        e = E.estimate(x, g_.version_range)
        check("range contains the value: " + x["snippet"][:30],
              e["low"] <= e["value"] <= e["high"], True)

print("%d checks" % CHECKS[0])
if FAILED:
    print("FAILURES:\n  " + "\n  ".join(FAILED))
    sys.exit(1)
print("ALL PASS")
