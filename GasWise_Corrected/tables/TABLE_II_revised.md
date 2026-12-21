### TABLE II (revised). Gas Usage Comparison Before and After Optimization Using GasWise

The **Remix Actual** columns are unchanged - they are direct measurements in the Remix IDE. The three **GasWise** columns are recomputed with the corrected detector; the originals were derived from pattern counts that included the defects listed in MENTOR_BRIEFING.md.

| Pattern | Contract | Cost Type | GasWise Est. Before | Remix Actual Before | GasWise Est. After | Remix Actual After | GasWise Savings (revised) | Remix Savings | Ratio GasWise/Remix |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 587.sol | Deployment | 358735 | 630933 | 339135 | 630740 | **19600** | 193 | 101.55 |
| 1 | 6811.sol | Deployment | 2850742 | 2866481 | 2845542 | 2866271 | **5200** | 210 | 24.76 |
| 2 | 9994.sol | Execution | 5105295 | 454171 | 5094325 | 453401 | **10970** | 770 | 14.25 |
| 2 | 6534.sol | Execution | 2763664 | 583381 | 2758464 | 582152 | **5200** | 1229 | 4.23 |
| 3 | 33501.sol | Deployment | 3631415 | 191070 | 3601577 | 190048 | **29838** | 1022 | 29.20 |
| 3 | 571.sol | Deployment | 3274080 | 3246950 | 3273859 | 3242621 | **221** | 4329 | 0.05 |
| 4 | 1263.sol | Deployment | 2153725 | 226807 | 2134491 | 221115 | **19234** | 5692 | 3.38 |
| 5 | 31565.sol | Execution | 1055124 | 455882 | 935839 | 436489 | **119285** | 19393 | 6.15 |
| 6 | 1654.sol | Deployment | 2516928 | 374204 | 2477626 | 353224 | **39302** | 20980 | 1.87 |
| 6 | 1155.sol | Deployment | 4550032 | 424713 | 4524801 | 403954 | **25231** | 20759 | 1.22 |

**Agreement with measured savings improved.** Ratio of estimated to Remix-measured saving: median 28.7x before correction, 5.2x after; mean 102.0x before, 18.7x after.

The original Table II required a dedicated subsection explaining why the tool's estimates exceeded measured savings by one to three orders of magnitude. Much of that gap was defect, not architecture: the corrected estimator agrees with measurement to within a factor of 1.2 for 1155.sol (25,231 vs 20,759) and 1.9 for 1654.sol.

One case now under-estimates: 571.sol, where the only detections are 13 post-increment instances (221 gas estimated) against 4,329 gas measured. Either the optimised version used for the Remix measurement changed more than the post-increment sites, or the 17-gas-per-instance constant is too low. This should be resolved before submission - it is the clearest evidence bearing on the post-increment constant.
