"""
Build the evaluation dataset manifest.

The dataset shipped in the project is the Messi-Q/Smart-Contract-Dataset tree. As unpacked it
contains three kinds of files that must not be counted as contracts:

  1. macOS AppleDouble resource forks (`._NAME.sol`) created when the archive was zipped on macOS.
     These end in `.sol` but are binary metadata, not Solidity. os.listdir-based collection in the
     earlier scripts counted them.
  2. An entire `__MACOSX/` mirror directory of the same resource forks.
  3. Exact duplicate contracts: the same contract file appears under several vulnerability-category
     folders.

This script produces a manifest of contracts deduplicated by SHA-256 of file content, which is the
defensible definition of "unique smart contracts analysed".
"""

import os
import csv
import json
import hashlib

DATASET_ROOT = os.environ.get(
    "GASWISE_DATASET",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Dataset"),
)
OUT_MANIFEST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dataset_manifest.csv")
OUT_STATS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dataset_stats.json")


# Hand-optimised variants written for the manual comparison (paper Table II). They are not
# independently deployed contracts and are excluded from the corpus.
EXCLUDED_SUFFIX = "_optimized.sol"
EXCLUDED = []


def collect(root):
    paths = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in ("__MACOSX", ".idea", ".git")]
        if "__MACOSX" in dirpath:
            continue
        for fn in filenames:
            if fn.endswith(".sol") and not fn.startswith("._"):
                if fn.endswith(EXCLUDED_SUFFIX):
                    EXCLUDED.append(os.path.join(dirpath, fn))
                    continue
                paths.append(os.path.join(dirpath, fn))
    return sorted(paths)


def main():
    all_paths = collect(DATASET_ROOT)

    by_hash = {}
    empty = 0
    for p in all_paths:
        with open(p, "rb") as fh:
            raw = fh.read()
        if not raw.strip():
            empty += 1
            continue
        h = hashlib.sha256(raw).hexdigest()
        by_hash.setdefault(h, []).append(p)

    # canonical representative = lexicographically first path, for reproducibility
    rows = []
    for h, paths in sorted(by_hash.items()):
        rep = sorted(paths)[0]
        rows.append({
            "sha256": h,
            "path": rep,
            "copies_in_dataset": len(paths),
            "category": os.path.basename(os.path.dirname(rep)),
        })
    rows.sort(key=lambda r: r["path"])

    with open(OUT_MANIFEST, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["sha256", "path", "copies_in_dataset", "category"])
        w.writeheader()
        w.writerows(rows)

    stats = {
        "dataset_root": DATASET_ROOT,
        "sol_files_found": len(all_paths) + len(EXCLUDED),
        "hand_optimised_variants_excluded": len(EXCLUDED),
        "sol_files_after_exclusions": len(all_paths),
        "empty_files_skipped": empty,
        "unique_contracts_by_sha256": len(rows),
        "duplicate_copies_removed": len(all_paths) - empty - len(rows),
    }
    with open(OUT_STATS, "w", encoding="utf-8") as fh:
        json.dump(stats, fh, indent=2)

    for k, v in stats.items():
        print("%-48s %s" % (k, v))
    print("\nmanifest -> %s" % OUT_MANIFEST)


if __name__ == "__main__":
    main()
