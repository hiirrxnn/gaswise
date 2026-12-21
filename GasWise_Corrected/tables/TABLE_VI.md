### TABLE VI. Comparison with Existing Tools

Both tools were run on the SAME 100 randomly selected unique contracts (seed 20260806), on one machine, in one session. Every value below is measured. Slither was driven through solc 0.4.26 / 0.5.17 / 0.6.12 / 0.8.26, selected per contract from the declared pragma.

| Tool | Analysis Level | Auto Gas Estimation | Contracts Successfully Analysed | Gas / Optimization Findings | Avg Runtime (s/contract) |
| --- | --- | --- | --- | --- | --- |
| GasWise (this work) | Source AST (ANTLR + XPath) | Yes | 100 / 100 | 638 | 0.777 |
| Slither 0.11.6 | Source AST (compiler IR) | No | 87 / 100 | 290 | 3.670 |

Slither reported 6894 findings in total across the contracts it analysed, of which 290 carry impact "Optimization"; only that subset is comparable to GasWise, whose scope is gas alone.

Slither could not analyse 13 of 100 contracts (13%): it requires successful compilation, and these are 0.4.x-era sources that fail to compile. GasWise analysed 100 of 100 (100%) because it works on the parse tree and needs no compiler. This difference in applicability is itself a result, and is why the 'contracts successfully analysed' column is reported rather than assumed equal.

SmartCheck is not included: it is distributed as a JVM artifact that is no longer maintained or installable from its published source, so no measured row could be produced for it. It is discussed qualitatively in Table IV rather than given fabricated numbers here.
