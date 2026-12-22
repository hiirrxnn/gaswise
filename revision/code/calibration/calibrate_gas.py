#!/usr/bin/env python3
"""
Context-aware calibration of GasWise's per-pattern gas savings.

The submitted version attached one fixed constant to each pattern. This harness instead MEASURES
the saving of every rewrite on a real EVM (anvil/revm) for each combination of

    compiler version   solc 0.4.26, 0.5.17, 0.6.12, 0.7.6, 0.8.20, 0.8.26, 0.8.30
    optimizer          off / on (200 runs)
    EVM revision       Berlin, London, Shanghai, Cancun, Prague
    storage state      zero->nonzero, nonzero->nonzero, nonzero->zero; cold / warm slots
    execution shape    loop trip count, calldata size, which variables a call touches

using matched before/after contracts that differ only in the rewritten construct. Savings that
scale with an execution quantity are measured as the least-squares slope against that quantity
(gas per loop iteration, per calldata word), which cancels every constant overhead; the fit's
maximum residual is recorded so linearity is checked rather than assumed.

Output: calibration.json (one record per pattern x scenario x context) consumed by
gaswise_estimator.py, and calibration.md (human-readable tables).

Execution uses anvil (Foundry), one node per hard fork, so every call is a separately mined
transaction with its own receipt: EIP-2200/2929 "original value" and warm/cold bookkeeping reset
between transactions exactly as on mainnet, and receipt gasUsed is net of the capped refund.
(An in-process EVM that keeps one journal across calls would merge them into one transaction
and misprice every storage write after the first.)

Requirements: anvil on $PATH or in $ANVIL; native solc binaries in $SOLC_DIR named
solc-<version> (official static builds from github.com/ethereum/solidity/releases).
"""

import itertools
import json
import multiprocessing
import os
import subprocess
import sys
from pathlib import Path

import atexit
import socket
import time
import urllib.request

HERE = Path(__file__).resolve().parent
SOLC_DIR = Path(os.environ.get("SOLC_DIR", "/home/user/solc"))
VERSIONS = ["0.4.26", "0.5.17", "0.6.12", "0.7.6", "0.8.20", "0.8.26", "0.8.30"]
FORKS = ["BERLIN", "LONDON", "SHANGHAI", "CANCUN", "PRAGUE"]
DEPLOYER = "0x1000000000000000000000000000000000000001"
GAS_LIMIT = 30_000_000


def vt(v):
    return tuple(int(x) for x in v.split("."))


# ---------------------------------------------------------------------------
# compilation
# ---------------------------------------------------------------------------

_cache = {}


def compile_src(src, version, optimize, evm_version=None):
    key = (src, version, optimize, evm_version)
    if key in _cache:
        return _cache[key]
    settings = {"optimizer": {"enabled": bool(optimize), "runs": 200},
                "outputSelection": {"*": {"*": ["evm.bytecode.object", "evm.methodIdentifiers",
                                                "evm.deployedBytecode.object"]}}}
    if evm_version:
        settings["evmVersion"] = evm_version
    inp = {"language": "Solidity", "sources": {"a.sol": {"content": src}}, "settings": settings}
    r = subprocess.run([str(SOLC_DIR / ("solc-" + version)), "--standard-json"],
                       input=json.dumps(inp), capture_output=True, text=True)
    out = json.loads(r.stdout)
    errs = [e for e in out.get("errors", []) if e["severity"] == "error"]
    if errs:
        raise RuntimeError("solc %s: %s" % (version, errs[0]["formattedMessage"][:400]))
    built = {}
    for cname, c in out["contracts"]["a.sol"].items():
        built[cname] = {"bytecode": c["evm"]["bytecode"]["object"],
                        "runtime": c["evm"]["deployedBytecode"]["object"],
                        "methods": c["evm"]["methodIdentifiers"]}
    _cache[key] = built
    return built


def default_evm_version(version):
    """The evmVersion each compiler targets by default (what a developer gets without
    setting it). Recorded so results can be read per compiler default."""
    v = vt(version)
    if v < (0, 5, 5):
        return "byzantium"
    if v < (0, 5, 14):
        return "petersburg"
    if v < (0, 8, 5):
        return "istanbul"
    if v < (0, 8, 7):
        return "berlin"
    if v < (0, 8, 18):
        return "london"
    if v < (0, 8, 20):
        return "paris"
    if v < (0, 8, 25):
        return "shanghai"
    if v < (0, 8, 30):
        return "cancun"
    return "prague"


def fork_ok(version, fork):
    """A fork can execute code from this compiler's default target (PUSH0 from 0.8.20,
    MCOPY/TSTORE from 0.8.25 are only used when the source needs them)."""
    order = FORKS
    need = {"shanghai": "SHANGHAI", "cancun": "CANCUN", "prague": "PRAGUE"}.get(
        default_evm_version(version))
    return need is None or order.index(fork) >= order.index(need)


# ---------------------------------------------------------------------------
# execution
# ---------------------------------------------------------------------------

def abi_word(n):
    return "%064x" % n


ANVIL = os.environ.get("ANVIL", "/home/user/foundry/anvil")
_nodes, _procs = {}, []


def _free_port():
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        return so.getsockname()[1]


def _node(fork):
    if fork in _nodes:
        return _nodes[fork]
    port = _free_port()
    proc = subprocess.Popen([ANVIL, "--hardfork", fork.lower(), "--port", str(port),
                             "--gas-limit", str(GAS_LIMIT), "--base-fee", "0",
                             "--gas-price", "0", "--code-size-limit", "100000",
                             "--silent"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    atexit.register(proc.terminate)
    _procs.append(proc)
    url = "http://127.0.0.1:%d" % port
    for _ in range(200):
        try:
            _rpc(url, "eth_chainId", [])
            break
        except OSError:
            time.sleep(0.05)
    acct = _rpc(url, "eth_accounts", [])[0]
    _nodes[fork] = (url, acct)
    return _nodes[fork]


def _rpc(url, method, params):
    req = urllib.request.Request(url, data=json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(),
        headers={"Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    out = json.loads(opener.open(req, timeout=60).read())
    if "error" in out:
        raise RuntimeError("%s: %s" % (method, out["error"]))
    return out["result"]


class Chain:
    """A fresh view of the anvil node for `fork`. Every deploy/call is one mined transaction."""

    def __init__(self, fork):
        self.url, self.acct = _node(fork)

    def _send(self, tx):
        tx = dict(tx, **{"from": self.acct, "gas": hex(GAS_LIMIT), "gasPrice": "0x0"})
        h = _rpc(self.url, "eth_sendTransaction", [tx])
        r = None
        for _ in range(400):
            r = _rpc(self.url, "eth_getTransactionReceipt", [h])
            if r is not None:
                break
            time.sleep(0.005)
        if r is None or r["status"] != "0x1":
            raise RuntimeError("transaction reverted")
        return r

    def deploy(self, code_hex, value=0):
        r = self._send({"data": "0x" + code_hex, "value": hex(value)})
        return r["contractAddress"], int(r["gasUsed"], 16)

    def call(self, addr, data_hex):
        r = self._send({"to": addr, "data": "0x" + data_hex})
        return int(r["gasUsed"], 16)


def slope(points):
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    b = sum((x - mx) * (y - my) for x, y in points) / sum((x - mx) ** 2 for x in xs)
    a = my - b * mx
    resid = max(abs(y - (a + b * x)) for x, y in points)
    return b, a, resid


# ---------------------------------------------------------------------------
# scenario sources
# ---------------------------------------------------------------------------

def hdr(version):
    return "// SPDX-License-Identifier: MIT\npragma solidity %s;\n" % version


def uncheck(version, stmt):
    return ("unchecked { %s }" % stmt) if vt(version) >= (0, 8, 0) else stmt


def mem(version):
    return " memory" if vt(version) >= (0, 5, 0) else ""


def P1_constructor(version):
    """Deployment of the same contract with a non-payable vs payable constructor, standalone
    and as the most-derived contract of a two-level hierarchy (where only the derived
    constructor's payability matters)."""
    ctor = "constructor() public" if vt(version) < (0, 7, 0) else "constructor()"
    src = hdr(version) + """
contract Before { uint256 public x; %(c)s { x = 1; } }
contract After  { uint256 public x; %(c)s payable { x = 1; } }
contract Base   { uint256 public x; %(c)s { x = 1; } }
contract BaseP  { uint256 public x; %(c)s payable { x = 1; } }
contract DerivedBefore is Base  { uint256 public y; %(c)s { y = 2; } }
contract DerivedAfterLeaf is Base { uint256 public y; %(c)s payable { y = 2; } }
contract DerivedAfterBase is BaseP { uint256 public y; %(c)s { y = 2; } }
""" % {"c": ctor}
    return src


def P2_calldata(version, kind):
    if vt(version) < (0, 6, 9):
        # Before 0.6.9 external parameters MUST be calldata (0.5.0-0.6.8) or are implicitly so
        # (< 0.5.0): an external `memory` parameter does not compile, so there is no "before".
        return None
    # address[] stands for the element types the compiler validates on every calldata read
    # (address, bool, enums, contracts, integers and bytesN narrower than a word)
    t = {"bytes": "bytes", "uint[]": "uint256[]", "address[]": "address[]"}[kind]
    elem = {"bytes": "uint256(uint8(d[i]))", "uint[]": "uint256(d[i])",
            "address[]": "uint256(uint160(d[i]))"}[kind]
    loop = "uint256 s; for (uint256 i = 0; i < d.length; ++i) { s += %s; } return s;"
    fns = [("len", "return d.length;", " pure returns (uint256)"),
           ("sum", loop % elem, " pure returns (uint256)")]
    if kind == "bytes":
        fns.append(("store", "st = d;", ""))
    else:
        fns.append(("twice", loop % (elem + " + " + elem), " pure returns (uint256)"))
    src = hdr(version)
    for cname, loc in (("Before", "memory"), ("After", "calldata")):
        src += "contract %s {\n%s" % (cname, "    bytes st;\n" if kind == "bytes" else "")
        for name, body, mut in fns:
            src += "    function %s(%s %s d) external%s { %s }\n" % (name, t, loc, mut, body)
        src += "}\n"
    return src


def P3_postinc(version, where):
    if where == "local":
        loop_b = "for (uint256 i = 0; i < n; i++) { %s }" % uncheck(version, "s += 1;")
        loop_a = "for (uint256 i = 0; i < n; ++i) { %s }" % uncheck(version, "s += 1;")
        decl, mut = "", " pure"
    elif where == "statement":
        # e.g. `digits++;` in a loop body: the compiler keeps the overflow check there
        loop_b = "uint256 c; for (uint256 i = 0; i < n; ++i) { c++; %s }" % uncheck(version, "s += c;")
        loop_a = "uint256 c; for (uint256 i = 0; i < n; ++i) { ++c; %s }" % uncheck(version, "s += c;")
        decl, mut = "", " pure"
    elif where.startswith("unchecked"):
        # `unchecked { c++; }`, e.g. the owner search of ERC721A: no overflow check to begin with
        if vt(version) < (0, 8, 0):
            return None                          # every increment wraps: same as the cases above
        var = "c" if where == "unchecked local" else "i"
        init = "uint256 c; " if var == "c" else ""
        loop_b = init + "for (uint256 j = 0; j < n; ++j) { unchecked { %s++; s += 1; } }" % var
        loop_a = init + "for (uint256 j = 0; j < n; ++j) { unchecked { ++%s; s += 1; } }" % var
        decl, mut = ("", " pure") if var == "c" else ("uint256 public i;", "")
    else:
        loop_b = "for (i = 0; i < n; i++) { %s }" % uncheck(version, "s += 1;")
        loop_a = "for (i = 0; i < n; ++i) { %s }" % uncheck(version, "s += 1;")
        decl, mut = "uint256 public i;", ""
    pub = " public" if vt(version) < (0, 5, 0) else " external"
    return hdr(version) + """
contract Before { %(d)s function run(uint256 n)%(p)s%(m)s returns (uint256) { uint256 s; %(lb)s return s; } }
contract After  { %(d)s function run(uint256 n)%(p)s%(m)s returns (uint256) { uint256 s; %(la)s return s; } }
""" % {"d": decl, "m": mut, "lb": loop_b, "la": loop_a, "p": pub}


def P4_shift(version, op, checked, call=False):
    """Per-operation cost of x*2 vs x<<1 and x/2 vs x>>1 inside an identical loop; `call`: the
    operand is the result of an internal function, as in `add(x / z, z) / 2`."""
    if checked and vt(version) < (0, 8, 0):
        return None
    helper = "function h(uint256 v) internal pure returns (uint256) { if (v > 9) " \
        "{ return (v & 0xffff) + 1; } return v + 3; } " if call else ""
    if op == "mul":
        eb, ea = "x = x * 2 + c;", "x = (x << 1) + c;"
    else:
        eb, ea = "x = x / 2 + c;", "x = (x >> 1) + c;"
    if call:
        eb, ea = eb.replace("= x", "= h(x)"), ea.replace("(x ", "(h(x) ")
    wrap = (lambda s: s) if checked else (lambda s: uncheck(version, s))
    pub = " public" if vt(version) < (0, 5, 0) else " external"
    loop = "for (uint256 i = 0; i < n; ++i) { %s }"
    return hdr(version) + """
contract Before { %(h)sfunction run(uint256 n, uint256 x, uint256 c)%(p)s pure returns (uint256) { %(lb)s return x; } }
contract After  { %(h)sfunction run(uint256 n, uint256 x, uint256 c)%(p)s pure returns (uint256) { %(la)s return x; } }
""" % {"p": pub, "lb": loop % wrap(eb), "la": loop % wrap(ea), "h": helper}


def P5_reset(version):
    """Gas of a call that stops using a nonzero slot, with and without clearing it."""
    pub = " public" if vt(version) < (0, 5, 0) else " external"
    return hdr(version) + """
contract Before {
    uint256 public v; uint256 public pad;
    function set(uint256 a)%(p)s { v = a; }
    function closeWarm(uint256 k)%(p)s { pad = v + k; }          // reads v, leaves it set
    function closeCold(uint256 k)%(p)s { pad = k; }              // never touches v
}
contract After {
    uint256 public v; uint256 public pad;
    function set(uint256 a)%(p)s { v = a; }
    function closeWarm(uint256 k)%(p)s { pad = v + k; v = 0; }   // reads v, then clears it
    function closeCold(uint256 k)%(p)s { pad = k; v = 0; }       // clears v without reading it
}
""" % {"p": pub}


def P6_packing(version):
    """Same three variables, declared unpacked (3 slots) or packed (2 slots), under the access
    patterns that matter: initialise both small variables, update both, update one, read both."""
    pub = " public" if vt(version) < (0, 5, 0) else " external"
    body = """
    function initBoth(uint128 x, uint128 y)%(p)s { a = x; c = y; }
    function updBoth(uint128 x, uint128 y)%(p)s { a = x; c = y; }
    function updOne(uint128 x)%(p)s { a = x; }
    function setC(uint128 y)%(p)s { c = y; }
    function readBoth()%(p)s view returns (uint256) { return uint256(a) + uint256(c); }
    function setB(uint256 x)%(p)s { b = x; }
"""
    return hdr(version) + ("""
contract Before { uint128 a; uint256 b; uint128 c; %(body)s }
contract After  { uint128 a; uint128 c; uint256 b; %(body)s }
""" % {"body": body}) % {"p": pub}


# ---------------------------------------------------------------------------
# measurements
# ---------------------------------------------------------------------------

def sel(built, cname, sig_prefix):
    m = built[cname]["methods"]
    return [v for k, v in m.items() if k.startswith(sig_prefix + "(")][0]


CODE_SITES = [0, 1, 2, 3, 4, 6, 8, 12]


def code_size(version, opt):
    """Bytes of deployed code that accesses to a packed bool add, compared with a bool alone in
    its slot, for a grid of read and write sites (the compiler encodes the shift constant
    differently depending on how often it occurs). Compilation only."""
    pub = " public" if vt(version) < (0, 5, 0) else " external"
    out = []
    # Padding keeps every contract above 256 bytes, so that jump labels have the same width;
    # the statement after each write keeps the optimizer from merging identical function ends.
    pad = "function pad()%s pure returns (string%s) { return \"%s\"; } " % (
        pub, mem(version), "x" * 400)
    read = "function r%%d(uint256 x)%s { if (b) { s = x + %%d; } } " % pub
    write = "function w%%d(bool x, uint256 y)%s { b = x; s = y + %%d; } " % pub
    for r, w in itertools.product(CODE_SITES, CODE_SITES):
        body = pad + "".join(read % (i, 7 * i * i + 1) for i in range(r)) + \
            "".join(write % (i, 7 * i * i + 5) for i in range(w))
        n = [len(compile_src(hdr(version) + "contract T { %s uint256 s; %s}" % (decl, body),
                             version, opt)["T"]["runtime"]) // 2
             for decl in ("address o; uint256 p; bool b;", "address o; bool b; uint256 p;")]
        out.append({"reads": r, "writes": w, "solc": version, "optimizer": opt,
                    "bytes_added": n[1] - n[0]})
    return out


def measure_all(configs):
    records = []

    def rec(pattern, scenario, unit, version, opt, fork, value, extra=None):
        r = {"pattern": pattern, "scenario": scenario, "unit": unit, "solc": version,
             "optimizer": opt, "fork": fork, "saving": round(value, 2)}
        if extra:
            r.update(extra)
        records.append(r)

    for version, opt in configs:
        forks = [f for f in FORKS if fork_ok(version, f)]
        print("solc %s optimizer=%s forks=%s" % (version, opt, ",".join(forks)), flush=True)

        # P1 ------------------------------------------------------------------
        b = compile_src(P1_constructor(version), version, opt)
        for fork in forks:
            ch = Chain(fork)
            g = {c: ch.deploy(b[c]["bytecode"])[1] for c in b}
            rec("non_payable_constructor", "standalone", "per deployment", version, opt, fork,
                g["Before"] - g["After"],
                {"creation_bytes_saved": (len(b["Before"]["bytecode"]) -
                                          len(b["After"]["bytecode"])) // 2,
                 "runtime_bytes_saved": (len(b["Before"]["runtime"]) -
                                         len(b["After"]["runtime"])) // 2})
            rec("non_payable_constructor", "derived contract made payable", "per deployment",
                version, opt, fork, g["DerivedBefore"] - g["DerivedAfterLeaf"])
            rec("non_payable_constructor", "only base contract made payable", "per deployment",
                version, opt, fork, g["DerivedBefore"] - g["DerivedAfterBase"])

        # P2 ------------------------------------------------------------------
        for kind in ("bytes", "uint[]", "address[]"):
            src = P2_calldata(version, kind)
            if src is None:
                continue
            b = compile_src(src, version, opt)
            for fork in forks:
                ch = Chain(fork)
                addr = {c: ch.deploy(b[c]["bytecode"])[0] for c in ("Before", "After")}
                for fn in ("len", "sum", "store" if kind == "bytes" else "twice"):
                    pts = {}
                    for c in ("Before", "After"):
                        s = sel(b, c, fn)
                        series = []
                        for words in (1, 2, 4, 8, 16, 32):
                            if kind == "bytes":
                                payload = abi_word(32) + abi_word(32 * words) + "11" * (32 * words)
                            else:
                                payload = abi_word(32) + abi_word(words) + \
                                    "".join(abi_word(i + 1) for i in range(words))
                            if fn == "store":      # overwrite a value of the same length
                                ch.call(addr[c], s + abi_word(32) + abi_word(32 * words) +
                                        "22" * (32 * words))
                            series.append((words, ch.call(addr[c], s + payload)))
                        pts[c] = series
                    diffs = [(w, gb - ga) for (w, gb), (_, ga) in zip(pts["Before"], pts["After"])]
                    per_word, fixed, resid = slope(diffs)
                    rec("inefficient_memory_usage", "%s param, function %s" %
                        (kind, {"len": "reads length only", "sum": "reads every element",
                                "twice": "reads every element twice",
                                "store": "copies it to storage"}[fn]),
                        "per call: fixed + per 32-byte word", version, opt, fork,
                        diffs[0][1], {"fixed": round(fixed, 2), "per_word": round(per_word, 2),
                                      "fit_max_residual": round(resid, 2),
                                      "at_1_word": diffs[0][1], "at_32_words": diffs[-1][1]})

        # P3 ------------------------------------------------------------------
        p3_names = {"statement": "local counter, separate statement",
                    "unchecked local": "local counter, unchecked",
                    "unchecked storage": "storage counter, unchecked"}
        for where in ("local", "statement", "storage", "unchecked local", "unchecked storage"):
            src = P3_postinc(version, where)
            if src is None:
                continue
            b = compile_src(src, version, opt)
            for fork in forks:
                ch = Chain(fork)
                s = {}
                for c in ("Before", "After"):
                    pts = []
                    for n in (2, 10, 50, 100, 200):
                        addr, _ = ch.deploy(b[c]["bytecode"])   # fresh storage per point
                        ch.call(addr, sel(b, c, "run") + abi_word(1))   # counter now nonzero
                        pts.append((n, ch.call(addr, sel(b, c, "run") + abi_word(n))))
                    s[c] = slope(pts)
                rec("post_increment", p3_names.get(where, "%s loop counter" % where),
                    "per loop iteration", version,
                    opt, fork, s["Before"][0] - s["After"][0],
                    {"fit_max_residual": round(max(s["Before"][2], s["After"][2]), 2)})

        # P4 ------------------------------------------------------------------
        for op, checked, call in (("mul", False, False), ("mul", True, False),
                                  ("div", False, False), ("div", True, False),
                                  ("mul", False, True), ("div", False, True)):
            src = P4_shift(version, op, checked, call)
            if src is None:
                continue
            # Compilers before 0.5.5 target Byzantium by default, which has no SHL/SHR opcode,
            # so `<<` is compiled to an EXP-based multiplication. Measure both the default target
            # and Constantinople (the first fork with native shifts).
            targets = [None] + (["constantinople"] if vt(version) < (0, 5, 5) else [])
            for evm_v in targets:
                b = compile_src(src, version, opt, evm_v)
                for fork in forks:
                    ch = Chain(fork)
                    s = {}
                    for c in ("Before", "After"):
                        addr, _ = ch.deploy(b[c]["bytecode"])
                        pts = [(n, ch.call(addr, sel(b, c, "run") + abi_word(n) + abi_word(3)
                                           + abi_word(1))) for n in (1, 10, 50, 100)]
                        s[c] = slope(pts)
                    rec("potential_bitshift_optimization",
                        "%s, %s" % ("x*2 -> x<<1" if op == "mul" else "x/2 -> x>>1",
                                    "checked" if checked else "unchecked/wrapping" +
                                    (", operand computed by a call" if call else "")),
                        "per executed operation", version, opt, fork,
                        s["Before"][0] - s["After"][0],
                        {"evm_target": evm_v or default_evm_version(version) + " (default)"})

        # P5 ------------------------------------------------------------------
        # Counterfactual: the transaction that last uses a nonzero slot either clears it
        # (After) or leaves it set (Before). gas_used is net of the refund, which revm caps at
        # 1/5 of gas used from London on (1/2 before).
        b = compile_src(P5_reset(version), version, opt)
        for fork in forks:
            for fn in ("closeWarm", "closeCold"):
                g = {}
                for c in ("Before", "After"):
                    ch = Chain(fork)
                    addr, _ = ch.deploy(b[c]["bytecode"])
                    ch.call(addr, sel(b, c, "set") + abi_word(7))
                    ch.call(addr, sel(b, c, "set") + abi_word(9))
                    g[c] = ch.call(addr, sel(b, c, fn) + abi_word(5))
                rec("gas_refund", "clear a nonzero slot that is %s" % (
                    "already read in the transaction (warm)" if fn == "closeWarm"
                    else "not otherwise accessed (cold)"),
                    "per transaction, net of refund", version, opt, fork,
                    g["Before"] - g["After"])

        # P6 ------------------------------------------------------------------
        # (gas_used is net of the refund that clearing earns)
        b = compile_src(P6_packing(version), version, opt)
        for fork in forks:
            for scen, calls in (
                ("initialise both co-located variables (zero->nonzero)",
                 [("initBoth", [5, 6])]),
                ("update both (nonzero->nonzero)", [("initBoth", [5, 6]), ("updBoth", [7, 8])]),
                ("update one variable only", [("initBoth", [5, 6]), ("updOne", [9])]),
                ("read both", [("initBoth", [5, 6]), ("readBoth", [])]),
                # found by the validation on real contracts (exp7): one variable is set long
                # after its slot neighbour, e.g. openTrading() next to an owner address
                ("first write of one variable, neighbour already set (zero->nonzero)",
                 [("updOne", [5]), ("setC", [6])]),
                ("clear one variable, neighbour stays set (nonzero->zero)",
                 [("initBoth", [5, 6]), ("setC", [0])]),
            ):
                g = {}
                for c in ("Before", "After"):
                    ch = Chain(fork)
                    addr, _ = ch.deploy(b[c]["bytecode"])
                    for fn, args in calls:
                        g[c] = ch.call(addr, sel(b, c, fn) + "".join(abi_word(a) for a in args))
                rec("inefficient_storage_slots", scen, "per transaction", version, opt, fork,
                    g["Before"] - g["After"])
            ch = Chain(fork)
            dep = {c: ch.deploy(b[c]["bytecode"])[1] for c in ("Before", "After")}
            rec("inefficient_storage_slots", "deployment (variables not initialised)",
                "per deployment", version, opt, fork, dep["Before"] - dep["After"])
    return records


def _one(config):
    try:
        return measure_all([config]), code_size(*config)
    finally:
        while _procs:                                   # pool workers skip atexit handlers
            p = _procs.pop()
            p.kill()
            p.wait()
        _nodes.clear()


def main():
    configs = list(itertools.product(VERSIONS, (False, True)))
    with multiprocessing.Pool(4) as pool:
        got = pool.map(_one, configs, chunksize=1)
    recs = [r for a, _ in got for r in a]
    (HERE / "calibration.json").write_text(json.dumps(recs, indent=1))
    size = [r for _, b in got for r in b]
    (HERE / "code_size.json").write_text(json.dumps(size, indent=1))
    print("%d records -> calibration.json, %d -> code_size.json" % (len(recs), len(size)))


if __name__ == "__main__":
    main()
