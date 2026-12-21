### TABLE V. Manual Validation of GasWise Detections

Sample: 100 contracts drawn at random (seed 424242) from the 1,676 unique clean-parse contracts; up to 40 detections adjudicated per pattern.

| Gas-Expensive Pattern | Detections in Sample | Adjudicated | True Positives | False Positives | Precision (%) | 95% CI |
| --- | --- | --- | --- | --- | --- | --- |
| Non-Payable Constructor | 66 | 40 | 40 | 0 | 100.0 | [91.2, 100.0] |
| Memory to Calldata | 0 | 0 | - | - | n/a (no instances in sample) | - |
| Post Increment | 234 | 40 | 40 | 0 | 100.0 | [91.2, 100.0] |
| Bit Shifting | 89 | 40 | 40 | 0 | 100.0 | [91.2, 100.0] |
| Storage Reset (Gas Refund) | 144 | 40 | 40 | 0 | 100.0 | [91.2, 100.0] |
| Storage Slot Packing | 31 | 31 | 31 | 0 | 100.0 | [89.0, 100.0] |
| **Overall** | **564** | **191** | **191** | **0** | **100.0** | **[98.0, 100.0]** |

Recall is not reported: establishing it would require an exhaustive hand-annotation of every gas-expensive construct in the sampled contracts, which was not performed. This is stated as a limitation rather than estimated.

#### Validation history

| Round | Seed | Role | Adjudicated | False Positives | Precision (%) |
| --- | --- | --- | --- | --- | --- |
| R1 discovery | 20260806 | discovery; sheet regenerated post-fix - not a precision estimate | 200 | 0 | 100.0 |
| R2 held-out | 99991 | held-out, before final fix | 200 | 1 | 99.5 |
| R3 held-out | 424242 | held-out, reported | 191 | 0 | 100.0 |
