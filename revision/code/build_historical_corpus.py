#!/usr/bin/env python3
"""
Rebuild the historical corpus (2,503 unique contracts) from the public mirror of its source.

The submission lists every contract by its SHA-256 digest in results/dataset_manifest.csv. The
original release is no longer complete online, so the files are taken from the mirror

    git clone https://github.com/ASSERT-KTH/smart-contract-dataset-resource3    (commit ae7c2d7)

and each copy is checked against the manifest: a missing or different file stops the script.

Usage:  python3 build_historical_corpus.py --mirror smart-contract-dataset-resource3 --out DIR
"""

import argparse
import csv
import hashlib
import os
import shutil
import sys

MANIFEST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "submission",
                        "results", "dataset_manifest.csv")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mirror", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--manifest", default=MANIFEST)
    a = ap.parse_args()
    count = 0
    for row in csv.DictReader(open(a.manifest)):
        rel = row["path"].split("/", 1)[1]                 # without the leading "Dataset/"
        src, dst = os.path.join(a.mirror, rel), os.path.join(a.out, rel)
        if not os.path.exists(src):
            sys.exit("missing in the mirror: " + rel)
        if hashlib.sha256(open(src, "rb").read()).hexdigest() != row["sha256"]:
            sys.exit("differs from the manifest: " + rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
        count += 1
    print("%d contracts copied and verified" % count)


if __name__ == "__main__":
    main()
