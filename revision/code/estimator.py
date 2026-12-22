"""
Context-aware gas-saving estimation for GasWise (revision 1).

The submitted version multiplied each pattern's occurrence count by one fixed constant. Here a
detection's saving is looked up in a table MEASURED on a real EVM (calibration/calibrate_gas.py)
for the execution context that applies to it:

  compiler context   the solc version admitted by the contract's pragma (or one given by the
                     user), the optimizer setting, and the EVM revision (hard fork);
  static context     facts GasWise extracts from the source for each detection: local vs
                     storage loop counter, checked vs unchecked arithmetic, whether a cleared
                     slot is already accessed in the same function (warm vs cold), the element
                     type of a calldata parameter and how often its elements are read, whether
                     the variables a repacking would co-locate are set at deployment, set later,
                     or written or read together;
  dynamic context    quantities no static analysis can know, exposed as parameters with
                     documented defaults: loop trip count and calldata size.

Every estimate carries a unit (per deployment / per call / per loop iteration / per executed
operation / per transaction) and a [low, high] range over the contexts the static analysis could
not decide, instead of a single number. Estimates in different units are never summed.

Two components are kept apart: `one_time` (earned once per deployment, or once when a variable is
first set) and `recurring` (earned by every execution). `value` is the larger of the two: the
largest saving of a single transaction.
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
    if v < (0, 8, 22):       # from 0.8.22 the overflow check of a loop counter is removed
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
        # packing states both components; elsewhere the unit decides
        once = out["unit"] == "gas per deployment"
        out.setdefault("one_time", out["value"] if once else 0)
        out.setdefault("recurring", 0 if once else out["value"])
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
            kind = {"bytes": "bytes", "validated": "address[]"}.get(f.get("kind"), "uint[]")
            k = max(int(f.get("element_reads") or 0), 1 if f.get("reads_elements") else 0)
            what = "reads every element" if k else "reads length only"
            if kind == "bytes" and f.get("stored"):
                what = "copies it to storage"
            r = self._value(p, "%s param, function %s" % (kind, what), v, o, fork)
            fixed, per_word = r["fixed"], r["per_word"]
            if f.get("kind") == "nested":
                # elements are decoded one by one on access: only the fixed part is certain
                per_word, what = 0.0, what + " (nested elements, fixed part only)"
            elif k > 1 and kind != "bytes":
                # An element read more than once. Several reads in the source are often in
                # different branches, so the value assumes two and the range allows for all.
                r2 = self._value(p, "%s param, function reads every element twice" % kind,
                                 v, o, fork)
                more = r2["per_word"] - r["per_word"]
                fixed, per_word = r2["fixed"], r2["per_word"]
                what = "reads every element twice"
            x = fixed + per_word * calldata_words
            ends = [fixed + per_word, fixed + per_word * 32]
            if f.get("kind") != "nested" and k > 2 and kind != "bytes":
                ends.append(fixed + (per_word + (k - 2) * more) * 32)
            lo, hi = min(ends), max(ends)
            return dict(value=round(x, 1), low=round(min(lo, hi), 1), high=round(max(lo, hi), 1),
                        unit="gas per call (%d-word argument)" % calldata_words,
                        scenario="%s param, function %s" % (kind, what),
                        per_word=round(per_word, 2))

        if p == "post_increment":
            sc = "%s loop counter" % f.get("counter", "local")
            if f.get("counter", "local") == "local" and f.get("position") == "statement":
                sc = "local counter, separate statement"
            if f.get("checked") == "no" and _vt(v) >= (0, 8, 0):       # in an unchecked block
                sc = "%s counter, unchecked" % f.get("counter", "local")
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
            once = {
                "co_written_init": "initialise both co-located variables (zero->nonzero)",
                "co_set_apart": "first write of one variable, neighbour already set "
                                "(zero->nonzero)"}
            every = {"co_read": "read both", "co_written": "update both (nonzero->nonzero)"}
            one = "update one variable only"
            c1 = {sc: val(sc) for k, sc in once.items() if f.get(k)}
            c2 = {sc: val(sc) for k, sc in every.items() if f.get(k)}
            c2[one] = val(one)
            both = dict(c2, **c1)
            sc = max(both, key=both.get)
            low, high = min(both.values()), max(both.values())
            if f.get("cleared"):
                # clearing loses its refund, but setting the variable again is then cheap
                low = min(low, val("clear one variable, neighbour stays set (nonzero->zero)"))
                high = max(high, val(once["co_set_apart"]))
            return dict(value=both[sc], low=low, high=high,
                        one_time=max(c1.values(), default=0), recurring=max(c2.values()),
                        unit="gas per transaction that touches the co-located variables",
                        scenario=sc)

        raise KeyError(p)
