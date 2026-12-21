#!/usr/bin/env bash
# Build a corpus of modern (Solidity >= 0.8) verified, deployed mainnet contracts.
#
# Source: tintinweb/smart-contract-sanctuary-ethereum, a mirror of Etherscan-verified
# contract sources, laid out as contracts/mainnet/<2-hex-address-prefix>/<address>_<Name>.sol.
# Address prefixes are hash-derived, so taking whole prefix directories is a uniform
# random sample of the verified-contract population, not a biased slice.
#
# Three prefixes (00, 01, 02) = 3/256 of the mirror and yielded 2,831 unique >=0.8
# contracts. Add prefixes to PREFIXES to scale; all 256 would give roughly 240k.
set -euo pipefail

PREFIXES="${PREFIXES:-00 01 02}"
WORK="${WORK:-./sanctuary}"
OUT="${OUT:-./modern_corpus}"

# blob:none + sparse keeps the initial clone to ~220 MB instead of many GB.
if [ ! -d "$WORK" ]; then
  git clone --filter=blob:none --sparse --depth 1 \
    https://github.com/tintinweb/smart-contract-sanctuary-ethereum.git "$WORK"
fi

cd "$WORK"
# shellcheck disable=SC2086
git sparse-checkout set $(for p in $PREFIXES; do echo "contracts/mainnet/$p"; done)
cd - >/dev/null

python3 - "$WORK" "$OUT" <<'PY'
import hashlib, os, re, shutil, sys

work, out = sys.argv[1], sys.argv[2]
root = os.path.join(work, "contracts", "mainnet")
pragma = re.compile(r"pragma\s+solidity\s+([^;]+);")

shutil.rmtree(out, ignore_errors=True)
seen, kept = set(), 0
for dirpath, _, filenames in os.walk(root):
    for fn in filenames:
        if not fn.endswith(".sol") or fn.startswith("._"):
            continue
        path = os.path.join(dirpath, fn)
        raw = open(path, "rb").read()
        digest = hashlib.sha256(raw).hexdigest()
        if digest in seen:                      # dedupe by content, as in build_dataset.py
            continue
        seen.add(digest)
        m = pragma.search(raw.decode("utf-8", errors="ignore"))
        if not m:
            continue
        v = re.search(r"(\d+)\.(\d+)", m.group(1))
        if not v or [int(v.group(1)), int(v.group(2))] < [0, 8]:
            continue
        rel = os.path.relpath(path, root)
        dst = os.path.join(out, "mainnet-" + os.path.dirname(rel), os.path.basename(rel))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(path, dst)
        kept += 1

print("unique contracts seen: %d" % len(seen))
print("kept (pragma >= 0.8):  %d" % kept)
print("written to:            %s" % out)
PY

echo
echo "Next:"
echo "  GASWISE_DATASET=$OUT python3 build_dataset.py"
echo "  python3 run_full_analysis.py"
