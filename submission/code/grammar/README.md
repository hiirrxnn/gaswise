# Extended Solidity grammar

The original `Solidity.g4` targeted Solidity 0.5 and earlier and rejected most contemporary
sources. ANTLR's error recovery still returns a partial tree in that case, so detection would
run over incomplete parses without a visible failure. This grammar extends it to Solidity 0.8.

| Measurement | Original grammar | Extended grammar |
|---|---|---|
| Modern (>=0.8) contracts parsing with no recovery error, n = 2,831 | 32 (1.1%) | 2,589 (91.5%) |
| Historical (<0.8) sample parsing with no recovery error, n = 400 | 23.0% | 98.8% |
| Primary corpus parsing with no syntax error, n = 2,503 | - | 2,445 (97.7%) |
| `test_detection.py` | 19/19 | 19/19 |

No detection rule changed.

## What was added

All additive — no existing parser rule renamed or removed, so every XPath in `gaswise_core.py`
matches the same context classes.

| Construct | Since | Note |
|---|---|---|
| NatSpec in any position | — | was a visible token allowed only before contract/function/event; now on the hidden channel |
| `receive()` / `fallback()` | 0.6 | lost the `function` keyword |
| `virtual` / `override` | 0.6 | on functions and modifiers, including `override(A, B)` |
| `immutable` | 0.6 | on state variables |
| `try` / `catch` | 0.6 | released from `ReservedKeyword` |
| `payable(addr)` cast | 0.6 | |
| `f{value: v}(args)` call options | 0.6 | the single largest source of failures after NatSpec |
| `gwei` | 0.6.11 | |
| `unchecked { }` | 0.8 | |
| custom `error` + `revert Err()` | 0.8.4 | |
| user-defined value types | 0.8.8 | |
| `using A for B global` | 0.8.13 | |
| Yul `x.slot`, `x.offset` | — | dotted member access inside `assembly` |
| `pragma solidity ^0.8` | — | two-component versions; fixed in the parser, since widening `VersionLiteral` in the lexer makes `0.03` lex as a version |
| file-level functions, constants, enums, structs | 0.7 | |
| `abstract contract` | 0.6 | |

Every one of the new keywords stays legal as an ordinary identifier — `error` and `revert` in
particular are common variable names in older contracts.

## Files

- `Solidity.g4`: extended grammar
- `Solidity.g4.diff`: diff against the original grammar
- `patch_grammar.py`: applies the extension to the original grammar, each edit labelled

The generated `SolidityLexer.py`, `SolidityParser.py` and `SolidityListener.py` in `code/` were
produced with ANTLR 4.13.2. To regenerate them:

    antlr4 -Dlanguage=Python3 Solidity.g4
