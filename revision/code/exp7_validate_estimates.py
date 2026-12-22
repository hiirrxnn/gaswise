#!/usr/bin/env python3
"""
Experiment 7 (RQ3): do the context-aware estimates hold on real contracts?

The estimator looks savings up in a table measured on small matched contract pairs
(calibration/). Comparing its estimates with that table would be circular, so this experiment
applies the rewrites to REAL contracts and measures them:

  1. each file is compiled with the newest compiler its pragma admits;
  2. for each pattern, every GasWise finding (safe and conditional) is rewritten in the source,
     using the compiler's syntax tree to place the edits: constructor made payable, memory
     parameter made calldata, i++ made ++i, multiplication/division by a power of two made a
     shift, state variables reordered. A rewrite that does not compile is dropped and counted;
  3. original and rewritten contract are deployed at the same address of the same chain state
     (anvil, Cancun) with the same generated constructor arguments, and receive the same
     transactions: every external function, twice, with two sets of generated arguments.
     Addresses that appear as literals in the source are given a mock contract, so that
     constructors that call, for example, a DEX router do not revert;
  4. the number of times each increment/shift finding executes in a transaction is counted in
     the execution trace of the original contract through the compiler's source map, so the
     estimate is multiplied by the true trip count, which no static analysis can know;
  5. measured saving = gas used by the original minus gas used by the rewritten contract. It is
     compared with the context-aware estimate and with the submitted fixed constant. For
     packing, the deployment is compared with the slots GasWise expects to be initialised
     together, and the calls with its first-write and recurring estimates.

The first run used the contracts of the held-out oracle sample and showed three contexts the
calibration lacked (array elements validated on every read, a variable set after its slot
neighbour, initial values in declarations). They were added; that sample is therefore
development data for the estimator, and the reported results come from fresh samples (--exclude).

As a by-product, every transaction is checked for a behaviour change: status, return data and
event logs must be identical before and after the rewrite.

Usage:
    python3 exp7_validate_estimates.py --files-from RUN/comparison.csv --out DIR   (oracle run)
    python3 exp7_validate_estimates.py --corpus DIR --sample N --seed S --out DIR \\
        [--exclude RUN ...]     leave out every file an earlier oracle or validation run touched
Needs anvil ($ANVIL) and solc binaries ($SOLC_DIR), as calibration/ and recall/.
"""

import argparse
import csv
import collections
import hashlib
import http.client
import json
import multiprocessing as mp
import os
import random
import re
import signal
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "recall"))
sys.setrecursionlimit(20000)

import oracle_solc as O                                                     # noqa: E402
from gaswise_core import GasWise, PATTERN_SAVINGS                            # noqa: E402
from estimator import Estimator                                              # noqa: E402

ANVIL = os.environ.get("ANVIL", "/home/user/foundry/anvil")
GAS = 30_000_000
MOCK = "0x00000000000000000000000000000000c0de0001"
MAX_FUNCS, MAX_CONTRACTS = 80, 4
P1, P2, P3, P4, P6 = ("non_payable_constructor", "inefficient_memory_usage", "post_increment",
                      "potential_bitshift_optimization", "inefficient_storage_slots")
PATTERNS = [P1, P2, P3, P4, P6]
LAST = re.compile(r"renounce|transferowner|pause|destroy|kill|destruct|lock|disable|stop|close|"
                  r"finali|burn", re.I)
OWNER = re.compile(r"owner|admin|govern|manager|minter|deployer|operator", re.I)


# ------------------------------------------------------------------------------ chain

class Node:
    """One anvil process with a persistent connection. Blocks are one second apart, so two
    replays of the same transactions see the same timestamps."""

    def __init__(self, fork):
        with socket.socket() as so:
            so.bind(("127.0.0.1", 0))
            self.port = so.getsockname()[1]
        self.proc = subprocess.Popen(
            [ANVIL, "--hardfork", fork.lower(), "--port", str(self.port), "--gas-limit",
             str(GAS), "--base-fee", "0", "--gas-price", "0", "--code-size-limit", "200000",
             "--timestamp", "1750000000", "--silent"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.conn = None
        for _ in range(400):
            try:
                self.rpc("eth_chainId", [])
                break
            except OSError:
                self.conn = None
                time.sleep(0.05)
        self.acct = self.rpc("eth_accounts", [])[0]
        self.rpc("anvil_setBlockTimestampInterval", [1])

    def rpc(self, method, params):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        for attempt in (0, 1):
            try:
                if self.conn is None:
                    self.conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=120)
                self.conn.request("POST", "/", body, {"Content-Type": "application/json"})
                out = json.loads(self.conn.getresponse().read())
                break
            except (http.client.HTTPException, ConnectionError):
                self.conn = None
                if attempt:
                    raise
        if "error" in out:
            raise RuntimeError("%s: %s" % (method, str(out["error"])[:200]))
        return out["result"]

    def send(self, tx):
        tx = dict(tx, **{"from": self.acct, "gas": hex(GAS), "gasPrice": "0x0"})
        h = self.rpc("eth_sendTransaction", [tx])
        start = time.time()
        while time.time() - start < 60:
            r = self.rpc("eth_getTransactionReceipt", [h])
            if r is not None:
                return r
            time.sleep(0.002 if time.time() - start < 2 else 0.05)
        raise RuntimeError("no receipt")

    def view(self, tx):
        try:
            return self.rpc("eth_call", [dict(tx, **{"from": self.acct, "gas": hex(GAS)}),
                                         "latest"])
        except RuntimeError:
            return "revert"

    def trace(self, tx):
        """Counter of program counters executed in the called contract itself."""
        r = self.rpc("debug_traceCall", [
            dict(tx, **{"from": self.acct, "gas": hex(GAS)}), "latest",
            {"disableStack": True, "disableMemory": True, "disableStorage": True,
             "enableMemory": False}])
        return collections.Counter(s["pc"] for s in r["structLogs"] if s["depth"] == 1)

    def close(self):
        self.proc.kill()
        self.proc.wait()


def mock_code():
    """Runtime code of a contract that answers any call with eight words: its own address for
    getters that return a contract address (DEX routers, factories), otherwise 1."""
    sels = ["c45a0155", "ad5c4648", "c9c65396", "0dfe1681", "d21220a7", "e6a43905", "a1671295",
            "1698ee82", "8da5cb5b", "c4552791", "49bd5a5e", "1694505e", "4aa4a4fc"]
    code = "5f3560e01c"
    prefix = len(code) // 2 + 11 * len(sels) + 6
    for s in sels:
        code += "8063" + s + "1461" + "%04x" % prefix + "57"
    code += "600161" + "%04x" % (prefix + 2) + "56"
    code += "5b30" + "5b"
    for i in range(8):
        code += "8061%04x52" % (32 * i)
    return "0x" + code + "6101005ff3"


# ------------------------------------------------------------------------------ ABI

def parse_types(sig):
    """'(uint256,(address,bytes)[])' -> top-level list of canonical types."""
    out, depth, cur = [], 0, ""
    for ch in sig[1:-1]:
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
            continue
        depth += {"(": 1, ")": -1}.get(ch, 0)
        cur += ch
    return out + [cur] if cur else out


def canon(inp):
    t = inp["type"]
    if t.startswith("tuple"):
        return "(" + ",".join(canon(c) for c in inp["components"]) + ")" + t[5:]
    return t


PROFILES = [{"num": 1, "addr": int(MOCK, 16), "bool": 1, "n": 3, "len": 7},
            {"num": 1000, "addr": None, "bool": 0, "n": 2, "len": 64},
            {"num": 10 ** 18, "addr": int(MOCK, 16), "bool": 1, "n": 1, "len": 32}]


def encode(t, prof, me, k=0):
    """(is_dynamic, encoding) of a generated value of canonical type t; k varies elements."""
    m = re.match(r"^(.*)\[(\d*)\]$", t)
    if m:
        n = int(m.group(2)) if m.group(2) else prof["n"]
        items = [encode(m.group(1), prof, me, i + 1) for i in range(n)]
        dyn, body = tuple_enc(items)
        if m.group(2):
            return dyn, body
        return True, "%064x" % n + body
    if t.startswith("("):
        return tuple_enc([encode(x, prof, me, k) for x in parse_types(t)])
    if t in ("bytes", "string"):
        raw = (b"GasWise" * 10)[:prof["len"]] if t == "string" else bytes([1] * prof["len"])
        return True, "%064x" % len(raw) + raw.hex().ljust(((len(raw) + 31) // 32) * 64, "0")
    if t == "bool":
        return False, "%064x" % prof["bool"]
    if t == "address":
        a = int(me, 16) if prof["addr"] is None else prof["addr"]
        return False, "%064x" % (a if k == 0 else 0x1000 + k)
    m = re.match(r"^(u?int)(\d+)$", t)
    if m:
        bits = int(m.group(2)) - (m.group(1) == "int")
        return False, "%064x" % min(prof["num"] + k, (1 << bits) - 1)
    m = re.match(r"^bytes(\d+)$", t)
    if m:
        return False, ("01" * int(m.group(1))).ljust(64, "0")
    if t == "function":
        return False, ("01" * 24).ljust(64, "0")
    raise ValueError("type " + t)


def tuple_enc(items):
    head_len = sum(32 if d else len(b) // 2 for d, b in items)
    head, tail = "", ""
    for d, b in items:
        if d:
            head += "%064x" % (head_len + len(tail) // 2)
            tail += b
        else:
            head += b
    return any(d for d, _ in items), head + tail


def arg_words(t, prof, me):
    """Size of a reference-type argument in data words, as the calibration counts them."""
    return max(1, len(encode(t, prof, me)[1]) // 64 - 1)


# ------------------------------------------------------------------------------ compilation

def pick(src):
    """Newest installed compiler the pragma admits; 0.8.30 (Prague) only if nothing else."""
    specs = re.findall(r"pragma\s+solidity\s+([^;]+);", src)
    ok = [v for v in O.available_versions() if all(O._satisfies(v, s) for s in specs)]
    if not ok:
        return None, None
    cancun = [v for v in ok if v < (0, 8, 30)]
    v = (cancun or ok)[0]
    return "%d.%d.%d" % v, "CANCUN" if cancun else "PRAGUE"


def build(src, version, optimize, want_ast=False):
    v = tuple(int(x) for x in version.split("."))
    settings = {"optimizer": {"enabled": bool(optimize), "runs": 200},
                "outputSelection": {"*": {"*": ["abi", "evm.bytecode.object",
                                                "evm.deployedBytecode.object",
                                                "evm.deployedBytecode.sourceMap",
                                                "evm.methodIdentifiers"] +
                                          (["storageLayout"] if v >= (0, 5, 13) else []),
                                          "": ["ast"] if want_ast else []}}}
    # no metadata hash: it would change deployment gas between the two versions
    if v >= (0, 8, 18):
        settings["metadata"] = {"appendCBOR": False, "bytecodeHash": "none"}
    elif v >= (0, 6, 0):
        settings["metadata"] = {"bytecodeHash": "none"}
    inp = {"language": "Solidity", "sources": {"c.sol": {"content": O.neutralise_spdx(src)}},
           "settings": settings}
    r = subprocess.run([os.path.join(O.SOLC_DIR, "solc-" + version), "--standard-json"],
                       input=json.dumps(inp), capture_output=True, text=True, timeout=240)
    out = json.loads(r.stdout)
    errs = [e for e in out.get("errors", []) if e.get("severity") == "error"]
    if errs:
        return None, (errs[0].get("type", "") + ": " if "Docstring" in errs[0].get("type", "")
                      else "") + errs[0].get("message", "")[:160]
    return out, None


def plain_comments(src):
    """Documentation comments as ordinary ones (same length). Old compilers reject a file whose
    @param names do not match."""
    return src.replace("/**", "/* ").replace("///", "// ")


# ------------------------------------------------------------------------------ rewriting

def is_ctor(n):
    return n.get("nodeType") == "FunctionDefinition" and \
        (n.get("kind") == "constructor" or n.get("isConstructor"))


def rng(node):
    s, ln, _ = (int(x) for x in node["src"].split(":"))
    return s, s + ln


class Rewriter:
    """Source edits for GasWise's findings. Edits are {(start, end): builder}; a builder gets
    `emit`, which renders a sub-range with the edits nested inside it applied."""

    def __init__(self, src, ast, dets):
        self.S = O.Src(src)
        self.b = self.S.bytes
        self.ast = ast
        self.dets = collections.defaultdict(list)
        for d in dets:
            self.dets[d["pattern"]].append(d)
        self.contracts = [n for n, _ in O.walk(ast) if n.get("nodeType") == "ContractDefinition"]
        self.by_id = {c["id"]: c for c in self.contracts}
        self.nodes = {n["id"]: n for n, _ in O.walk(ast) if "id" in n}
        # Where the code reads a value that differs between the original and the rewritten
        # contract even if the rewrite is correct: the remaining gas, and block hashes and
        # block randomness, which the test node derives from the preceding blocks and hence from
        # the deployed code.
        self.env_reads = {"reads remaining gas": [], "reads block randomness": []}
        for n, _ in O.walk(ast):
            kind, base = n.get("nodeType"), (n.get("expression") or {}).get("name")
            member = n.get("memberName") if kind == "MemberAccess" else None
            if (kind == "FunctionCall" and base == "gasleft") or (base, member) == ("msg", "gas"):
                self.env_reads["reads remaining gas"].append(rng(n))
            elif (kind == "FunctionCall" and base == "blockhash") or \
                    (base == "block" and member in ("blockhash", "difficulty", "prevrandao")) or \
                    (kind == "InlineAssembly" and re.search(
                        r"\b(blockhash|difficulty|prevrandao)\b", self.text(*rng(n)))):
                self.env_reads["reads block randomness"].append(rng(n))

    def text(self, s, e):
        return self.b[s:e].decode("utf-8", "replace")

    def apply(self, edits):
        def emit(s, e, skip=None):
            # outermost edits first among those with the same start
            inner = sorted((r for r in edits if s <= r[0] and r[1] <= e and r != skip),
                           key=lambda r: (r[0], -r[1]))
            out, pos = [], s
            for r in inner:
                if r[0] < pos:
                    continue                      # nested in an edit already rendered
                out.append(self.text(pos, r[0]))
                out.append(edits[r](lambda a, b, r=r: emit(a, b, r)))
                pos = r[1]
            out.append(self.text(pos, e))
            return "".join(out)
        return emit(0, len(self.b))

    def det_at(self, pattern, node, op=None):
        """GasWise's finding for this node: same line, and same text where several share one."""
        ln, flat = self.S.line(node["src"]), re.sub(r"\s+", "", self.text(*rng(node)))
        ds = [d for d in self.dets[pattern] if d["line"] == ln and
              (op is None or d["features"].get("op") == op)]
        return next((d for d in ds if d["snippet"][:80] == flat[:80]), ds[0] if ds else None)

    def findings(self, pattern):
        """[(range, builder, detection, node, enclosing FunctionDefinition)]"""
        out = []
        for c in self.contracts:
            if c.get("contractKind") == "interface":
                continue
            if pattern == P1:
                for n in c.get("nodes", []):
                    if is_ctor(n) and n.get("stateMutability") != "payable":
                        d = next((d for d in self.dets[P1] if d["contract"] == c["name"]
                                  and d["line"] == self.S.line(n["src"])), None)
                        if d:
                            e = rng(n["parameters"])[1]
                            out.append(((e, e), lambda emit: " payable", d, n, n))
                continue
            for part in c.get("nodes", []):
                if part.get("nodeType") not in ("FunctionDefinition", "ModifierDefinition"):
                    continue
                if pattern == P2 and part.get("nodeType") == "FunctionDefinition" and \
                        part.get("visibility") in ("external", "public") and \
                        not is_ctor(part):
                    for prm in part["parameters"]["parameters"]:
                        if prm.get("storageLocation") != "memory":
                            continue
                        s, e = rng(prm)
                        flat = re.sub(r"\s+", "", self.text(s, e))
                        ln = self.S.line(prm["src"])
                        d = next((d for d in self.dets[P2] if d["line"] == ln and
                                  d["snippet"][:60] == flat[:60]), None)
                        if d:
                            new = re.sub(r"\bmemory\b", "calldata", self.text(s, e), count=1)
                            out.append(((s, e), lambda emit, new=new: new, d, prm, part))
                if pattern not in (P3, P4):
                    continue
                for n, _ in O.walk(part):
                    if pattern == P3 and n.get("nodeType") == "ExpressionStatement":
                        x = n.get("expression") or {}
                        if x.get("nodeType") == "UnaryOperation" and not x.get("prefix") and \
                                x.get("operator") in ("++", "--"):
                            d = self.det_at(P3, x)
                            if d:
                                a, b = rng(x["subExpression"])
                                out.append((rng(x), lambda emit, a=a, b=b, op=x["operator"]:
                                            op + emit(a, b), d, x, part))
                    if pattern == P4 and n.get("nodeType") == "BinaryOperation" and \
                            n.get("operator") in ("*", "/"):
                        l, r = n["leftExpression"], n["rightExpression"]
                        tstr = (n.get("typeDescriptions") or {}).get("typeString", "")
                        if tstr.startswith(("int_const", "rational_const")):
                            continue
                        if O.is_pow2_literal(r) and not r.get("subdenomination"):
                            opnd, lit = l, r
                        elif n["operator"] == "*" and O.is_pow2_literal(l) and \
                                not l.get("subdenomination"):
                            opnd, lit = r, l
                        else:
                            continue
                        d = self.det_at(P4, n, "mul" if n["operator"] == "*" else "div")
                        if not d:
                            continue
                        v = lit["value"].replace("_", "")
                        k = (int(v, 16) if v.lower().startswith("0x") else int(v)).bit_length() - 1
                        a, b = rng(opnd)
                        sh = "<<" if n["operator"] == "*" else ">>"
                        out.append((rng(n), lambda emit, a=a, b=b, sh=sh, k=k:
                                    "((%s) %s %d)" % (emit(a, b), sh, k), d, n, part))
        return out

    # -- packing

    def _size(self, var, layouts, cname):
        st = ((layouts.get(cname) or {}).get("storageLayout") or {})
        for v in st.get("storage") or []:
            if v.get("astId") == var["id"]:
                t = st["types"][v["type"]]
                n = int(t["numberOfBytes"])
                return n if t.get("encoding") == "inplace" and "members" not in t and \
                    "base" not in t else 32
        ts = (var.get("typeDescriptions") or {}).get("typeString", "")
        m = re.match(r"^(u?int|bytes)(\d+)$", ts)
        if m:
            return int(m.group(2)) // (1 if m.group(1) == "bytes" else 8)
        if ts == "bool" or ts.startswith("enum "):
            return 1
        if ts in ("address", "address payable") or ts.startswith("contract "):
            return 20
        return 32

    def packing(self, layouts):
        """[(edits, detection list, contract name)] or a reason per contract that cannot be
        reordered mechanically."""
        out, dropped = [], []
        by_contract = collections.defaultdict(list)
        for d in self.dets[P6]:
            by_contract[d["contract"]].append(d)
        for c in self.contracts:
            ds = by_contract.get(c["name"])
            if not ds:
                continue

            def own(cc):
                return [n for n in cc.get("nodes", []) if n.get("nodeType") ==
                        "VariableDeclaration" and not n.get("constant") and
                        n.get("mutability", "mutable") == "mutable"]
            mine = own(c)
            ids = {n["id"] for n in mine}
            for n in mine:
                for x, _ in O.walk(n.get("value")):
                    ref = self.nodes.get(x.get("referencedDeclaration")) if \
                        x.get("nodeType") == "Identifier" else None
                    if x.get("referencedDeclaration") in ids or \
                            (ref or {}).get("nodeType") == "FunctionDefinition":
                        dropped.append("an initial value reads another variable")
                        break
                else:
                    continue
                break
            else:
                free = 0
                for bid in reversed(c.get("linearizedBaseContracts", [])[1:]):
                    for n in own(self.by_id.get(bid, {})):
                        z = self._size(n, layouts, c["name"])
                        if z >= 32:
                            free = 0
                        elif free >= z:
                            free -= z
                        else:
                            free = 32 - z
                sized = [(self._size(n, layouts, c["name"]), n) for n in mine]
                bins, big = [[free, []]], []
                for z, n in sorted(sized, key=lambda x: -x[0]):
                    if z >= 32:
                        continue
                    for b in bins:
                        if b[0] >= z:
                            b[0] -= z
                            b[1].append(n)
                            break
                    else:
                        bins.append([32 - z, [n]])
                big = [n for z, n in sized if z >= 32]
                order = [n for b in bins for n in b[1]] + big
                edits = {}
                for pos, n in zip(mine, order):
                    if pos is not n:
                        edits[rng(pos)] = lambda emit, r=rng(n): self.text(*r)
                if edits:
                    out.append((edits, ds, c["name"]))
        return out, dropped


# ------------------------------------------------------------------------------ measurement

def pcs(contract, ranges):
    """{range: entry program counters}: first instruction of every contiguous run of
    instructions the source map attributes to the range."""
    rt = contract["evm"]["deployedBytecode"]
    code, smap = rt["object"], rt["sourceMap"].split(";")
    entries, s, l, f = [], 0, 0, -1
    for e in smap:
        p = e.split(":")
        s = int(p[0]) if len(p) > 0 and p[0] else s
        l = int(p[1]) if len(p) > 1 and p[1] else l
        f = int(p[2]) if len(p) > 2 and p[2] else f
        entries.append((s, l, f))
    out = {r: [] for r in ranges}
    pc, inside = 0, {r: False for r in ranges}
    for s, l, f in entries:
        for r in ranges:
            now = f == 0 and r[0] <= s and s + l <= r[1]
            if now and not inside[r]:
                out[r].append(pc)
            inside[r] = now
        if 2 * pc >= len(code) or code[2 * pc:2 * pc + 2] == "__":
            break
        op = int(code[2 * pc:2 * pc + 2], 16)
        pc += 1 + (op - 0x5f if 0x60 <= op <= 0x7f else 0)
    return out


def run_calls(node, code, args, calls, trace_pcs=None):
    """Deploy and send every call from a snapshot; [deploy receipt, call results, counts]."""
    snap = node.rpc("evm_snapshot", [])
    try:
        r = node.send({"data": "0x" + code + args})
        if r["status"] != "0x1":
            return None, [], []
        addr = r["contractAddress"]
        dep = [int(r["gasUsed"], 16), hashlib.sha256(json.dumps(
            [[x["topics"], x["data"]] for x in r["logs"]]).encode()).hexdigest()[:12]]
        res, counts = [], []
        for data, value in calls:
            tx = {"to": addr, "data": data, "value": hex(value)}
            ret = node.view(tx)
            if trace_pcs is not None:
                cnt = {}
                if ret != "revert":
                    try:
                        seen = node.trace(tx)
                        cnt = {k: sum(seen[p] for p in v) for k, v in trace_pcs.items()}
                    except (RuntimeError, MemoryError, ValueError):
                        cnt = None
                counts.append(cnt)
            rc = node.send(tx)
            res.append([int(rc["gasUsed"], 16), rc["status"], ret if len(ret) < 200 else
                        hashlib.sha256(ret.encode()).hexdigest()[:16],
                        hashlib.sha256(json.dumps([[x["topics"], x["data"]] for x in rc["logs"]])
                                       .encode()).hexdigest()[:12]])
        return dep, res, counts
    finally:
        node.rpc("evm_revert", [snap])


def resolve(rw, cname, selector, sig):
    """The function that a call with `selector` executes in deployed contract cname."""
    c = next(x for x in rw.contracts if x["name"] == cname)
    for bid in c.get("linearizedBaseContracts", []):
        for n in rw.by_id.get(bid, {}).get("nodes", []):
            if n.get("nodeType") != "FunctionDefinition" or not n.get("implemented"):
                continue
            if n.get("functionSelector") == selector or (
                    "functionSelector" not in n and n.get("name") == sig.split("(")[0] and
                    len(n["parameters"]["parameters"]) == len(parse_types(sig[sig.index("("):]))):
                return n["id"]
    return None


_est = None


def analyse(path):
    """All measurements for one file: (rows, info)."""
    global _est
    _est = _est or Estimator()
    info = {"file": path, "dropped": collections.Counter()}
    src = open(path, encoding="utf-8", errors="replace").read()
    version, fork = pick(src)
    if not version:
        return [], dict(info, skipped="no installed compiler for pragma")
    base, err = build(src, version, False, want_ast=True)
    if err and err.startswith("Docstring"):
        src = plain_comments(src)
        base, err = build(src, version, False, want_ast=True)
    if err:
        return [], dict(info, skipped="does not compile: " + err)
    base_on, err = build(src, version, True)
    if err:
        return [], dict(info, skipped="does not compile with optimizer: " + err)
    info["solc"], info["fork"] = version, fork
    g = GasWise()
    g.analyze_file(path)
    ast = base["sources"]["c.sol"]["ast"]
    rw = Rewriter(src, ast, g.detections)
    contracts = base["contracts"]["c.sol"]

    # one rewritten source per pattern
    variants = {}
    for p in PATTERNS:
        if p == P6:
            groups, dropped = rw.packing(contracts)
            for why in dropped:
                info["dropped"][P6 + ": " + why] += 1
            items = [(e, d, cname) for e, d, cname in groups]
            if not items:
                continue
            merged = {}
            for e, _, _ in items:
                merged.update(e)
            text = rw.apply(merged)
            off, err = build(text, version, False)
            if err:
                info["dropped"][P6 + ": " + err] += len(items)
                continue
            on, err = build(text, version, True)
            if err:
                info["dropped"][P6 + ": " + err] += len(items)
                continue
            variants[p] = {"off": off, "on": on, "items": items}
            continue
        found = rw.findings(p)
        if not found:
            continue
        kept = found
        text = rw.apply({r: b for r, b, *_ in kept})
        off, err = build(text, version, False)
        if err:                                   # keep the rewrites that compile together
            kept = []
            for f in found[:40]:
                trial = kept + [f]
                if not build(rw.apply({r: b for r, b, *_ in trial}), version, False)[1]:
                    kept = trial
            info["dropped"][p + ": rewrite does not compile"] += len(found) - len(kept)
            if not kept:
                continue
            text = rw.apply({r: b for r, b, *_ in kept})
            off, err = build(text, version, False)
        on, err2 = build(text, version, True)
        if err or err2:
            info["dropped"][p + ": " + (err or err2)] += len(kept)
            continue
        variants[p] = {"off": off, "on": on, "items": kept}
    if not variants:
        return [], dict(info, skipped="no finding with a compiling rewrite")

    bases = {b for c in rw.contracts for b in c.get("linearizedBaseContracts", [])[1:]}
    targets = [c["name"] for c in rw.contracts
               if c.get("contractKind") == "contract" and c["id"] not in bases and
               not c.get("abstract") and
               (contracts.get(c["name"]) or {}).get("evm", {}).get("bytecode", {}).get("object")]
    rows, node = [], Node(fork)
    try:
        lits = {"0x" + a.lower() for a in re.findall(r"\b0x([0-9a-fA-F]{40})\b", src)}
        lits = {a for a in lits if int(a, 16) > 0xffff}
        for a in lits | {MOCK}:
            node.rpc("anvil_setCode", [a, mock_code()])
        info["contracts"] = []
        for cname in targets[-MAX_CONTRACTS:]:
            C = contracts[cname]
            if "__" in C["evm"]["bytecode"]["object"]:
                info["contracts"].append([cname, "needs library linking"])
                continue
            differs = {p: v for p, v in variants.items()
                       if v["off"]["contracts"]["c.sol"][cname]["evm"]["bytecode"]["object"] !=
                       C["evm"]["bytecode"]["object"]}
            if not differs:
                info["contracts"].append([cname, "no finding in its code"])
                continue
            ctor = next((x for x in C["abi"] if x["type"] == "constructor"), {"inputs": []})
            args = None
            for prof in PROFILES:
                try:
                    # owner-like addresses are the deployer, so that owner-only calls succeed
                    a = tuple_enc([encode(canon(i), PROFILES[1] if i["type"] == "address" and
                                          OWNER.search(i.get("name") or "") else prof, node.acct)
                                   for i in ctor["inputs"]])[1]
                except ValueError:
                    break
                if run_calls(node, C["evm"]["bytecode"]["object"], a, [])[0]:
                    args = a
                    break
            if args is None:
                info["contracts"].append([cname, "deployment reverts"])
                continue
            pay = {x["name"] + canon({"type": "tuple", "components": x["inputs"]}):
                   x.get("stateMutability") == "payable" or x.get("payable")
                   for x in C["abi"] if x["type"] == "function"}
            methods = sorted(C["evm"]["methodIdentifiers"].items(),
                             key=lambda kv: bool(LAST.search(kv[0].split("(")[0])))[:MAX_FUNCS]
            meta, calls = [], []
            for pi, prof in enumerate(PROFILES[:2]):
                for sig, sel in methods:
                    name, types = sig[:sig.index("(")], parse_types(sig[sig.index("("):])
                    try:
                        data = "0x" + sel + tuple_enc([encode(t, prof, node.acct)
                                                       for t in types])[1]
                    except ValueError:
                        continue
                    calls.append((data, 10 ** 15 if pi and pay.get(sig) else 0))
                    meta.append((sig, sel, pi, types))
            need = {f[0]: None for p in (P3, P4) if p in differs for f in differs[p]["items"]}
            need.update((r, None) for rs in rw.env_reads.values() for r in rs)
            dep0, res0, cnt = run_calls(node, C["evm"]["bytecode"]["object"], args, calls,
                                        pcs(C, list(need)) if need else None)
            Con = base_on["contracts"]["c.sol"][cname]
            dep1, res1, _ = run_calls(node, Con["evm"]["bytecode"]["object"], args, calls)
            if not dep0 or not dep1:
                info["contracts"].append([cname, "deployment reverts"])
                continue
            info["contracts"].append([cname, "measured"])
            for p, v in differs.items():
                for opt, dep, res, art in (("off", dep0, res0, v["off"]),
                                           ("on", dep1, res1, v["on"])):
                    code = art["contracts"]["c.sol"][cname]["evm"]["bytecode"]["object"]
                    d2, r2, _ = run_calls(node, code, args, calls if p != P1 else [])
                    common = {"file": path, "contract": cname, "solc": version, "fork": fork,
                              "pattern": p, "optimizer": opt}

                    def est(det, **kw):
                        return _est.estimate(det, solc=version, optimizer=opt == "on",
                                             fork=fork, **kw)["value"]
                    if d2 is None:
                        rows.append(dict(common, tx="deployment", status="rewrite reverts",
                                         verdict="/".join(sorted({
                                             d["applicability"] for it in v["items"] for d in
                                             (it[1] if p == P6 else [it[2]])}))))
                        continue
                    # code_bytes: change of the deployed code, charged at 200 gas per byte
                    row = dict(common, tx="deployment", status="ok" if d2[1] == dep[1] else
                               "logs differ", measured=dep[0] - d2[0], code_bytes=(
                                   len((C if opt == "off" else Con)["evm"]["deployedBytecode"]
                                       ["object"]) - len(art["contracts"]["c.sol"][cname]["evm"]
                                                         ["deployedBytecode"]["object"])) // 2)
                    if p == P1:
                        ds = [f[2] for f in v["items"] if f[2]["contract"] == cname]
                        if ds:
                            row.update(executions=1, estimate=est(ds[0]),
                                       fixed=PATTERN_SAVINGS[p], verdict=ds[0]["applicability"])
                    rows.append(row)
                    if p == P1:
                        continue
                    chain = {rw.by_id[b]["name"] for c in rw.contracts if c["name"] == cname
                             for b in c.get("linearizedBaseContracts", []) if b in rw.by_id}
                    if p == P6:
                        ds = [d for _, dd, cn in v["items"] if cn in chain for d in dd]
                        if not ds:                          # its code differs only in metadata
                            rows.pop()
                            continue
                        es = [(_est.estimate(d, solc=version, optimizer=opt == "on", fork=fork),
                               d["features"]) for d in ds]
                        storage = sum(e["one_time_storage"] for e, f in es if
                                      f.get("co_written_init"))
                        cost = sum(e["code_cost"] for e, _ in es)
                        rows[-1].update(
                            slots=len(ds), fixed=PATTERN_SAVINGS[p] * len(ds),
                            estimate=round(storage - cost, 1), storage=storage,
                            code_cost=round(cost, 1),
                            first_write=max([e["one_time_storage"] for e, f in es if
                                             f.get("co_set_apart")] or [0]),
                            recurring=sum(e["recurring"] for e, _ in es),
                            verdict="safe" if {d["applicability"] for d in ds} == {"safe"}
                            else "conditional")
                    verdicts = {d["applicability"] for d in ds} if p == P6 else None
                    for i, (sig, sel, pi, types) in enumerate(meta):
                        a, b = res[i], r2[i]
                        if a[1] != "0x1" and b[1] != "0x1":
                            continue
                        same = "ok" if a[1:] == b[1:] else "behaviour differs"
                        row = dict(common, tx=sig, profile=pi, status=same,
                                   measured=a[0] - b[0])
                        why = [w for w, rs in rw.env_reads.items() if rs and cnt and
                               (cnt[i] is None or any(cnt[i].get(r) for r in rs))]
                        if why:                  # the two runs do not compute the same thing
                            row.update(status="no trace" if cnt[i] is None else why[0],
                                       same=same == "ok")
                            rows.append(row)
                            continue
                        if p in (P3, P4):
                            if not cnt or cnt[i] is None:
                                row["status"] = "no trace"
                            else:
                                e = fx = n = 0
                                hit = [f for f in v["items"] if cnt[i].get(f[0], 0)]
                                for f in hit:
                                    k = cnt[i][f[0]]
                                    if k:
                                        n += k
                                        e += k * est(f[2])
                                        fx += k * PATTERN_SAVINGS[p]
                                row.update(executions=n, estimate=e, fixed=fx)
                        elif p == P2:
                            fid = resolve(rw, cname, sel, sig)
                            hit = [f for f in v["items"] if f[4]["id"] == fid]
                            e = 0
                            for f in hit:
                                k = [x["id"] for x in f[4]["parameters"]["parameters"]].index(
                                    f[3]["id"])
                                e += est(f[2], calldata_words=arg_words(
                                    types[k], PROFILES[pi], node.acct))
                            row.update(executions=len(hit), estimate=round(e, 1),
                                       fixed=PATTERN_SAVINGS[p] * len(hit))
                        # verdict(s) of the rewrites this transaction executes; without a
                        # trace, and for packing, of all rewrites in the contract
                        used = verdicts or {f[2]["applicability"] for f in
                                            (hit if row.get("executions") else v["items"])}
                        row["verdict"] = "safe" if used == {"safe"} else "conditional"
                        rows.append(row)
    finally:
        node.close()
    return rows, info


class Timeout(Exception):
    pass


def _alarm(*_):
    raise Timeout()


def worker(path):
    """One file; repeated once on fresh nodes if a local node stalled without a receipt."""
    out = attempt(path)
    if "no receipt" in (out[2].get("skipped") or ""):
        out = attempt(path)
    return out


def attempt(path):
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(900)
    try:
        rows, info = analyse(path)
    except Timeout:
        rows, info = [], {"file": path, "skipped": "timeout"}
    except Exception as ex:                                  # noqa: BLE001 - recorded, not hidden
        rows, info = [], {"file": path, "skipped": "error: %s: %s" % (type(ex).__name__,
                                                                     str(ex)[:200])}
    finally:
        signal.alarm(0)
    info["dropped"] = dict(info.get("dropped") or {})
    return path, rows, info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--files-from", help="comparison.csv of an oracle run")
    ap.add_argument("--corpus")
    ap.add_argument("--sample", type=int, default=300)
    ap.add_argument("--seed", type=int, default=20261222)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--exclude", nargs="*", default=[], help="earlier run directories")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    if a.files_from:
        files = [r["file"] for r in csv.DictReader(open(a.files_from)) if r["kind"] == "file"]
    else:
        files = sorted(os.path.join(dp, f) for dp, _, fn in os.walk(a.corpus) for f in fn
                       if f.endswith(".sol") and not f.startswith("._"))
        random.Random(a.seed).shuffle(files)
        used = set()
        for run in a.exclude:
            if os.path.exists(os.path.join(run, "comparison.csv")):
                used |= {r["file"] for r in csv.DictReader(
                    open(os.path.join(run, "comparison.csv")))}
                used |= {line.split("\t")[0] for line in open(os.path.join(run, "skipped.txt"))}
            if os.path.exists(os.path.join(run, "measurements.jsonl")):
                used |= {json.loads(line)["info"]["file"] for line in
                         open(os.path.join(run, "measurements.jsonl"))}
        files = [f for f in files if f not in used][:a.sample]
    if a.limit:
        files = files[:a.limit]
    ck = os.path.join(a.out, "measurements.jsonl")
    done = set()
    if os.path.exists(ck):
        done = {json.loads(line)["info"]["file"] for line in open(ck)}
    todo = [f for f in files if f not in done]
    print("%d files, %d to do" % (len(files), len(todo)), flush=True)
    with mp.get_context("spawn").Pool(a.jobs, maxtasksperchild=8) as pool, open(ck, "a") as fh:
        for i, (path, rows, info) in enumerate(pool.imap_unordered(worker, todo), 1):
            fh.write(json.dumps({"info": info, "rows": rows}) + "\n")
            fh.flush()
            print("%d/%d %s %s" % (i, len(todo), os.path.basename(path)[:50],
                                   info.get("skipped") or "%d rows" % len(rows)), flush=True)


if __name__ == "__main__":
    main()
