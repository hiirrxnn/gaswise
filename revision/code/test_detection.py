"""
Ground-truth unit tests for GasWise detection.

Every case here is hand-verifiable from the Solidity snippet. Run with:
    python3 test_detection.py

Each case states the defect in the earlier implementation (main5.py) that it guards against.
"""

import sys
import os
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gaswise_core import GasWise  # noqa: E402

CASES = []


def case(name, source, expected, note=""):
    CASES.append((name, source, expected, note))


# --- F1: payable constructors must not be flagged --------------------------------
case(
    "payable constructor not flagged",
    """
    pragma solidity ^0.4.24;
    contract A { constructor() public payable { } }
    contract B { constructor() public { } }
    """,
    {"non_payable_constructor": 1},
    "main5.py flagged BOTH: it looked for ModifierInvocationContext[text()='payable'] "
    "but payable on a constructor is a StateMutabilityContext.",
)

# --- F2: bit shifting must be power-of-two only, and counted once ----------------
case(
    "only power-of-two mul/div, no nested double counting",
    """
    pragma solidity ^0.4.24;
    contract A { function f(uint256 x, uint256 a) public pure returns (uint256) {
        uint256 y = x * 4;              // optimizable
        uint256 z = (x * 3) + (a / 8);  // x*3 not optimizable, a/8 is
        return y + z;
    } }
    """,
    {"potential_bitshift_optimization": 2},
    "main5.py counted 6 here: every ExpressionContext containing '*' or '/', including "
    "parenthesised and enclosing nodes, regardless of power-of-two.",
)

case(
    "division by non-power-of-two is not a shift",
    """
    pragma solidity ^0.4.24;
    contract A { function f(uint256 x) public pure returns (uint256) { return x / 10; } }
    """,
    {"potential_bitshift_optimization": 0},
    "",
)

# --- F3: gas refund must be an exact zero assignment -----------------------------
case(
    "hex and padded literals are not zero resets",
    """
    pragma solidity ^0.4.24;
    contract A {
        uint256 h; uint256 k; uint256 m;
        function f() public {
            h = 0x1F;   // not a reset
            m = 007;    // not a reset
            k = 0;      // reset
        }
    }
    """,
    {"gas_refund": 1},
    "main5.py used contains(text(),'=0'), so '=0x1F' and '=007' both matched.",
)

case(
    "comparisons against zero are not resets",
    """
    pragma solidity ^0.4.24;
    contract A { uint256 a;
        function f() public view returns (bool) { return a == 0 || a >= 0 || a != 0; } }
    """,
    {"gas_refund": 0},
    "",
)

case(
    "delete is detected",
    """
    pragma solidity ^0.4.24;
    contract A { mapping(address=>uint256) bal;
        function f() public { delete bal[msg.sender]; } }
    """,
    {"gas_refund": 1},
    "",
)

# --- S2: only storage resets earn a refund ---------------------------------------
case(
    "local variable reset earns no refund",
    """
    pragma solidity ^0.4.24;
    contract A {
        uint256 stateVar;
        function f() public {
            uint256 localVar = 5;
            localVar = 0;   // local: no storage refund
            stateVar = 0;   // storage: refund
        }
    }
    """,
    {"gas_refund": 1},
    "main5.py had no storage/local distinction and credited 15,000 gas to local resets.",
)

# --- S1: post-increment rewrite must be value-neutral ----------------------------
case(
    "post-increment whose value is used is not rewritable",
    """
    pragma solidity ^0.4.24;
    contract A { function f(uint256 p) public pure returns (uint256) {
        uint256 i = 0;
        for (i = 0; i < p; i++) { }   // discarded -> rewritable
        i++;                          // discarded -> rewritable
        uint256 z = i++;              // value USED -> not rewritable
        return z;
    } }
    """,
    {"post_increment": 2},
    "",
)

# --- F5/F6: storage packing --------------------------------------------------------
case(
    "packing opportunity is detected and counted per savable slot",
    """
    pragma solidity ^0.4.24;
    contract C { uint8 c1; uint256 c2; uint8 c3; }
    """,
    {"inefficient_storage_slots": 1},
    "Declaration order needs 3 slots; reordering to (c2,c1,c3) needs 2. main5.py used "
    "wasted_bytes//32 = 31//32 = 0 and reported nothing.",
)

case(
    "already optimally packed contract reports nothing",
    """
    pragma solidity ^0.4.24;
    contract C { uint256 a; uint256 b; }
    """,
    {"inefficient_storage_slots": 0},
    "",
)

case(
    "packing counted for every contract in a file, not just the last",
    """
    pragma solidity ^0.4.24;
    contract C1 { uint8 a; uint256 b; uint8 c; }
    contract C2 { uint8 d; uint256 e; uint8 f; }
    """,
    {"inefficient_storage_slots": 2},
    "main5.py assigned (=) instead of accumulating, so only the last contract survived.",
)

case(
    "constants do not occupy storage slots",
    """
    pragma solidity ^0.4.24;
    contract C { uint8 constant K = 1; uint256 b; uint8 c; }
    """,
    {"inefficient_storage_slots": 0},
    "",
)


# --- S3: constant folding ----------------------------------------------------------
case(
    "compile-time constant expressions are folded by solc, not runtime ops",
    """
    pragma solidity ^0.4.24;
    contract A {
        uint256 constant TOTAL = 1000;
        function f(uint256 x) public pure returns (uint256) {
            uint256 a = 2 * 32;        // both literals -> folded
            uint256 b = TOTAL * 16;    // constant * literal -> folded
            uint256 c = x * 4;         // runtime -> real opportunity
            return a + b + c;
        }
    }
    """,
    {"potential_bitshift_optimization": 1},
    "main5.py reported all three; only the runtime multiplication can save gas.",
)


case(
    "mappings and arrays occupy a full slot and never pack",
    """
    pragma solidity ^0.4.24;
    contract T {
        uint8 a;
        mapping(address => uint256) balances;   // NOT a 20-byte address
        uint8 b;
    }
    """,
    {"inefficient_storage_slots": 1},
    "A descendant search for ElementaryTypeNameContext reached into the mapping KEY type "
    "and sized the mapping as address(20), letting it pack with small variables.",
)

case(
    "array declarations take the variable name, not the type name",
    """
    pragma solidity ^0.4.24;
    contract T { struct Guess { uint x; } Guess[] public guesses; uint256 b; }
    """,
    {"inefficient_storage_slots": 0},
    "",
)

case(
    "a variable named constantRate is not a constant",
    """
    pragma solidity ^0.4.24;
    contract T { uint8 constantRate; uint256 b; uint8 c; }
    """,
    {"inefficient_storage_slots": 1},
    "",
)


case(
    "zero-init inside a constructor clears nothing and earns no refund",
    """
    pragma solidity ^0.4.24;
    contract A {
        uint256 total;
        constructor() public { total = 0; }        // slot already zero: no refund
        function reset() public { total = 0; }     // real reset: refund
    }
    """,
    {"gas_refund": 1},
    "",
)

case(
    "calldata is only legal for external parameters",
    """
    pragma solidity ^0.5.2;
    contract A {
        function pub(bytes memory d) public returns (uint) { return d.length; }
        function ext(bytes memory d) external returns (uint) { return d.length; }
    }
    """,
    {"inefficient_memory_usage": 1},
    "main5.py accepted any non-internal/private function, proposing a rewrite that does "
    "not compile for public functions in Solidity < 0.6.9.",
)


case(
    "pre-0.5.0 constructors (function named after the contract) also clear nothing",
    """
    pragma solidity ^0.4.24;
    contract CentraSale {
        uint256 operation; uint256 cap;
        function CentraSale() { operation = 0; cap = 0; }   // old-style constructor
        function reset() public { operation = 0; }          // real reset
    }
    """,
    {"gas_refund": 1},
    "Found by held-out manual validation: only the `constructor` keyword form was excluded.",
)


# ===========================================================================
# Revision 1: semantic applicability of the rewrites
# ===========================================================================

case(
    "R1: signed division is not a shift",
    """
    pragma solidity ^0.8.0;
    contract A {
        int256 s;
        function f(int256 x, uint256 y) external view returns (int256, uint256, int256) {
            return (x / 2, y / 4, s / 8);
        }
    }
    """,
    {"potential_bitshift_optimization": 1, "potential_bitshift_optimization_rejected": 2,
     "potential_bitshift_optimization_conditional": 0},
    "SAR rounds towards -inf, SDIV towards zero: -3/2 == -1 but -3>>1 == -2.",
)

case(
    "R1: checked multiplication is conditional, unchecked is safe",
    """
    pragma solidity ^0.8.4;
    contract A {
        function f(uint256 y) external pure returns (uint256 a, uint256 b) {
            a = y * 4;
            unchecked { b = y * 8; }
        }
    }
    """,
    {"potential_bitshift_optimization": 2, "potential_bitshift_optimization_conditional": 1},
    "From 0.8.0 `y * 4` reverts on overflow and `y << 2` does not.",
)

case(
    "R1: pre-0.8 multiplication wraps, so the shift is exact",
    """
    pragma solidity ^0.4.24;
    contract A { function f(uint256 y) public pure returns (uint256) { return y * 4; } }
    """,
    {"potential_bitshift_optimization": 1, "potential_bitshift_optimization_conditional": 0},
    "",
)

case(
    "R1: types are resolved through casts, array elements and inherited state",
    """
    pragma solidity ^0.8.0;
    contract B { int128[] internal xs; }
    contract A is B {
        function f(uint256 i, uint256 y) external view returns (int256, int256, uint256) {
            return (xs[i] / 2, int256(y) / 4, uint256(y) / 8);
        }
    }
    """,
    {"potential_bitshift_optimization": 1, "potential_bitshift_optimization_rejected": 2},
    "",
)

case(
    "R1: unresolved operand type is reported as conditional",
    """
    pragma solidity ^0.8.0;
    contract A { function f() external view returns (uint256) { return g() / 2; }
                 function g() internal view returns (uint256) { return block.number; } }
    """,
    {"potential_bitshift_optimization": 1, "potential_bitshift_optimization_conditional": 1},
    "",
)

case(
    "R1: calldata rewrite rejected when the parameter is written",
    """
    pragma solidity ^0.8.0;
    contract A {
        function a(uint256[] memory xs) external pure returns (uint256) { xs[0] = 1; return xs[0]; }
        function b(bytes memory d) external pure returns (uint256) { return d.length; }
        function c(string memory s) external pure returns (string memory) { s = "x"; return s; }
    }
    """,
    {"inefficient_memory_usage": 1, "inefficient_memory_usage_rejected": 2},
    "calldata is read-only, so `xs[0] = 1` would not compile after the rewrite.",
)

case(
    "R1: struct parameters are candidates too; public needs >= 0.6.9",
    """
    pragma solidity ^0.8.0;
    contract A {
        struct S { uint256 a; uint256 b; }
        function e(S memory s) external pure returns (uint256) { return s.a; }
        function p(S memory s) public pure returns (uint256) { return s.b; }
        function q(bytes memory d) public pure returns (uint256) { return d.length; }
        function r() external pure returns (uint256) { return q("ab"); }
    }
    """,
    {"inefficient_memory_usage": 3, "inefficient_memory_usage_conditional": 1},
    "The submitted rule matched only string/bytes/array types. q() is called internally with a "
    "memory argument, so changing it to calldata is conditional.",
)

case(
    "R1: public virtual/override functions are conditional, external ones are not",
    """
    pragma solidity ^0.8.20;
    contract A {
        function p(bytes memory d) public pure virtual returns (uint256) { return d.length; }
        function o(uint256[] memory xs) public pure virtual override(B) returns (uint256) { return xs.length; }
        function e(bytes memory d) external pure virtual returns (uint256) { return d.length; }
    }
    """,
    {"inefficient_memory_usage": 3, "inefficient_memory_usage_conditional": 2},
    "solc >= 0.8.14 requires the same data location along the override chain of a non-external "
    "function, so changing one definition does not compile; external overrides may differ. The "
    "submitted rule missed both keywords because the grammar parses them as modifier invocations.",
)

case(
    "R1: parameter passed on to another call is conditional",
    """
    pragma solidity ^0.8.0;
    contract A {
        function e(bytes memory d) external pure returns (uint256) { return h(d); }
        function h(bytes memory d) internal pure returns (uint256) { return d.length; }
    }
    """,
    {"inefficient_memory_usage": 1, "inefficient_memory_usage_conditional": 1},
    "",
)

case(
    "R1: slot packing in an upgradeable contract is conditional",
    """
    pragma solidity ^0.8.0;
    contract Initializable { bool private _initialized; }
    contract V is Initializable {
        uint8 a; uint256 b; uint8 c;
        uint256[47] private __gap;
    }
    contract Plain { uint8 a; uint256 b; uint8 c; }
    """,
    {"inefficient_storage_slots": 2, "inefficient_storage_slots_conditional": 1},
    "Reordering a deployed implementation's variables corrupts its proxy's state.",
)

case(
    "R1: inherited variables occupy the first slots and are not reordered",
    """
    pragma solidity ^0.8.0;
    contract B { uint256 x; uint128 y; }
    contract A is B { uint128 z; uint256 w; }
    """,
    {"inefficient_storage_slots": 0},
    "z already fills the second half of B's slot 1, so A's layout is optimal; ignoring the "
    "inherited prefix would have reported a saving (z,w -> 2 slots vs 2 slots is no saving, "
    "but z packed with y is only visible with the prefix).",
)

case(
    "R1: constant detection uses keyword tokens, not text",
    """
    pragma solidity ^0.8.0;
    contract A { uint8 constantRate; uint256 b; uint8 c; }
    """,
    {"inefficient_storage_slots": 1},
    "A variable whose NAME contains 'constant' was treated as a constant by the text test.",
)


case(
    "R1: first-fit-decreasing packing, as the paper describes",
    """
    pragma solidity ^0.8.0;
    contract A { uint160 a; uint128 b; uint128 c; uint96 d; }
    """,
    {"inefficient_storage_slots": 1},
    "Declared order needs 3 slots (20 | 16+16 | 12). The submitted version compared it with "
    "sequential packing in decreasing order, also 3, and reported nothing; first-fit "
    "decreasing needs 2 (20+12 | 16+16).",
)


case(
    "R1: only the deployed (most-derived) constructor is counted",
    """
    pragma solidity ^0.8.0;
    contract Ownable { address o; constructor() { o = msg.sender; } }
    abstract contract Base { constructor() {} }
    contract Token is Ownable, Base { uint256 s; constructor() { s = 1; } }
    """,
    {"non_payable_constructor": 1, "non_payable_constructor_rejected": 2},
    "Measured: making only a base constructor payable saves 0 gas (calibration P1).",
)

case(
    "R1: pre-0.4.22 constructors are recognised",
    """
    pragma solidity ^0.4.18;
    contract Token { uint256 s; function Token() public { s = 1; } function f() public {} }
    contract Paid { function Paid() public payable {} }
    """,
    {"non_payable_constructor": 1},
    "The submitted rule matched only the `constructor` keyword.",
)


case(
    "R1: contract-typed and enum state variables pack (20 and 1 bytes)",
    """
    pragma solidity ^0.8.0;
    interface IERC20 { function totalSupply() external view returns (uint256); }
    contract A {
        enum State { Open, Closed }
        IERC20 token; uint256 fee; State state; uint256 cap; bool paused;
    }
    """,
    {"inefficient_storage_slots": 2},
    "Declared: token | fee | state | cap | paused = 5 slots; packed: token+state+paused | fee | "
    "cap = 3. The submitted version sized IERC20 and State as 32 bytes and found nothing.",
)

CASES.append((
    "R1: storage reset through storage pointers, not through locals",
    """
    pragma solidity ^0.8.0;
    contract A {
        struct U { uint256 a; } mapping(uint256 => U) m; uint256 t;
        function f(uint256 x) public {
            U storage u = m[x]; u.a = 0;       // clears storage through a pointer
            uint256 t = 5; delete t;            // shadows the state variable: no storage
            delete m[x];
        }
    }
    library L { struct C { uint256 v; } function r(C storage c) internal { c.v = 0; } }
    """,
    {"gas_refund": 3},
    "Found by the solc-AST recall oracle: the submitted tool missed u.a = 0 and c.v = 0 and "
    "credited `delete t` on a local.",
))
CASES.append((
    "R1: post-decrement with an arithmetic index; literal-only products are folded",
    """
    pragma solidity ^0.8.0;
    contract A {
        mapping(uint256 => uint256) s;
        function f(uint256 i, uint256 y) public returns (uint256) {
            s[i - 1]--;
            s[s[i]]++;
            y /= (2 * 10 ** 1);
            return y;
        }
    }
    """,
    {"post_increment": 2, "potential_bitshift_optimization": 0},
    "Found by the recall oracle: `s[i-1]--` was missed; `2 * 10 ** 1` is folded by solc.",
))


# --- R1: text checks must see words that follow a keyword ----------------------------
CASES.append((
    "R1: a write after `else` or `delete` is a write",
    """
    pragma solidity ^0.8.0;
    contract A {
        function f(uint256[] memory v, bool c) external { if (c) v[0] = 1; else v[1] = 2; }
        function g(uint256[] memory v, bool c) external { if (c) return; else v[1] = 2; }
        function h(bytes memory v) external { delete v; }
        function k(bytes memory v) external returns (bytes memory) { return v; }
        function s(bytes memory v) external { require(v.length > 1, "v = 1 (v) v++"); }
    }
    """,
    {"inefficient_memory_usage": 2, "inefficient_memory_usage_conditional": 0,
     "inefficient_memory_usage_rejected": 3},
    "`else v[1] = 2` was read as `elsev[1]=2`; string contents are not code.",
))
CASES.append((
    "R1: a parameter used in any part of an assembly statement is conditional",
    """
    pragma solidity ^0.8.0;
    contract A {
        function f(bytes memory b) external returns (uint256 z) {
            assembly { if gt(z, 1) { z := 1 } z := mload(add(b, 32)) }
        }
    }
    """,
    {"inefficient_memory_usage": 1, "inefficient_memory_usage_conditional": 1},
    "The assembly text was cut at the first closing brace.",
))

_PACK = "uint128 a; uint256 b; uint128 c;"
for _name, _source, _cond in (
        ("own initializer modifier", """contract A { %s uint256 done;
            modifier initializer() { require(done == 0); done = 1; _; }
            function initialize(uint128 x) public initializer { a = x; } }""", 1),
        ("a contract that inherits from it is upgradeable",
         "contract V { %s } contract Impl is Initializable, V { }", 1),
        ("named like an upgradeable contract", "contract VaultUpgradeable { %s }", 1),
        ("delegatecall in a base", """contract B { function x(address t, bytes memory d) public {
            t.delegatecall(d); } } contract A is B { %s }""", 1),
        ("delegatecall to itself is harmless", """contract A { %s
            function x(bytes memory d) public { address(this).delegatecall(d); } }""", 0),
        ("assembly that addresses a slot", """contract A { %s
            function x() public { assembly { sstore(a.slot, 1) } } }""", 1),
        ("a struct member called slot is not a slot", """contract A { %s
            struct S { uint256 slot; uint256 offset; } mapping(uint256 => S) m;
            function x() public { m[1].slot = m[1].offset; } }""", 0)):
    CASES.append(("R1: packing verdict, " + _name,
                  "pragma solidity ^0.8.0;\n" + _source % _PACK,
                  {"inefficient_storage_slots": 1, "inefficient_storage_slots_conditional": _cond},
                  "Layout sensitivity is decided on the inheritance chain in both directions."))


def check_informational():
    """R1: Storage Reset is counted but never credited as a potential saving."""
    from gaswise_core import INFORMATIONAL_PATTERNS
    src = """pragma solidity ^0.8.0;
    contract A { uint256 v; function f() external { v = 0; } }"""
    with tempfile.NamedTemporaryFile("w", suffix=".sol", delete=False) as fh:
        fh.write(src)
        path = fh.name
    try:
        res = GasWise().analyze_file(path)
    finally:
        os.unlink(path)
    ok = ("gas_refund" in INFORMATIONAL_PATTERNS and res["gas_refund_count"] == 1
          and res["gas_refund_savings"] == 0 and res["gas_savings"] == 0)
    return [] if ok else ["informational Storage Reset: count %d, savings %d, total %d" % (
        res["gas_refund_count"], res["gas_refund_savings"], res["gas_savings"])]


def run():
    gw = GasWise()
    failures = []
    for name, source, expected, note in CASES:
        with tempfile.NamedTemporaryFile("w", suffix=".sol", delete=False) as fh:
            fh.write(source)
            path = fh.name
        try:
            res = gw.analyze_file(path)
            for pattern, want in expected.items():
                # "<pattern>" checks the reported count; "<pattern>_conditional" and
                # "<pattern>_rejected" check the revision-1 applicability classes.
                got = res["%s_count" % pattern] if "%s_count" % pattern in res else res[pattern]
                if got != want:
                    failures.append("%-52s %s: expected %d, got %d" % (name, pattern, want, got))
        finally:
            os.unlink(path)

    total_assertions = sum(len(e) for _, _, e, _ in CASES)
    print("%d cases, %d assertions" % (len(CASES), total_assertions))
    failures += check_informational()
    if failures:
        print("\nFAILURES:")
        for f in failures:
            print("  " + f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(run())
