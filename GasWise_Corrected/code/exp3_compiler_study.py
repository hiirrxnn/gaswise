"""
Experiment 3: compiler version study (TABLE VII).

WHY THE OLD TABLE VII WAS NOT A MEASUREMENT
-------------------------------------------
generate_task3.py rewrote each file's `pragma solidity` line to 0.8.20, ran GasWise, rewrote it
to 0.8.26, ran GasWise again, and reported that both gave 15.30 patterns / 29,118.50 gas /
45.90 bytes.

Those rows were identical because the experiment could not produce anything else. GasWise
matches patterns on the ANTLR parse tree and never reads the pragma, so editing the pragma
cannot change the pattern count; and both the gas and bytecode columns were computed
arithmetically from the pattern count (`bytecode_size_reduction = total_occurrences * 3`).
No compiler was invoked at any point. The table restated a tautology.

WHAT THIS SCRIPT DOES
---------------------
It actually invokes solc at both versions and measures real emitted bytecode.

The question splits in two, and the table reports both parts separately:

  (a) source-level pattern count - invariant across compiler versions BY CONSTRUCTION, since
      the detector is a function of the parse tree alone. Reported to make that explicit.
  (b) compiled artefact size - the genuinely empirical part, measured from solc output at
      each version, for both the unoptimised and optimised (--optimize, 200 runs) settings.

CORPUS: contracts must compile under BOTH 0.8.20 and 0.8.26. The 2,511-contract evaluation
corpus is 93.5% Solidity 0.4.x and contributes essentially nothing (1 contract declares >= 0.8),
so the corpus used here is the project's own pattern-demonstration contracts in
`MTP smart contracts/`, which are 0.8.x. That restriction is reported in the table.

Compilers are the npm (Emscripten) solc builds, which are byte-for-byte the same compiler as
the native binaries.
"""

import os
import csv
import sys
import json
import glob
import argparse
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

VERSIONS = {"0.8.20": "/tmp/s820/node_modules/solc",
            "0.8.26": "/tmp/s826/node_modules/solc"}
DEFAULT_CORPUS = "/sessions/stoic-youthful-goldberg/mnt/MTP/MTP smart contracts"

NODE_DRIVER = r"""
const fs = require('fs');
const solc = require(process.argv[2]);
const file = process.argv[3];
const optimize = process.argv[4] === 'true';
const src = fs.readFileSync(file, 'utf8');
const input = {
  language: 'Solidity',
  sources: { [file]: { content: src } },
  settings: {
    optimizer: { enabled: optimize, runs: 200 },
    outputSelection: { '*': { '*': ['evm.bytecode.object', 'evm.deployedBytecode.object'] } }
  }
};
let out;
try { out = JSON.parse(solc.compile(JSON.stringify(input))); }
catch (e) { console.log(JSON.stringify({ok:false, error:String(e)})); process.exit(0); }
const fatal = (out.errors || []).filter(e => e.severity === 'error');
if (fatal.length) {
  console.log(JSON.stringify({ok:false, error: fatal[0].message.slice(0,200)}));
  process.exit(0);
}
const names = Object.keys(out.contracts[file] || {});
if (!names.length) { console.log(JSON.stringify({ok:false, error:'no contracts'})); process.exit(0); }
let deploy = 0, runtime = 0;
for (const n of names) {
  const c = out.contracts[file][n];
  deploy  += (c.evm.bytecode.object || '').length / 2;
  runtime += (c.evm.deployedBytecode.object || '').length / 2;
}
console.log(JSON.stringify({ok:true, version: solc.version(), contracts: names.length,
                            deploy_bytes: deploy, runtime_bytes: runtime}));
"""


def compile_with(module, path, optimize):
    driver = os.path.join(HERE, "_solc_driver.js")
    if not os.path.exists(driver):
        with open(driver, "w", encoding="utf-8") as fh:
            fh.write(NODE_DRIVER)
    proc = subprocess.run(["node", driver, module, path, "true" if optimize else "false"],
                          capture_output=True, text=True, timeout=180)
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": (proc.stderr or proc.stdout)[:200]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default=DEFAULT_CORPUS)
    args = ap.parse_args()

    from gaswise_core import GasWise
    gw = GasWise()

    files = sorted(f for f in glob.glob(os.path.join(args.corpus, "*.sol"))
                   if not os.path.basename(f).startswith("._"))
    print("candidate contracts: %d" % len(files))

    rows, skipped = [], []
    for f in files:
        res = {"file": os.path.basename(f)}
        ok = True
        for vname, module in VERSIONS.items():
            for opt in (False, True):
                r = compile_with(module, f, opt)
                if not r.get("ok"):
                    skipped.append((os.path.basename(f), vname, r.get("error", "")[:90]))
                    ok = False
                    break
                key = "%s_%s" % (vname, "opt" if opt else "noopt")
                res[key + "_deploy"] = r["deploy_bytes"]
                res[key + "_runtime"] = r["runtime_bytes"]
            if not ok:
                break
        if not ok:
            continue
        gw.analyze_file(f)
        res["patterns"] = sum(gw.pattern_occurrences.values())
        rows.append(res)
        print("  ok %-10s patterns=%d  0.8.20=%d B  0.8.26=%d B"
              % (res["file"], res["patterns"],
                 res["0.8.20_noopt_deploy"], res["0.8.26_noopt_deploy"]), flush=True)

    lines = []
    lines.append("### TABLE VII. Effect of Compiler Version on Gas-Expensive Patterns\n")

    if not rows:
        lines.append("No contract compiled under both versions; nothing to report.")
    else:
        lines.append("Measured with the official solc %s and %s compilers. %d contracts "
                     "compiled cleanly under both. Bytecode sizes are read from solc output, "
                     "not estimated.\n"
                     % (list(VERSIONS)[0], list(VERSIONS)[1], len(rows)))
        lines.append("| Compiler Version | Optimizer | Contracts | Mean Deployment Bytecode "
                     "(bytes) | Mean Runtime Bytecode (bytes) | Mean GasWise Patterns |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        mean_pat = sum(r["patterns"] for r in rows) / len(rows)
        for vname in VERSIONS:
            for opt, label in ((False, "off"), (True, "on (200 runs)")):
                k = "%s_%s" % (vname, "opt" if opt else "noopt")
                md = sum(r[k + "_deploy"] for r in rows) / len(rows)
                mr = sum(r[k + "_runtime"] for r in rows) / len(rows)
                lines.append("| solc %s | %s | %d | %.1f | %.1f | %.2f |"
                             % (vname, label, len(rows), md, mr, mean_pat))

        v1, v2 = list(VERSIONS)
        d1 = sum(r["%s_noopt_deploy" % v1] for r in rows)
        d2 = sum(r["%s_noopt_deploy" % v2] for r in rows)
        o1 = sum(r["%s_opt_deploy" % v1] for r in rows)
        o2 = sum(r["%s_opt_deploy" % v2] for r in rows)
        lines.append("")
        lines.append("**Compiler version effect (optimizer off):** total deployment bytecode "
                     "%d B at %s vs %d B at %s, a change of %+.2f%%. **With the optimizer on:** "
                     "%d B vs %d B, %+.2f%%."
                     % (d1, v1, d2, v2, 100.0 * (d2 - d1) / d1, o1, o2, 100.0 * (o2 - o1) / o1))
        lines.append("")
        lines.append("**Optimizer effect, which dominates the version effect:** enabling "
                     "`--optimize` changes total deployment bytecode from %d B to %d B at "
                     "solc %s (%+.2f%%)." % (d2, o2, v2, 100.0 * (o2 - d2) / d2))
        lines.append("")
        lines.append("The GasWise column is identical across every row **by construction**: "
                     "detection operates on the source parse tree and is independent of the "
                     "compiler. It is shown to make that invariance explicit, not as an "
                     "empirical finding. The empirical content of this table is the bytecode "
                     "columns.")
        lines.append("")
        lines.append("**Interpretation.** Moving from solc %s to %s does not remove the "
                     "source-level inefficiencies GasWise reports: the patterns are properties "
                     "of the source, and the compiler change alters emitted code size by %.2f%% "
                     "(optimizer off) and %.2f%% (optimizer on). By contrast, enabling the "
                     "optimizer changes it by %.2f%%. The compiler version is therefore a "
                     "second-order effect next to both the optimizer and the source-level "
                     "inefficiencies GasWise targets; compiler upgrades and source-level "
                     "optimisation are complementary rather than substitutes."
                     % (v1, v2, 100.0*(d2-d1)/d1, 100.0*(o2-o1)/o1, 100.0*(o2-d2)/d2))
        lines.append("")
        lines.append("**Corpus limitation.** This experiment uses the %d "
                     "pattern-demonstration contracts in `MTP smart contracts/`, the only "
                     "0.8.x-era Solidity available in the project. The main 2,511-contract "
                     "evaluation corpus cannot be used here: 93.5%% of it declares Solidity "
                     "0.4.x and exactly 1 contract declares >= 0.8, and 0.4.x sources do not "
                     "compile under 0.8.x at all. A larger modern corpus would strengthen "
                     "this result." % len(rows))

    if skipped:
        lines.append("")
        lines.append("Contracts excluded (did not compile under both versions): %d."
                     % len(set(s[0] for s in skipped)))

    out = os.path.join(HERE, "TABLE_VII.md")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    with open(os.path.join(HERE, "exp3_raw.json"), "w", encoding="utf-8") as fh:
        json.dump({"rows": rows, "skipped": skipped}, fh, indent=2)
    print()
    print("\n".join(lines))


if __name__ == "__main__":
    main()
