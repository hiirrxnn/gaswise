#!/usr/bin/env python3
"""
What the revised detector says about the 191 detections adjudicated by hand (paper Table 3).

The manual adjudication was made on the findings of an earlier version of the detector. This
script looks every adjudicated finding up in the output of the current version: reported as
safe or conditional, rejected with a reason, or no longer reported.

    python3 exp1b_adjudicated_sample.py --corpus HISTORICAL --run RUN [--out DIR]

RUN is the run_corpus.py output for the historical corpus.
"""

import argparse
import collections
import csv
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SHEET = os.path.join(HERE, "..", "..", "submission", "validation",
                     "exp1_adjudication_sheet_final_ADJUDICATED.csv")
csv.field_size_limit(10 ** 9)


def load(run, name):
    out = collections.defaultdict(list)
    for r in csv.DictReader(open(os.path.join(run, name))):
        out[(r["file"], r["pattern"], r["line"])].append(r)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    found, rejected = load(a.run, "detections.csv"), load(a.run, "rejected.csv")
    report = {r["full_path"]: r["sha256"] for r in csv.DictReader(open(
        os.path.join(a.run, "report.csv")))}
    counts, notes = collections.defaultdict(collections.Counter), []
    for r in csv.DictReader(open(SHEET)):
        path = os.path.join(a.corpus, r["path"].split("/", 1)[1])
        assert report[path].startswith(r["sha256_8"]), path
        key = (path, r["pattern"], r["line"])
        same = [d for d in found.get(key, []) if d["snippet"][:60] ==
                r["matched_expression"][:60]] or found.get(key, [])
        if not same and r["pattern"] == "inefficient_storage_slots":
            same = [d for k, v in found.items() if k[0] == path and k[1] == r["pattern"]
                    for d in v if d["contract"] in r["matched_expression"]]
        if same:
            status = same[0]["applicability"]
        elif key in rejected:
            status = "rejected"
            notes.append((r["pattern"], r["contract_file"], r["line"],
                          rejected[key][0]["reason"]))
        else:
            status = "not reported"
            notes.append((r["pattern"], r["contract_file"], r["line"],
                          r["matched_expression"][:80]))
        counts[r["pattern"]][status] += 1
    cols = ["safe", "conditional", "rejected", "not reported"]
    md = ["| Pattern | Adjudicated | %s |" % " | ".join(cols), "|---|---|" + "---|" * len(cols)]
    for p, c in counts.items():
        md.append("| %s | %d | %s |" % (p, sum(c.values()), " | ".join(str(c[k]) for k in cols)))
    tot = sum(counts.values(), collections.Counter())
    md.append("| all | %d | %s |" % (sum(tot.values()), " | ".join(str(tot[k]) for k in cols)))
    md += ["", "Rejected or not reported:", ""] + ["- %s %s:%s: %s" % x for x in notes]
    print("\n".join(md))
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        json.dump({"per_pattern": counts, "total": tot, "notes": notes},
                  open(os.path.join(a.out, "adjudicated_sample.json"), "w"), indent=1)
        open(os.path.join(a.out, "adjudicated_sample.md"), "w").write("\n".join(md) + "\n")


if __name__ == "__main__":
    main()
