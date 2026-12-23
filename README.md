# GasWise

GasWise is a static analysis tool for Solidity. It parses source code with an extended Solidity
grammar (ANTLR), detects gas-expensive code patterns, and estimates the gas each one costs.
This repository holds the tool, the experiment scripts, their results and the paper source.

## Layout

| Path | Contents |
|---|---|
| `GasWise_Corrected/` | Corrected tool and experiments: `code/`, `results/`, `tables/`, `validation/`, plus notes on the paper corrections |
| `revision/` | The revised tool with applicability checks and a calibrated gas estimator, the new experiments and their results; start with `revision/README.md` |
| `submission/` | The submitted version: `code/`, `paper/`, `results/`, `validation/` and its own README with setup and reproduction steps |
| `tool-code/` | The earlier tool: ANTLR grammar and generated parser, the optimiser and analysis scripts, and their CSV reports |
| `paper/` | `GasWise_FINAL.tex`, the result tables (`TABLE_*.md`) and the manual validation CSVs (`task1_*`) |

## Datasets

The evaluation datasets aren't in this repository because of their size. They are kept locally:
`Dataset.zip` (Smart-Contract-Dataset), `gaswise_official_dataset/`, `modern_corpus/` and the
large corpus used by `tool-code/run_huge_dataset.py`. `submission/README.md` says where
`Dataset.zip` goes for reproduction. PDFs, Word documents, screenshots and virtual
environments are also left out; recreate an environment with `pip install -r
submission/code/requirements.txt`.
