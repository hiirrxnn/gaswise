# GasWise and GasSaver on the PeCatch benchmark

Nine open-source projects (383 source files after removing tests and mocks). GasSaver output and its true/false-positive adjudication come from the PeCatch artifact; GasWise was run on the same trees.

| | Memory parameters |
|---|---|
| GasSaver, adjudicated true (external-function) | 58 |
| ... also reported by GasWise | 58 (3 SAFE, 55 CONDITIONAL) |
| GasWise candidates not reported by GasSaver | 21 |

Recompiling each project file with the single parameter changed to calldata:

| Candidates | SAFE: compiles | SAFE: fails | CONDITIONAL: compiles | CONDITIONAL: fails | Not checkable |
|---|---|---|---|---|---|
| also reported by GasSaver | 1 | 0 | 34 | 20 | 3 |
| GasWise only | 0 | 0 | 3 | 13 | 5 |

Other GasSaver findings: constant-restrict-modification 2, external-function 33, state-data-arrangement 1, struct-data-arrangement 5. GasWise has no struct-field packing or constant-modification rule; it reports no state-variable packing in these projects (GasSaver's single state-data-arrangement finding was adjudicated a false positive).
