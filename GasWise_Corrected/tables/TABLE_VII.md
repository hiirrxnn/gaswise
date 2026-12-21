### TABLE VII. Effect of Compiler Version on Gas-Expensive Patterns

Measured with the official solc 0.8.20 and 0.8.26 compilers. 9 contracts compiled cleanly under both. Bytecode sizes are read from solc output, not estimated.

| Compiler Version | Optimizer | Contracts | Mean Deployment Bytecode (bytes) | Mean Runtime Bytecode (bytes) | Mean GasWise Patterns |
| --- | --- | --- | --- | --- | --- |
| solc 0.8.20 | off | 9 | 1159.0 | 978.8 | 0.89 |
| solc 0.8.20 | on (200 runs) | 9 | 669.6 | 528.9 | 0.89 |
| solc 0.8.26 | off | 9 | 1148.8 | 970.2 | 0.89 |
| solc 0.8.26 | on (200 runs) | 9 | 658.9 | 525.3 | 0.89 |

**Compiler version effect (optimizer off):** total deployment bytecode 10431 B at 0.8.20 vs 10339 B at 0.8.26, a change of -0.88%. **With the optimizer on:** 6026 B vs 5930 B, -1.59%.

**Optimizer effect, which dominates the version effect:** enabling `--optimize` changes total deployment bytecode from 10339 B to 5930 B at solc 0.8.26 (-42.64%).

The GasWise column is identical across every row **by construction**: detection operates on the source parse tree and is independent of the compiler. It is shown to make that invariance explicit, not as an empirical finding. The empirical content of this table is the bytecode columns.

**Interpretation.** Moving from solc 0.8.20 to 0.8.26 does not remove the source-level inefficiencies GasWise reports: the patterns are properties of the source, and the compiler change alters emitted code size by -0.88% (optimizer off) and -1.59% (optimizer on). By contrast, enabling the optimizer changes it by -42.64%. The compiler version is therefore a second-order effect next to both the optimizer and the source-level inefficiencies GasWise targets; compiler upgrades and source-level optimisation are complementary rather than substitutes.

**Corpus limitation.** This experiment uses the 9 pattern-demonstration contracts in `MTP smart contracts/`, the only 0.8.x-era Solidity available in the project. The main 2,511-contract evaluation corpus cannot be used here: 93.5% of it declares Solidity 0.4.x and exactly 1 contract declares >= 0.8, and 0.4.x sources do not compile under 0.8.x at all. A larger modern corpus would strengthen this result.
