# GasWise: revision 1

This folder holds the revised tool, the new experiments and their results. The submitted version is
unchanged in `../submission/`; the code here started from a copy of it.

    cd code && pip install -r requirements.txt
    python3 gaswise.py Contract.sol                                 # verdict and estimate per finding
    python3 gaswise.py Contract.sol --solc 0.8.26 --optimizer on --loop-iterations 20
    python3 gaswise.py contracts/*.sol --json > findings.json

    # every table and number of the paper, from the published results
    python3 make_paper_tables.py --results ../results --out paper_tables

## What was added

| Topic | What was added | Where |
|---|---|---|
| Context-aware estimation | Savings of every pattern measured on a local node (anvil) for 7 compiler versions, optimizer off and on, and hard forks Berlin to Prague. An estimator that uses the pragma, optimizer setting, fork, loop iterations, calldata size, storage access pattern and code size, and keeps one-time and recurring savings apart. Validation on real contracts: every rewrite applied, deployed and executed. | `code/calibration/`, `code/estimator.py`, `code/estimate_corpus.py`, `code/exp7_*.py` |
| Recall, Memory-to-Calldata precision | An oracle built on the typed syntax tree and storage layout of `solc`, which shares no code with GasWise. It recompiles every memory-to-calldata rewrite and finds packing opportunities with an exact search. | `code/recall/` |
| Comparison and benchmark | GasWise, Slither, solhint and 4naly3er on the same 300 contracts, scored against the oracle: precision, recall, runtime and the share of the gas potential each tool finds. A comparison with GasSaver on the public PeCatch benchmark. | `code/exp5_*.py`, `code/exp5b_historical_tools.py`, `code/exp6_gassaver_pecatch.py` |
| Semantic constraints | A verdict (SAFE, CONDITIONAL, UNSAFE) for every finding: signedness and checked arithmetic for shifts, upgradeable and proxy layouts for packing, writes, aliases, internal calls and override rules for calldata. | `code/semantics.py`, `code/gaswise_core.py` |

GasSaver (Nguyen et al., BSCI 2022) is the tool that the PeCatch study ran. GaSaver (Zhao et al.,
IEEE Transactions on Sustainable Computing, 2023) is a different tool with a similar name. We found
no public release of either, so the comparison uses the findings that PeCatch released.

## Setup

Python 3.9 or later. The detector and the estimator need nothing else. The experiments run on one
machine, without a testnet:

    # static solc binaries (0.4.26, 0.5.17, 0.6.12, 0.7.6, 0.8.x) from
    #   https://github.com/ethereum/solidity/releases  ->  $SOLC_DIR/solc-<version>
    # exp5b also needs the 0.4 versions that some contracts pin: 0.4.18, 0.4.20, 0.4.21, 0.4.23, 0.4.24
    # anvil 1.5.1 from https://github.com/foundry-rs/foundry/releases  ->  $ANVIL
    #   (needed for the calibration and for the exp7 scripts)

The comparison also needs Slither 0.11.6 (`pip install slither-analyzer==0.11.6`), solhint 6.2.5
(`npm install solhint@6.2.5`) and 4naly3er (https://github.com/Picodes/4naly3er, commit 8a9d1eb).
Set `$SLITHER` and `$SOLHINT` to the two programs and `$FOURNALYZER` to the 4naly3er folder.

### Corpora

    # modern: 2,831 unique verified mainnet contracts, Solidity 0.8 or later
    OUT=modern_corpus code/build_modern_corpus.sh
    # historical: the 2,503 unique contracts of the submission, checked against its digests
    git clone https://github.com/ASSERT-KTH/smart-contract-dataset-resource3
    python3 code/build_historical_corpus.py --mirror smart-contract-dataset-resource3 --out historical

## Reproducing

All commands run from `code/`. `R` is a directory for the outputs.

    # tests
    python3 test_detection.py
    python3 test_estimator.py

    # Measure the savings, then print them as a table
    python3 calibration/calibrate_gas.py
    python3 calibration/summarize.py

    # detection and estimates on both corpora (RQ1, RQ2)
    python3 run_corpus.py --corpus ../modern_corpus --out $R/modern
    python3 run_corpus.py --corpus ../historical --out $R/historical
    python3 estimate_corpus.py --run $R/modern
    python3 estimate_corpus.py --run $R/historical
    python3 exp1b_adjudicated_sample.py --corpus ../historical --run $R/historical --out $R/exp1b

    # Recall. The first sample was used while developing the rules, the second was held out.
    python3 recall/oracle_solc.py --corpus ../modern_corpus --sample 300 --out $R/oracle_dev
    python3 recall/oracle_solc.py --corpus ../modern_corpus --sample 300 --exclude-run $R/oracle_dev --out $R/oracle_holdout
    python3 recall/summarize_recall.py --run $R/oracle_dev
    python3 recall/summarize_recall.py --run $R/oracle_holdout

    # Estimates against measured savings on real contracts
    python3 exp7_validate_estimates.py --corpus ../modern_corpus --exclude $R/oracle_dev $R/oracle_holdout --out $R/exp7_modern
    python3 exp7_validate_estimates.py --corpus ../historical --out $R/exp7_historical
    python3 exp7_report.py --run $R/exp7_modern --run $R/exp7_historical
    python3 exp7b_remeasure_table4.py --corpus ../historical --out $R/exp7_table4
    python3 exp7c_fixed_block_hash.py --run $R/exp7_historical --out $R/exp7c

    # Comparison with other tools. Runtimes need an otherwise idle machine.
    python3 exp5_tool_benchmark.py --oracle-run $R/oracle_holdout --out $R/exp5
    python3 exp5_tool_benchmark.py --oracle-run $R/oracle_holdout --out $R/exp5 --report
    python3 exp5_fp_categories.py --oracle-run $R/oracle_holdout --exp5 $R/exp5
    python3 exp5b_historical_tools.py --corpus ../historical --out $R/exp5b
    git clone https://github.com/PeCatch-Artifact/PeCatch-Artifact       # commit 15597b0
    python3 exp6_gassaver_pecatch.py --artifact PeCatch-Artifact --out $R/exp6

    # bytecode size, compiler version and scalability (RQ4)
    python3 exp3b_bytecode_size.py --out $R/bytecode_size.json
    python3 exp3_compiler_study.py --oracle-run $R/oracle_holdout --out $R/exp3
    python3 exp4_scalability.py --corpus ../historical --out $R/exp4

    # tables, figures and the numbers cited in the text (--help lists the inputs)
    python3 make_paper_tables.py --modern $R/modern --historical $R/historical ... --out $R/paper

`make_paper_tables.py` takes every number from the outputs above. It stops if a number is missing,
or if a statement that the paper makes in words does not hold in the data.

The samples of exp7 were drawn with a fixed seed after the estimator had been frozen, and exclude
every contract used before: those of both oracle samples, and the historical contracts on which the
estimator was developed (`results/validation/development_files.txt`; `--exclude` takes run folders).
`results/validation/frozen.sha256` holds the digests of the frozen files:

    sha256sum -c ../results/validation/frozen.sha256

The digests were computed again on 23 December 2026, because comments in two of the files had
changed; the code had not.

## Results

| Folder in `results/` | Contents | Script |
|---|---|---|
| `historical_corpus_results/`, `modern_corpus_results/` | Findings, rejected candidates and estimates of both corpora | `run_corpus.py`, `estimate_corpus.py` |
| `recall/`, `recall_holdout/` | Oracle comparison on the development and the held-out sample | `recall/oracle_solc.py` |
| `validation/` | Estimated and measured savings of both fresh samples, the repeated measurements of the submitted Table 4, and the check with a constant block hash | `exp7_*.py`, `exp7b`, `exp7c` |
| `tool_benchmark/` | Findings, runtimes and scores of the four tools on the held-out sample | `exp5_*.py` |
| `historical_tools/` | The four tools on 100 historical contracts | `exp5b` |
| `gassaver_pecatch/` | GasWise and GasSaver on the PeCatch projects | `exp6` |
| `bytecode_size/`, `compiler_study/`, `scalability/` | Bytecode sizes, compiler versions, runtime and memory by corpus size | `exp3b`, `exp3`, `exp4` |
| `adjudicated_sample/` | What the revised tool says about the 191 findings reviewed by hand | `exp1b` |

The calibration measurements are in `code/calibration/`. Large files are compressed. Paths in the
results are relative to the corpus folders.

## Detector changes since the submission

Each change has a regression case in `code/test_detection.py`.

| Pattern | Change | Reason |
|---|---|---|
| Non-payable constructor | Counted only for contracts that no contract in the file inherits from; constructors of base contracts are rejected. Constructors written before Solidity 0.4.22 are recognized. | The compiler emits the payment check only for the deployed contract, so the submitted version counted some constructors twice (its Table 4 shows 400 estimated against about 200 measured). |
| Memory to calldata | Every memory parameter, structs included, of external functions, and of public functions from Solidity 0.6.9. UNSAFE if the parameter is written. CONDITIONAL if the function is called internally, takes part in an override chain that would no longer compile, passes the parameter on, or uses it in assembly. | The submitted version missed most candidates of current contracts and did not check whether the rewrite compiles. |
| Post increment | Index expressions with operators or nested brackets, such as `a[i-1]--`. | Recall |
| Bit shifting | Division of a signed value is UNSAFE, because an arithmetic shift rounds differently. Checked multiplication and operands of unknown type are CONDITIONAL. Products of literals are not reported, because the compiler folds them. | The rewrite must not change the behavior |
| Storage reset | Clears through `storage` references are found; `delete` on memory or a local variable is not counted. The pattern is informational: an existing clear already earns its refund, so no saving is credited. | Recall, precision and the savings totals |
| Storage-slot packing | Inherited variables, sizes of contract and enum types, constants and immutables are read from the syntax tree, and the packing is computed rather than assumed. CONDITIONAL if the layout is visible outside the contract: proxies, `delegatecall`, storage gaps and assembly that addresses slots, in the contract or in any contract of its inheritance chain. | The rewrite must not change the behavior |

The full text of a function is now read from the source rather than from the token stream, which
had dropped the whitespace that some of the checks rely on.
