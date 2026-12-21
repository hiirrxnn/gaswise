# GasWise: paper and code

GasWise is a static analysis tool that detects six gas-expensive patterns in Solidity source
code and estimates the gas each one costs. This folder holds the paper, the tool, the evaluation
corpus and the outputs behind every number in the paper.

| Path | Contents |
|---|---|
| `paper/GasWise_FINAL.tex` | Paper source (IEEE TAI template; figures, class file and bibliography are in the Overleaf project) |
| `code/` | GasWise (`gaswise_core.py`), the generated Solidity parser, and the experiment scripts |
| `code/grammar/` | Extended Solidity grammar (0.4 to 0.8) and how it was produced |
| `Dataset.zip` | Evaluation corpus as used (Smart-Contract-Dataset) |
| `results/` | Outputs behind the paper's numbers |
| `validation/` | Hand-adjudicated detections for the precision study |

## Setup

Python 3.9 or later.

    python3 -m venv venv
    source venv/bin/activate
    pip install -r code/requirements.txt
    unzip Dataset.zip

## Reproducing the main results

    cd code
    python3 test_detection.py      # 19 hand-verifiable cases -> ALL PASS
    python3 build_dataset.py       # 4,285 files -> 2,503 unique contracts
    python3 run_full_analysis.py   # resumable: re-run to continue if interrupted

`run_full_analysis.py` writes `aggregate_stats.json`, `gaswise_report.csv` (one row per
contract) and `gaswise_detections.csv` (one row per detection, with line number). The expected
output is in `results/`: 2,503 contracts, 2,445 parsed without syntax errors, 68.72% with at
least one pattern, 13,214 pattern instances, 42.35% with an estimated saving above 5,000 gas,
and the per-pattern counts of Table VI.

## Where each result comes from

| Paper | Script (in `code/`) | Output |
|---|---|---|
| Sec. IV-B.5, Table VI, Figs. 9-10 | `build_dataset.py`, `run_full_analysis.py` | `results/aggregate_stats.json`, `gaswise_report.csv`, `gaswise_detections.csv`, `dataset_manifest.csv` |
| Table IV (precision) | `exp1_build_sample.py`, `exp1_adjudicate.py` | `validation/` |
| Table V (vs. Slither) | `exp2_tool_comparison.py` | `results/exp2_gaswise_vs_slither_per_contract.json` |
| Table VI (severity) | `exp4_scalability.py` | computed from `results/gaswise_report.csv` |
| Table VII (compiler version) | `exp3_compiler_study.py --corpus <dir>` | not included |
| Table VIII (scalability) | `exp4_scalability.py --batch N` for each N, then with no arguments | not included |
| Sec. III-B.3 (5 gas per post-increment) | `measure_post_increment.py` | `results/post_increment_measurement.md` |
| Sec. IV-C, Figs. 9-10 (modern corpus) | `build_modern_corpus.sh`, then `run_full_analysis.py` | `results/modern_corpus_aggregate_stats.json` |
| Table II (estimate vs. Remix) | manual Remix transactions | - |

The precision study ran in three rounds of 100 random contracts each. Rounds 1 and 2
(`exp1_adjudication_sheet_ADJUDICATED.csv`, `*_heldout_*`) were used to develop the
adjudication procedure and to find false-positive classes, which were then fixed in the
detector. Round 3 (`*_final_*`, 191 detections, no false positives) is the held-out figure
reported in the paper.

## Optional requirements

Only the main results need nothing beyond Python. The other experiments also need:

- Table V: Slither (`pip install slither-analyzer`) and Node.js with npm solc builds per minor
  version, in the layout described at the top of `solc_shim.js`.
- Table VII and Sec. III-B.3: Node.js and npm solc builds; the install commands are in each
  script's header. `measure_post_increment.py` also needs `pip install pyrevm`.
- Sec. IV-C: git, to fetch the modern corpus with `build_modern_corpus.sh`.
