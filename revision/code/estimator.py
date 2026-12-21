"""
Context-aware gas-saving estimation for GasWise (revision 1).

The submitted version multiplied each pattern's occurrence count by one fixed constant. Here a
detection's saving is looked up in a table MEASURED on a real EVM (calibration/calibrate_gas.py)
for the execution context that applies to it:

  compiler context   the solc version admitted by the contract's pragma (or one given by the
                     user), the optimizer setting, and the EVM revision (hard fork);
  static context     facts GasWise extracts from the source for each detection: local vs
                     storage loop counter, checked vs unchecked arithmetic, whether a cleared
                     slot is already accessed in the same function (warm vs cold), whether a
                     calldata parameter is only measured or iterated, whether the variables a
                     repacking would co-locate are written or read together, and where;
  dynamic context    quantities no static analysis can know, exposed as parameters with
                     documented defaults: loop trip count and calldata size.

Every estimate carries a unit (per deployment / per call / per loop iteration / per executed
operation / per transaction) and a [low, high] range over the contexts the static analysis could
not decide, instead of a single number. Estimates in different units are never summed.
"""

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CALIBRATION = os.path.join(HERE, "calibration", "calibration.json")
CALIBRATED = ["0.4.26", "0.5.17", "0.6.12", "0.7.6", "0.8.20", "0.8.26", "0.8.30"]
DEFAULT_FORK = "CANCUN"   # Prague (EIP-7623) floor-prices calldata; see paper Sec. RQ3


def _vt(v):
    return tuple(int(x) for x in v.split("."))


def _bucket(v):
    """Calibrated compiler standing for real compiler version v."""
    if v < (0, 5, 0):
        return "0.4.26"
    if v < (0, 6, 0):
        return "0.5.17"
    if v < (0, 7, 0):
        return "0.6.12"
    if v < (0, 8, 0):
        return "0.7.6"
    if v < (0, 8, 26):
        return "0.8.20"
    if v < (0, 8, 30):
        return "0.8.26"
    return "0.8.30"


def admitted_versions(version_range=None, solc=None):
    """Calibrated compilers that stand for the compilers the pragma admits (oldest first).
    A user-supplied `solc` pins a single one. With no pragma, all are admitted."""
    if solc:
        return [_bucket(_vt(solc))]
    lo, hi = version_range if version_range else (None, None)
    lo = lo or (0, 0, 0)
    hi = hi or (99, 0, 0)
    real = [(0, 4, m) for m in range(11, 27)] + [(0, 5, m) for m in range(18)] + \
        [(0, 6, m) for m in range(13)] + [(0, 7, m) for m in range(7)] + \
        [(0, 8, m) for m in range(31)]
    out = []
    for v in real:
        if lo <= v < hi and _bucket(v) not in out:
            out.append(_bucket(v))
    return out or [CALIBRATED[-1]]


def calibrated_version(version_range=None, solc=None):
    """The newest admitted calibrated compiler (what a developer compiling today would use)."""
    return admitted_versions(version_range, solc)[-1]


class Estimator:
    def __init__(self, path=CALIBRATION):
        with open(path) as fh:
            recs = json.load(fh)
        self.table = {}
        for r in recs:
            key = (r["pattern"], r["scenario"], r["solc"], r["optimizer"], r["fork"],
                   r.get("evm_target", ""))
            self.table[key] = r

    def _get(self, pattern, scenario, solc, opt, fork, evm_target=None):
        for (p, sc, v, o, f, t), r in self.table.items():
            if p == pattern and sc == scenario and v == solc and o == opt and f == fork and \
                    (evm_target is None or t == evm_target or
                     (evm_target == "default" and t.endswith("(default)"))):
                return r
        return None

    def _value(self, pattern, scenario, solc, opt, fork, **kw):
        # memory -> calldata only exists from 0.6.9; fall back to the nearest calibrated version
        order = CALIBRATED[CALIBRATED.index(solc):] + CALIBRATED[:CALIBRATED.index(solc)][::-1]
        for v in order:
            r = self._get(pattern, scenario, v, opt, fork, kw.get("evm_target"))
            if r is not None:
                return r
        raise KeyError((pattern, scenario, solc, opt, fork))

    def estimate(self, det, version_range=None, solc=None, optimizer=False, fork=DEFAULT_FORK,
                 loop_iterations=1, calldata_words=1, has_bases=False):
        """Return dict(value, low, high, unit, scenario) for one detection: `value` for the
        newest compiler the pragma admits, [low, high] over every admitted compiler and every
        context the static analysis could not decide."""
        vs = admitted_versions(version_range, solc)
        res = [self._estimate_one(det, v, optimizer, fork, loop_iterations, calldata_words,
                                  has_bases) for v in vs]
        out = dict(res[-1])
        out["low"] = min(r["low"] for r in res)
        out["high"] = max(r["high"] for r in res)
        out["solc"] = vs[-1]
        out["solc_admitted"] = vs
        return out

    def _estimate_one(self, det, v, optimizer, fork, loop_iterations, calldata_words,
                      has_bases):
        p, f = det["pattern"], det.get("features") or {}
        o = bool(optimizer)

        def val(sc, **kw):
            return self._value(p, sc, v, o, fork, **kw)["saving"]

        if p == "non_payable_constructor":
            sc = "derived contract made payable" if (has_bases or f.get("has_bases")) \
                else "standalone"
            x = val(sc)
            return dict(value=x, low=x, high=x, unit="gas per deployment", scenario=sc)

        if p == "inefficient_memory_usage":
            kind = "bytes" if f.get("kind") == "bytes" else "uint[]"
            reads = "reads every element" if f.get("reads_elements") else "reads length only"
            sc = "%s param, function %s" % (kind, reads)
            r = self._value(p, sc, v, o, fork)
            x = r["fixed"] + r["per_word"] * calldata_words
            lo = r["fixed"] + r["per_word"] * 1
            hi = r["fixed"] + r["per_word"] * 32
            return dict(value=round(x, 1), low=round(min(lo, hi), 1), high=round(max(lo, hi), 1),
                        unit="gas per call (%d-word argument)" % calldata_words, scenario=sc,
                        per_word=r["per_word"])

        if p == "post_increment":
            sc = "%s loop counter" % f.get("counter", "local")
            x = val(sc)
            n = loop_iterations if f.get("in_loop", True) else 1
            return dict(value=x * n, low=x * n, high=x * n,
                        unit="gas per call (%d loop iteration%s)" % (n, "" if n == 1 else "s"),
                        scenario=sc, per_iteration=x)

        if p == "potential_bitshift_optimization":
            op = "x*2 -> x<<1" if f.get("op") == "mul" else "x/2 -> x>>1"
            checked = f.get("checked", "no")
            n = loop_iterations if f.get("in_loop") else 1
            unchecked = val("%s, unchecked/wrapping" % op, evm_target="default")
            if checked == "no" or _vt(v) < (0, 8, 0):
                lo = hi = x = unchecked
                sc = "%s, unchecked/wrapping" % op
            else:
                chk = val("%s, checked" % op, evm_target="default")
                if checked == "yes":
                    lo = hi = x = chk
                    sc = "%s, checked" % op
                else:
                    lo, hi, x = min(unchecked, chk), max(unchecked, chk), unchecked
                    sc = "%s, checked or unchecked (pragma admits both)" % op
            return dict(value=x * n, low=lo * n, high=hi * n,
                        unit="gas per call (%d execution%s)" % (n, "" if n == 1 else "s"),
                        scenario=sc)

        if p == "gas_refund":
            warm = "clear a nonzero slot that is already read in the transaction (warm)"
            cold = "clear a nonzero slot that is not otherwise accessed (cold)"
            w, c = val(warm), val(cold)
            x = w if f.get("slot_accessed_in_function") else c
            return dict(value=x, low=min(w, c), high=max(w, c), unit="gas per transaction",
                        scenario=warm if f.get("slot_accessed_in_function") else cold)

        if p == "inefficient_storage_slots":
            sc_init = "initialise both co-located variables (zero->nonzero)"
            sc_upd = "update both (nonzero->nonzero)"
            sc_read = "read both"
            sc_one = "update one variable only"
            cands = {sc_one: val(sc_one)}
            if f.get("co_read"):
                cands[sc_read] = val(sc_read)
            if f.get("co_written"):
                cands[sc_upd] = val(sc_upd)
            if f.get("co_written_init"):
                cands[sc_init] = val(sc_init)
            sc = max(cands, key=cands.get)
            return dict(value=cands[sc], low=min(cands.values()), high=max(cands.values()),
                        unit="gas per transaction that touches the co-located variables",
                        scenario=sc)

        raise KeyError(p)
