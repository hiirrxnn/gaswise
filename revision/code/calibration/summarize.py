"""Render calibration.json as calibration.md: saving per pattern/scenario for each compiler and
optimizer setting on the latest fork, plus the spread across forks."""
import json, collections, os
HERE = os.path.dirname(os.path.abspath(__file__))
recs = json.load(open(os.path.join(HERE, "calibration.json")))
V = ["0.4.26", "0.5.17", "0.6.12", "0.7.6", "0.8.20", "0.8.26", "0.8.30"]
rows = collections.OrderedDict()
forks = collections.defaultdict(list)
for r in recs:
    tgt = r.get("evm_target", "")
    sc = r["scenario"] + ("" if (not tgt or tgt.endswith("(default)")) else " [evm=%s]" % tgt)
    key = (r["pattern"], sc, r["unit"])
    forks[(key, r["solc"], r["optimizer"])].append((r["fork"], r["saving"]))
    if r["fork"] == "PRAGUE":
        rows.setdefault(key, {})[(r["solc"], r["optimizer"])] = r["saving"]
out = ["# Measured per-pattern gas savings (anvil, PRAGUE fork)", "",
       "Each cell: saving with optimizer off / on. `-` = rewrite not expressible in that version.",
       "Fork spread: largest difference between forks (Berlin..Prague) for the same cell.", "",
       "| Pattern | Scenario | Unit | " + " | ".join(V) + " | Fork spread |",
       "|---|---|---|" + "---|" * len(V) + "---|"]
for (p, sc, unit), cells in rows.items():
    vals = []
    spread = 0
    for v in V:
        a, b = cells.get((v, False)), cells.get((v, True))
        vals.append("-" if a is None else "%g / %g" % (a, b))
        for o in (False, True):
            fs = forks.get(((p, sc, unit), v, o), [])
            if fs:
                spread = max(spread, max(x for _, x in fs) - min(x for _, x in fs))
    out.append("| %s | %s | %s | %s | %g |" % (p, sc, unit, " | ".join(vals), spread))
open(os.path.join(HERE, "calibration.md"), "w").write("\n".join(out) + "\n")
print("\n".join(out))
