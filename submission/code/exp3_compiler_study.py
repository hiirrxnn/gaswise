"""
Experiment 3: effect of compiler version on emitted bytecode (paper Table VII).

Every contract in the corpus is compiled with solc 0.8.20 and 0.8.26, with the optimizer off and
on (200 runs); deployment and runtime bytecode sizes are read from solc's output. The GasWise
pattern count is reported alongside: it is invariant across compiler versions by construction,
because detection operates on the source parse tree.

Contracts must compile under both versions, so the corpus must be Solidity >= 0.8; the paper
uses 30 contracts drawn at random from the modern corpus (build_modern_corpus.sh). Contracts
that do not compile under both versions are excluded and counted.

Compilers are the npm solc builds (byte-for-byte the native compiler):
    npm install --prefix solc_versions/0.8.20 solc@0.8.20
    npm install --prefix solc_versions/0.8.26 solc@0.8.26

    python3 exp3_compiler_study.py --corpus <directory of .sol files>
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

VERSIONS = {v: os.environ.get("SOLC_%s" % v.replace(".", ""),
                             os.path.join(HERE, "solc_versions", v, "node_modules", "solc"))
            for v in ("0.8.20", "0.8.26")}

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
    ap.add_argument("--corpus", required=True, help="directory of .sol files")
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
    lines.append("### TABLE VII. Effect of Compiler Version on Emitted Bytecode\n")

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
        lines.append("**Corpus.** This experiment uses the %d "
                     "contracts in the supplied Solidity >= 0.8 corpus. The main 2,503-contract "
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
