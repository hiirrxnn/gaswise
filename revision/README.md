# GasWise: revision 1

This folder holds the revised tool and the new experiments. The submitted
version is unchanged in `../submission/` and tagged `submitted-v1`. Everything here starts
from a copy of `../submission/code`.

| Topic | What was added | Where |
|---|---|---|
| Semantic constraints | Three-valued applicability (SAFE / CONDITIONAL / UNSAFE) for every detection. Signedness and checked-arithmetic analysis for bit shifts. Write, alias and internal-call checks for memory to calldata. Upgradeability checks for slot packing. Inherited storage prefix and real first-fit-decreasing packing. Constructor counted only for the deployed contract. | `code/semantics.py`, `code/gaswise_core.py` |
| Context-aware estimation | Per-pattern savings measured on a real node (anvil) for 7 compiler versions, optimizer on and off, and hard forks Berlin to Prague. The measurements drive an estimator that takes the contract's pragma, optimizer setting, fork, loop iterations, calldata size and storage access pattern (warm or cold, co-written or co-read). | `code/calibration/`, `code/estimator.py`, `code/estimate_corpus.py` |
| Recall and Memory-to-Calldata precision | An independent oracle built on the solc typed AST and storage layout. It shares no code with GasWise. It confirms memory-to-calldata candidates by recompiling the rewritten source, and it finds packing with an exact optimum. | `code/recall/oracle_solc.py`, `code/recall/summarize_recall.py`, `results/recall_holdout/` |
| Shared-benchmark comparison | (pending: Slither, solhint, 4naly3er on the same benchmark) | `code/exp2_tool_comparison.py` |

## Setup

Python 3.9 or later, plus the static solc binaries and Foundry's `anvil` (calibration only).

    pip install -r code/requirements.txt
    # solc static binaries from https://github.com/ethereum/solidity/releases -> SOLC_DIR/solc-<version>
    # anvil from https://github.com/foundry-rs/foundry/releases

## Reproducing

    cd code
    python3 test_detection.py                                  # 36 cases, 48 assertions -> ALL PASS
    python3 run_corpus.py --corpus <dir of .sol> --out <run>   # detections.csv, rejected.csv, stats.json
    python3 calibration/calibrate_gas.py                       # -> calibration/calibration.json (900 records)
    python3 calibration/summarize.py                           # -> calibration/calibration.md
    python3 estimate_corpus.py --run <run>                     # -> estimates.csv, estimates_summary.md
    python3 recall/oracle_solc.py --corpus <dir> --sample 300 --out <dev run>
    python3 recall/oracle_solc.py --corpus <dir> --sample 300 --exclude-run <dev run> --out <held-out run>
    python3 recall/summarize_recall.py --run <held-out run>     # -> recall.md (Wilson CIs)

The modern corpus (2,831 unique verified mainnet contracts, from the smart-contract-sanctuary
prefixes 00 to 02) is rebuilt by `code/build_modern_corpus.sh`.

## Detector changes since the submission

Each change has a regression case in `code/test_detection.py`.

| Pattern | Change | Effect |
|---|---|---|
| Non-payable constructor | Count only constructors of contracts that are not inherited in-file. Base constructors go to `rejected`. Recognise pre-0.4.22 constructors. | Removes over-counting, which the paper's Table 4 shows as 400 estimated versus about 200 measured. |
| Memory to calldata | Any memory parameter, including structs, of external functions, or of public functions where solc >= 0.6.9. UNSAFE if the parameter is written. CONDITIONAL if the function is called internally, is virtual or override, passes the parameter on, or uses it in assembly. Bodiless functions are skipped. | Every SAFE candidate in the oracle sample compiled after the rewrite. |
| Post increment | Index expressions with operators or nested brackets, such as `a[i-1]--`. | Recall |
| Bit shifting | Signed division is UNSAFE because SAR rounds differently from SDIV. Checked multiplication is CONDITIONAL. Unresolved types are CONDITIONAL. Literal-only products are treated as constant-folded. | The rewrite must not change the behaviour |
| Storage reset | Clearing through `storage` pointers is detected. `delete` on a memory or stack local is not counted. The pattern is now informational: existing clears have already earned their refund, so they are counted but never credited as a potential saving (`INFORMATIONAL_PATTERNS`). | Recall, precision, and the savings totals |
| Slot packing | Inherited prefix, contract and enum sizes, constant and immutable keywords read from tokens, real first-fit-decreasing packing. CONDITIONAL for upgradeable layouts. | The rewrite must not change the behaviour |
