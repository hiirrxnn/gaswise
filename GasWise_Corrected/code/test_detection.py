"""
Ground-truth unit tests for GasWise detection.

Every case here is hand-verifiable from the Solidity snippet. Run with:
    python3 test_detection.py

These tests are the evidence that the corrected detector reports exactly the instances a
human reviewer would mark, and they fail against the original main5.py logic (each test
names the defect it pins down).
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
                got = res["%s_count" % pattern]
                if got != want:
                    failures.append("%-52s %s: expected %d, got %d" % (name, pattern, want, got))
        finally:
            os.unlink(path)

    total_assertions = sum(len(e) for _, _, e, _ in CASES)
    print("%d cases, %d assertions" % (len(CASES), total_assertions))
    if failures:
        print("\nFAILURES:")
        for f in failures:
            print("  " + f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(run())
