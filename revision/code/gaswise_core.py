"""
GasWise detection core.

Parses a Solidity source file with ANTLR, converts the parse tree into an XML intermediate
representation, and detects six gas-expensive patterns with XPath queries:

  non_payable_constructor          constructor not marked `payable`
  inefficient_memory_usage         `memory` parameter that can legally be `calldata`
  post_increment                   `i++` where `++i` suffices
  potential_bitshift_optimization  runtime multiplication/division by a power of two
  gas_refund                       storage variable reset to zero (SSTORE refund)
  inefficient_storage_slots        state-variable order that wastes storage slots

Each detection carries a line number and a source snippet. pattern_occurrences[p] equals the
number of detections reported for p, and PATTERN_SAVINGS is the single source for every gas
estimate.

Changes from the earlier implementation (main5.py), each pinned by a case in test_detection.py:
  F1  payable constructors are no longer flagged.
  F2  bit shifting matches power-of-two operations only, each counted once.
  F3  storage reset requires a literal zero (previously `x = 0x1F` matched).
  F4  post increment requires the node itself to be the `++` expression.
  F5  storage-slot findings accumulate across every contract in a file.
  F6  storage-slot findings carry a line number.
  F7  printed and computed savings use the same constants.
"""

import collections
import os
import re
import hashlib

from antlr4 import InputStream, CommonTokenStream, ParseTreeWalker
from antlr4.error.ErrorListener import ErrorListener
from SolidityLexer import SolidityLexer
from SolidityParser import SolidityParser
from SolidityListener import SolidityListener
from lxml import etree

import semantics as sem


# ---------------------------------------------------------------------------
# Gas constants.
#
# These are the per-instance savings used to compute
# gas_savings. Values marked [EIP-3529] changed with the London hard fork
# (Aug 2021). The earlier implementation used the pre-London refund of 15000 for storage reset.
# Both are provided; SSTORE_REFUND selects which is used.
# ---------------------------------------------------------------------------
GAS_SSTORE_REFUND_PRE_LONDON = 15000   # pre-EIP-3529
GAS_SSTORE_REFUND_POST_LONDON = 4800   # EIP-3529, current mainnet

SSTORE_REFUND = GAS_SSTORE_REFUND_POST_LONDON

PATTERN_SAVINGS = {
    "non_payable_constructor": 200,          # skipped CALLVALUE check in constructor dispatch
    "inefficient_memory_usage": 320,         # ~per KB avoided memory copy (heuristic)
    "post_increment": 5,                     # measured on a local EVM, see measure_post_increment.py (was 17)
    "potential_bitshift_optimization": 2,     # MUL/DIV (5) -> SHL/SHR (3)
    "gas_refund": SSTORE_REFUND,             # storage slot set to zero
    "inefficient_storage_slots": 20000,      # one avoided cold SSTORE per packed slot
}

# R1: patterns reported for information only, never credited as a potential saving.
# Pattern 5 matches EXISTING `x = 0` / `delete x` statements: code that already clears the slot
# and already earns whatever refund EIP-3529 allows. Counting those refunds as savings still to
# be made counted realised savings as opportunities (the submitted version did; it made Storage
# Reset 50.8% of all estimated savings). Measured on anvil, such a clear is worth +1,887 gas
# when the slot was already accessed in the transaction and -214 when it was not (Cancun), so
# the count is kept as a "refund-earning clear" statistic, and the estimator still reports its
# measured value, but it is excluded from gas_savings and from every savings total.
INFORMATIONAL_PATTERNS = {"gas_refund"}

PATTERN_NAMES = [
    "non_payable_constructor",
    "inefficient_memory_usage",
    "post_increment",
    "potential_bitshift_optimization",
    "gas_refund",
    "inefficient_storage_slots",
]

# Human-readable names used in the paper's tables.
DISPLAY_NAMES = {
    "non_payable_constructor": "Non-Payable Constructor",
    "inefficient_memory_usage": "Memory to Calldata",
    "post_increment": "Post Increment",
    "potential_bitshift_optimization": "Bit Shifting",
    "gas_refund": "Storage Reset (Gas Refund)",
    "inefficient_storage_slots": "Storage Slot Packing",
}


class _SyntaxErrorCounter(ErrorListener):
    def __init__(self):
        super().__init__()
        self.count = 0

    def syntaxError(self, recognizer, offendingSymbol, line, column, msg, e):
        self.count += 1


class XMLGenerator(SolidityListener):
    """Builds the XML intermediate representation.

    Performance (F8): the earlier implementation called ctx.getText() on every rule node. getText()
    re-walks the entire subtree, so building the IR cost O(sum of subtree sizes) with a
    full tree walk per node - quadratic in practice. Here each node's text is
    assembled bottom-up from its children's already-computed text, which produces the
    identical strings with a single pass.
    """

    def __init__(self):
        self.root = etree.Element("sourceUnit")
        self.current_element = self.root
        self._parts = [[]]        # stack of child-text fragments
        self.words = []           # every token of the file, in order

    # R1: rule nodes that remember their range of tokens, see GasWise._source.
    _KEEP_SPAN = ("FunctionDefinitionContext", "ConstructorDefinitionContext",
                  "ModifierDefinitionContext", "BlockContext", "InlineAssemblyStatementContext")

    def enterEveryRule(self, ctx):
        new_element = etree.SubElement(self.current_element, ctx.__class__.__name__)
        new_element.sourceline = ctx.start.line
        if new_element.tag in self._KEEP_SPAN:
            new_element.set("first", str(len(self.words)))
        self.current_element = new_element
        self._parts.append([])

    def exitEveryRule(self, ctx):
        parts = self._parts.pop()
        text = "".join(parts)
        self.current_element.text = text
        if self.current_element.tag in self._KEEP_SPAN:
            self.current_element.set("last", str(len(self.words)))
        self._parts[-1].append(text)
        self.current_element = self.current_element.getparent()

    # Rule nodes whose own keyword tokens (visibility, mutability, constant, ...) are kept as a
    # `tokens` attribute. getText() concatenates tokens without whitespace, so text alone cannot
    # tell the keyword `external` from a modifier called `externalOnly`.
    _KEEP_TOKENS = ("ModifierListContext", "StateVariableDeclarationContext",
                    "ContractDefinitionContext")

    def visitTerminal(self, node):
        sym = node.symbol
        # skip EOF and any off-channel tokens, matching getText() semantics
        if sym.type >= 0 and sym.text != "<EOF>":
            self._parts[-1].append(sym.text)
            self.words.append(sym.text)
            el = self.current_element
            if el.tag in self._KEEP_TOKENS:
                prev = el.get("tokens")
                el.set("tokens", sym.text if prev is None else prev + " " + sym.text)


def is_power_of_two(tok):
    """True if tok is an integer literal that is a power of two and >= 2."""
    try:
        if tok.lower().startswith("0x"):
            n = int(tok, 16)
        else:
            if not tok.isdigit():
                return False
            n = int(tok)
    except (ValueError, TypeError):
        return False
    return n >= 2 and (n & (n - 1)) == 0


def _virtual_or_override(mods):
    """True if a function's modifier list declares `virtual` or `override`. The grammar parses
    both as modifier invocations (`override(A, B)` with arguments), not as keyword tokens."""
    if mods is None:
        return False
    if {"virtual", "override"} & set((mods.get("tokens") or "").split()):
        return True
    if mods.find("./OverrideSpecifierContext") is not None:
        return True
    for inv in mods.findall("./ModifierInvocationContext"):
        ident = inv.find("./IdentifierContext")
        if ident is not None and (ident.text or "") in ("virtual", "override"):
            return True
    return False


class GasWise:
    """Corrected GasWise analyser. Detection only - no network, no compiler required."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.syntax_errors = 0
        self.pattern_occurrences = {p: 0 for p in PATTERN_NAMES}
        self.gas_savings = 0
        self.detections = []   # list of dicts: pattern, line, snippet, contract, detail,
        #                        applicability, reason
        self.rejected = []     # candidates matched syntactically but suppressed as unsafe
        self.version_range = (None, None)
        self.index = {}
        self.tree = None

    # -- helpers ---------------------------------------------------------

    def _record(self, pattern, line, snippet, contract="", detail="",
                applicability=sem.SAFE, reason="", features=None):
        """Record a detection. UNSAFE candidates are kept in `self.rejected` for reporting
        but are neither counted nor credited with a saving."""
        entry = {
            "pattern": pattern,
            "line": line,
            "snippet": snippet,
            "contract": contract,
            "detail": detail,
            "applicability": applicability,
            "reason": reason,
            # static execution-context facts used by the context-aware estimator (estimator.py)
            "features": features or {},
        }
        if applicability == sem.UNSAFE:
            self.rejected.append(entry)
            return
        self.pattern_occurrences[pattern] += 1
        if pattern not in INFORMATIONAL_PATTERNS:
            self.gas_savings += PATTERN_SAVINGS[pattern]
        self.detections.append(entry)

    @staticmethod
    def _contract_of(el):
        anc = el.xpath("ancestor::ContractDefinitionContext/IdentifierContext")
        return anc[0].text if anc else ""

    # -- pattern 1: non-payable constructor -------------------------------

    def _detect_non_payable_constructor(self, tree):
        # F1: `payable` on a constructor is a StateMutabilityContext inside ModifierListContext,
        # not a ModifierInvocationContext.
        #
        # Revision 1 (measured in calibration/): solc emits the CALLVALUE guard once per
        # creation, for the most-derived contract only. Making a BASE contract's constructor
        # payable saves 0 gas (calibration: "only base contract made payable"), yet the submitted
        # rule counted every constructor in a file; flattened modern sources repeat library
        # bases (Ownable, ERC20, ...) and averaged 2.7 flagged constructors per contract. Now:
        #  * only constructors of contracts that are not inherited by another contract in the
        #    same file, and are not `abstract`, are counted (one per deployable contract);
        #  * pre-0.4.22 constructors (a function named after its contract) are included; the
        #    submitted rule recognised only the `constructor` keyword and missed them.
        inherited = set()
        for c in self.index.values():
            inherited.update(sem.base_names(c))
        for contract in tree.iter("ContractDefinitionContext"):
            ident = contract.find("./IdentifierContext")
            cname = (ident.text or "") if ident is not None else ""
            toks = (contract.get("tokens") or "").split()
            if "interface" in toks or "library" in toks:
                continue
            ctors = contract.xpath("./ContractPartContext/ConstructorDefinitionContext")
            if not ctors:
                for fn in contract.xpath("./ContractPartContext/FunctionDefinitionContext"):
                    fid = fn.find("./IdentifierContext")
                    if fid is not None and fid.text == cname:
                        ctors.append(fn)
            for el in ctors:
                mods = el.find("./ModifierListContext")
                if mods is not None and "payable" in (mods.get("tokens") or "").split():
                    continue
                if el.xpath(".//StateMutabilityContext[text()='payable']"):
                    continue
                if "abstract" in toks or cname in inherited:
                    self._record("non_payable_constructor", el.sourceline, (el.text or "")[:120],
                                 cname, "constructor is not payable", sem.UNSAFE,
                                 "constructor of a base/abstract contract: the CALLVALUE guard is "
                                 "emitted only for the most-derived contract, so no gas is saved")
                    continue
                self._record("non_payable_constructor", el.sourceline,
                             (el.text or "")[:120], cname, "constructor is not payable",
                             sem.SAFE, "", features={"has_bases": bool(sem.base_names(contract))})

    # -- pattern 2: memory -> calldata --------------------------------------

    def _detect_memory_to_calldata(self, tree):
        # S4: `calldata` is only a legal storage location for EXTERNAL function parameters
        # in Solidity < 0.6.9. main5.py accepted any function that was not internal/private,
        # so it proposed `bytes calldata` on public functions - a rewrite that does not compile.
        #
        # Revision 1:
        #  * any parameter declared `memory` is a reference type (strings, bytes, arrays AND
        #    structs); the submitted rule only matched string/bytes/arrays and missed structs.
        #  * public functions are candidates when every admitted compiler is >= 0.6.9; they are
        #    CONDITIONAL if the function is also called internally (an internal caller passing a
        #    memory value would no longer compile) or is virtual/override.
        #  * a parameter the body writes to is rejected: calldata is read-only, so the rewrite
        #    would not compile. Passing it on to another call, or reading it in inline assembly,
        #    makes the candidate CONDITIONAL.
        public_ok = sem.version_at_least(self.version_range, (0, 6, 9))
        called = set()       # names called internally: f(...) or super.f(...)
        for call in tree.iter("ExpressionContext"):
            kids = [c for c in call if c.tag == "ExpressionContext"]
            callee = (kids[0].text or "") if kids else ""
            if callee and (call.text or "").startswith(callee + "(") and \
                    re.match(r"^(super\.)?[A-Za-z_$][A-Za-z0-9_$]*$", callee):
                called.add(callee.split(".")[-1])
        for fn in tree.iter("FunctionDefinitionContext"):
            mods = fn.find("./ModifierListContext")
            mtoks = ((mods.get("tokens") or "") if mods is not None else "").split()
            ident = fn.find("./IdentifierContext")
            fname = (ident.text or "") if ident is not None else ""
            is_external = "external" in mtoks
            is_public = "public" in mtoks
            if not is_external and not (is_public and public_ok != "no"):
                continue
            body = fn.find("./BlockContext")
            if body is None:
                # R1 (found by the recall oracle): a declaration without a body (interface or
                # abstract function) emits no code, so its data location costs no gas.
                continue
            btext = self._source(body)
            asm = [self._source(a) for a in body.iter("InlineAssemblyStatementContext")]
            plist = fn.find("./ParameterListContext")
            if plist is None:
                continue
            for el in plist.findall("./ParameterContext"):
                loc = el.find("./StorageLocationContext")
                if loc is None or (loc.text or "") != "memory":
                    continue
                pid = el.find("./IdentifierContext")
                pname = (pid.text or "") if pid is not None else ""
                app, why = sem.SAFE, []
                if pname and sem.parameter_writes(btext, pname):
                    app, why = sem.UNSAFE, ["the function writes to the parameter, and calldata "
                                            "is read-only"]
                else:
                    if not is_external:
                        if public_ok == "maybe":
                            app = sem.CONDITIONAL
                            why.append("calldata on a public function needs solc >= 0.6.9, which "
                                       "the pragma does not guarantee")
                        if fname in called:
                            app = sem.CONDITIONAL
                            why.append("the public function is also called internally; internal "
                                       "callers passing memory would no longer compile")
                    if not is_external and _virtual_or_override(mods):
                        # R1 (found by the GaSaver comparison): the grammar parses `virtual`
                        # and `override(...)` as modifier invocations, so the submitted check
                        # never fired. From solc 0.8.14, a public function and every
                        # non-external definition it overrides or that overrides it must use the
                        # same data location ("Data locations of parameters have to be the same
                        # when overriding non-external functions"), so the rewrite has to change
                        # all of them together. External functions may differ and stay SAFE.
                        app = sem.CONDITIONAL
                        why.append("the public function is virtual/override; from solc 0.8.14 "
                                   "every non-external definition in its override chain must "
                                   "use the same data location")
                    if pname and sem.parameter_passed_on(btext, pname):
                        app = sem.CONDITIONAL
                        why.append("the parameter is passed to another call; if the callee takes "
                                   "memory the copy is moved, not avoided")
                    if pname and sem.parameter_in_assembly(asm, pname):
                        app = sem.CONDITIONAL
                        why.append("the parameter is read in inline assembly, which assumes a "
                                   "memory pointer")
                ttext = (el.find("./TypeNameContext").text or "") \
                    if el.find("./TypeNameContext") is not None else ""
                self._record("inefficient_memory_usage", el.sourceline,
                             (el.text or "")[:120], self._contract_of(el),
                             "reference-type parameter of an %s function uses memory where "
                             "calldata would do" % ("external" if is_external else "public"),
                             app, "; ".join(why),
                             features=self._calldata_context(ttext, pname, btext))

    def _calldata_context(self, ttext, pname, btext):
        """Facts that change what the calldata rewrite saves: the kind of data, how many times
        the source reads an element, and whether a byte string is copied to storage. Reading
        an element from calldata costs more than from memory when the compiler validates it on
        every read ("validated": address, bool, enums, contracts, narrow integers and bytesN);
        elements that are themselves strings, arrays or structs are "nested"."""
        if ttext in ("bytes", "string"):
            kind = "bytes"
        else:
            base = re.sub(r"\[[^\]]*\]$", "", ttext)
            name = base.split(".")[-1]
            if base == ttext or re.match(r"^(u?int(256)?|bytes32)$", base):
                kind = "words"                                  # word array, or a struct
            elif re.match(r"^(u?int\d+|bytes\d+|bool|address(payable)?)$", base) or \
                    name in self._enum_names or name in self.index:
                kind = "validated"
            else:
                kind = "nested"
        use = r"(?<![A-Za-z0-9_$.])" + re.escape(pname) if pname else None
        reads = len(re.findall(use + r"(?:\[|\.(?!length\b))", btext)) if use else 0
        stored = bool(use and kind == "bytes" and re.search(
            r"(?<![=<>!+\-*/%|&^])=" + use[len("(?<![A-Za-z0-9_$.])"):] + r";", btext) and
            not re.search(r"(memory|storage|calldata) [A-Za-z_$][A-Za-z0-9_$]*=" +
                          re.escape(pname) + ";", btext))
        return {"kind": kind, "reads_elements": reads > 0, "element_reads": reads,
                "stored": stored}

    # -- pattern 3: post increment ------------------------------------------

    _POST_INC = re.compile(r"^[A-Za-z_][A-Za-z0-9_\.\[\]]*(\+\+|--)$")

    def _is_post_inc(self, el, t):
        """`<lvalue>++` / `<lvalue>--`. R1: decided from the tree (one operand child followed by
        the operator) so that index expressions such as `a[i-1]--` or `a[b[i]]++` are
        recognised; the submitted regex rejected any operator or nested bracket in the index."""
        if self._POST_INC.match(t):
            return True
        if not (t.endswith("++") or t.endswith("--")) or not re.match(r"[A-Za-z_]", t):
            return False
        kids = [c for c in el if c.tag == "ExpressionContext"]
        return len(kids) == 1 and (kids[0].text or "") + t[-2:] == t

    def _detect_post_increment(self, tree):
        # F4: require the node to BE the ++/-- expression, not merely contain one.
        seen = set()
        for el in tree.xpath("//ExpressionContext"):
            t = el.text or ""
            if not self._is_post_inc(el, t):
                continue
            key = (el.sourceline, t)
            if key in seen:
                continue
            seen.add(key)
            self._record("post_increment", el.sourceline, t, self._contract_of(el),
                         "use pre-increment (++i) instead of post-increment (i++)")

    # -- pattern 4: power-of-two mul/div -> bit shift ------------------------

    def _detect_bitshift(self, tree):
        # F2: identify the actual binary operation node structurally (exactly two child
        # ExpressionContexts whose texts concatenate with the operator to the parent's text),
        # then require one operand to be a power-of-two literal.
        seen = set()
        for el in tree.xpath("//ExpressionContext"):
            t = el.text or ""
            if "*" not in t and "/" not in t:
                continue
            kids = [c for c in el if c.tag == "ExpressionContext"]
            if len(kids) != 2:
                continue
            left, right = (kids[0].text or ""), (kids[1].text or "")
            for op in ("*", "/"):
                if t != left + op + right:
                    continue
                if op == "*":
                    powered = is_power_of_two(left) or is_power_of_two(right)
                else:
                    powered = is_power_of_two(right)   # only x / 2**k is a shift
                if not powered:
                    continue
                key = (el.sourceline, t)
                if key in seen:
                    break
                seen.add(key)
                self._record("potential_bitshift_optimization", el.sourceline, t,
                             self._contract_of(el),
                             "replace power-of-two %s with bit shift" %
                             ("multiplication" if op == "*" else "division"))
                break

    # -- pattern 5: storage reset / gas refund -------------------------------

    # text() has whitespace stripped by getText(); require the assignment RHS to be exactly 0.
    # R1: a hexadecimal zero literal (`= 0x000...0`) is a zero assignment too.
    _ZERO_ASSIGN = re.compile(r"^(?P<lhs>.*[^=!<>+\-*/%&|^])=(?:0|0[xX]0+)$")

    @staticmethod
    def _is_delete_expr(el):
        """`delete x` structurally: getText() strips the space, so a regex on 'delete...'
        cannot distinguish `delete bal[x]` from a call to a function named deleteBal."""
        t = el.text or ""
        if not t.startswith("delete"):
            return False
        kids = [c for c in el if c.tag == "ExpressionContext"]
        return len(kids) == 1 and t == "delete" + (kids[0].text or "")

    def _detect_gas_refund(self, tree):
        # F3: substring '=0' matched 0x1F and 007. Require an exact zero assignment.
        seen = set()
        for el in tree.xpath("//ExpressionContext"):
            t = el.text or ""
            hit = None
            if self._ZERO_ASSIGN.match(t):
                hit = "storage slot assigned zero"
            elif self._is_delete_expr(el):
                hit = "delete releases the storage slot"
            if not hit:
                continue
            key = (el.sourceline, t)
            if key in seen:
                continue
            seen.add(key)
            self._record("gas_refund", el.sourceline, t[:120], self._contract_of(el), hit)

    # -- pattern 6: storage slot packing -------------------------------------

    @staticmethod
    def get_variable_size(type_text):
        if type_text.startswith("uint") or type_text.startswith("int"):
            try:
                bits = int(type_text[4:]) if type_text.startswith("uint") else int(type_text[3:])
                return max(1, bits // 8)
            except ValueError:
                return 32
        if type_text == "bool":
            return 1
        if type_text == "address":
            return 20
        if type_text.startswith("bytes") and len(type_text) > 5:
            try:
                return int(type_text[5:])
            except ValueError:
                return 32
        return 32

    @staticmethod
    def _pack(sizes):
        """Sequential 32-byte slot packing, exactly as solc lays out storage."""
        slots, used = 0, 0
        for s in sizes:
            if s >= 32:
                if used > 0:
                    slots += 1
                    used = 0
                slots += 1
            elif s > 32 - used:
                slots += 1
                used = s
            else:
                used += s
        if used > 0:
            slots += 1
        return slots

    @staticmethod
    def _pack_optimal(sizes, prefix_sizes=()):
        """Slots needed for `sizes` when they may be freely reordered after a fixed prefix.

        Sequential packing of any order is a bin packing, and any bin packing can be realised
        by laying the bins out one after another, so the minimum is a bin-packing optimum.
        We use first-fit decreasing, where the free tail of the prefix's last slot is the first
        bin. FFD is within 11/9 OPT + 6/9 slots of the optimum, so `current - ffd` is a
        conservative (lower-bound) estimate of the slots a reordering can save.
        (The submitted version described FFD but packed the sizes sequentially in decreasing
        order, which is not optimal: [20, 16, 16, 12] needs 3 slots that way and 2 with FFD.)
        """
        residual = 0
        if prefix_sizes:
            # free bytes in the prefix's last slot, as solc lays it out
            used = 0
            for sz in prefix_sizes:
                if sz >= 32:
                    used = 32
                elif sz > 32 - used:
                    used = sz
                else:
                    used += sz
            residual = 32 - used if used < 32 else 0
        big = sum(1 for sz in sizes if sz >= 32)
        bins = []
        first = [residual] if residual > 0 else []
        for sz in sorted((sz for sz in sizes if sz < 32), reverse=True):
            for i in range(len(first)):
                if first[i] >= sz:
                    first[i] -= sz
                    break
            else:
                for i in range(len(bins)):
                    if bins[i] >= sz:
                        bins[i] -= sz
                        break
                else:
                    bins.append(32 - sz)
        return big + len(bins)

    @staticmethod
    def _layout(sizes):
        """Slot index of every variable under solc's sequential layout, and the free bytes left
        in the last slot."""
        slots, slot, used = [], -1, 32
        for sz in sizes:
            if sz >= 32 or sz > 32 - used:
                slot, used = slot + 1, min(sz, 32)
            else:
                used += sz
            slots.append(slot)
        return slots, 32 - used

    _ZERO_VALUE = re.compile(r"^(0|0x0+|false|\"\"|''|address\((0|0x0+)\)|payable\(0\))$")

    def _is_zero(self, text):
        return bool(self._ZERO_VALUE.match(text)) or \
            ".".join(text.split(".")[-2:]) in self._enum_zero

    def _slot_contexts(self, contract, variables, inherited):
        """One feature dict per slot that the repacking saves: which executions benefit.

        Every variable gets its slot under the present layout and its slot under the repacked
        one (first-fit decreasing, own variables only; inherited variables stay where they are,
        but the first own variables may join the last inherited slot, next to Ownable's _owner
        for example). A set of variables that some execution touches together costs one storage
        access per distinct slot, so the saving is the difference of the two slot counts:
          co_written_init  slots first written at deployment, by a constructor, an initializer
                           or an initial value in a declaration;
          co_set_apart     slots first written later, by an ordinary function: after repacking,
                           a variable set later finds a neighbour that already holds a value
                           (nonzero -> nonzero instead of zero -> nonzero);
          co_written       slots written by one ordinary function (largest saving of any);
          co_read          slots accessed by one function (largest saving of any);
          cleared          a variable that gains a neighbour is reset to zero by an ordinary
                           function: the slot stays nonzero, so the refund is lost.
        Contexts are assigned to the saved slots one by one, the most valuable first.
        `moved_reads` and `moved_writes` count the accesses in the deployed code to variables
        that the repacking moves away from the start of a slot (minus those it moves there);
        with the optimizer on, each needs extra shifting or masking code.
        """
        allv = inherited + variables
        slots, _ = self._layout([v["size"] for v in allv])
        _, residual = self._layout([v["size"] for v in inherited]) if inherited else ([], 0)
        used = collections.Counter()
        for v, sl in zip(allv, slots):
            v["slot"] = v["bin"] = sl
            v["shift"] = v["new_shift"] = used[sl]           # bytes from the start of the slot
            used[sl] += v["size"]
        bins = [[residual, inherited[-1]["slot"]]] if residual else []
        for v in sorted((v for v in variables if v["size"] < 32), key=lambda v: -v["size"]):
            for b in bins:
                if b[0] >= v["size"]:
                    v["bin"], v["new_shift"] = b[1], 32 - b[0]
                    b[0] -= v["size"]
                    break
            else:
                bins.append([32 - v["size"], "new %d" % len(bins)])
                v["bin"], v["new_shift"] = bins[-1][1], 0
        # variables filling a slot of their own keep it and cancel out of every difference
        small = [v for v in variables if v["size"] < 32] + [
            v for v in inherited if residual and v["size"] < 32 and
            v["slot"] == inherited[-1]["slot"]]
        saved = lambda vs: len({v["slot"] for v in vs}) - len({v["bin"] for v in vs})  # noqa: E731
        total = saved(small)
        if total <= 0:
            return []
        chain = [contract] + sem.linearized_bases(contract, self.index)[::-1]
        callables, bodies = [], {}
        for c in chain:
            for fn in c.xpath("./ContractPartContext/FunctionDefinitionContext"
                              "|./ContractPartContext/ConstructorDefinitionContext"
                              "|./ContractPartContext/ModifierDefinitionContext"):
                body = fn.find("./BlockContext")
                text = self._source(body) if body is not None else ""
                if not text:
                    continue
                fid = fn.find("./IdentifierContext")
                name = (fid.text or "") if fid is not None else ""
                cid = c.find("./IdentifierContext")
                mods = fn.find("./ModifierListContext")
                init = fn.tag == "ConstructorDefinitionContext" or \
                    name == ((cid.text or "") if cid is not None else "") or \
                    name == "initialize" or (mods is not None and bool(
                        re.search(r"(^|[^A-Za-z])initializer", mods.text or "")))
                rec = {"text": text, "init": init, "name": name, "contract": c,
                       "locals": self._local_names_of(fn),
                       "modifier": fn.tag == "ModifierDefinitionContext",
                       "applies": [(m.find("./IdentifierContext").text or "") for m in
                                   fn.iter("ModifierInvocationContext")
                                   if m.find("./IdentifierContext") is not None]}
                callables.append(rec)
                bodies.setdefault(name, rec)       # most derived definition
        for rec in [r for r in callables if r["init"]]:
            # internal functions called by a constructor or initializer also run at deployment
            for callee in set(re.findall(r"(?<![A-Za-z0-9_$.])([A-Za-z_$][A-Za-z0-9_$]*)\(",
                                         rec["text"])):
                if callee in bodies and not bodies[callee]["init"]:
                    callables.append(dict(bodies[callee], init=True))

        def uses(rec, name):
            """(accessed, set to a value other than zero, set to zero) in one callable."""
            if name in rec["locals"]:
                return False, False, False
            pat = r"(?<![A-Za-z0-9_$.])" + re.escape(name) + r"(?![A-Za-z0-9_$])"
            if not re.search(pat, rec["text"]):
                return False, False, False
            member = r"(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*"
            rhs = re.findall(pat + member + r"=(?!=)([^;]*)", rec["text"])
            zero = [self._is_zero(x) for x in rhs]
            other = re.search(pat + member + r"(?:(?:[+*/%|&^-]|<<|>>)=|\+\+|--)", rec["text"]) or \
                re.search(r"(?:\+\+|--)" + pat, rec["text"])
            deleted = re.search(r"delete " + pat, rec["text"])
            return True, bool(other) or (bool(rhs) and not all(zero)), \
                any(zero) or bool(deleted)

        joined = collections.defaultdict(set)
        for v in small:
            joined[v["bin"]].add(v["slot"])
        at_init, later, cleared = [], [], False
        touched, written = collections.defaultdict(list), collections.defaultdict(list)
        for v in small:
            got = [(r, uses(r, v["name"])) for r in callables]
            if v.get("initial_nonzero") or any(u[1] for r, u in got if r["init"]):
                at_init.append(v)
            elif any(u[1] for r, u in got if not r["init"]):
                later.append(v)
            cleared = cleared or (len(joined[v["bin"]]) > 1 and
                                  any(u[2] for r, u in got if not r["init"]))
            for r, u in got:
                if u[0] and not r["init"]:
                    touched[r["text"]].append(v)
                    if u[1] or u[2]:
                        written[r["text"]].append(v)
        init = max(saved(at_init), 0)
        apart = max(saved(at_init + later) - saved(at_init), 0)
        both = max([saved(vs) for vs in written.values()] or [0])
        read = max([saved(vs) for vs in touched.values()] or [0])
        # modifiers are inlined wherever they are applied
        applied = collections.Counter(m for r in callables for m in r["applies"])
        reads = writes = 0
        for v in variables:
            moved = (v["new_shift"] > 0) - (v["shift"] > 0) if v["size"] < 32 else 0
            if not moved:
                continue
            pat = r"(?<![A-Za-z0-9_$.])" + re.escape(v["name"]) + r"(?![A-Za-z0-9_$])"
            wpat = "%s(?:=(?!=)|(?:[+*/%%|&^-]|<<|>>)=|\\+\\+|--)|(?:\\+\\+|--|delete )%s" % (
                pat, pat)
            reads += moved * bool(v.get("public"))            # the generated getter
            for r in callables:
                if r["init"] or v["name"] in r["locals"]:
                    continue
                k = applied[r["name"]] if r["modifier"] else 1
                w = len(re.findall(wpat, r["text"]))
                writes += moved * k * w
                reads += moved * k * (len(re.findall(pat, r["text"])) - w)
        return [{"co_written_init": j < init, "co_set_apart": init <= j < init + apart,
                 "co_written": j < both, "co_read": j < read, "cleared": cleared,
                 "slots": total, "moved_reads": reads, "moved_writes": writes}
                for j in range(total)]

    @staticmethod
    def _local_names_of(fn):
        names = set()
        for node in fn.iter("VariableDeclarationContext", "ParameterContext"):
            ident = node.find("./IdentifierContext")
            if ident is not None and ident.text:
                names.add(ident.text)
        return names

    def _storage_vars(self, contract):
        """Storage-occupying state variables of `contract`, in declaration order."""
        out = []
        for var in sem.own_state_vars(contract):
            # The variable NAME is the direct IdentifierContext child. A descendant
            # search returns the *type* identifier for declarations such as
            # `Guess[] public guesses` (it would yield "Guess").
            name_node = var.find("./IdentifierContext")
            type_node = var.find("./TypeNameContext")
            if name_node is None or type_node is None:
                continue
            # constants / immutables live in code, not storage. R1: read the declaration's own
            # keyword tokens rather than its concatenated text.
            toks = (var.get("tokens") or "").split()
            if "constant" in toks or "immutable" in toks:
                continue
            # Only a DIRECT ElementaryTypeNameContext child is the declaration's own
            # type. Searching descendants reaches inside mapping key types, which made
            # `mapping(address => uint256) balances` look like a 20-byte address and
            # let the packer merge mappings with small variables. Mappings, arrays,
            # structs and contract types always occupy a whole slot and never pack.
            elem = type_node.find("./ElementaryTypeNameContext")
            udt = type_node.find("./UserDefinedTypeNameContext")
            if elem is not None and elem.text:
                tname, size = elem.text, self.get_variable_size(elem.text)
            elif (type_node.text or "") == "addresspayable":
                tname, size = "address", 20
            elif udt is not None and (udt.text or "").split(".")[-1] in self._enum_names:
                # R1 (found by the recall oracle): enums occupy 1 byte and pack
                tname, size = "enum", 1
            elif udt is not None and (udt.text or "").split(".")[-1] in self.index:
                # R1 (found by the recall oracle): contract/interface-typed variables are
                # addresses, 20 bytes, and pack like `address`
                tname, size = "contract", 20
            else:
                tname, size = "reference", 32
            init = var.find("./ExpressionContext")
            out.append({"name": name_node.text, "type": tname, "size": size,
                        "line": var.sourceline, "public": "public" in toks,
                        "initial_nonzero": init is not None and
                        not self._is_zero(init.text or "")})
        return out

    def _detect_storage_packing(self, tree):
        # F5: accumulate across contracts instead of overwriting.
        # F6: emit a line number so downstream sampling can pick it up.
        #
        # The saving is computed directly: slots in declaration order minus slots after a
        # decreasing-size reordering. That is a conservative (lower-bound) estimate of the
        # achievable saving and is exactly reproducible by hand.
        #
        # Revision 1:
        #  * inherited state variables come first in the storage layout and cannot be moved by
        #    the derived contract; they are now laid out before the contract's own variables
        #    (for bases declared in the same file), and only the own variables are reordered.
        #  * reordering changes the storage layout. Contracts showing signs of an
        #    upgradeable/proxy design, storage gaps, slot-addressing assembly or delegatecall
        #    are reported as CONDITIONAL with the reason.
        for contract in tree.xpath("//ContractDefinitionContext"):
            ident = contract.find("./IdentifierContext")
            contract_name = ident.text if ident is not None else "Unknown"

            variables = self._storage_vars(contract)
            if len(variables) < 2:
                continue
            inherited_vars = []
            for base in sem.linearized_bases(contract, self.index):
                inherited_vars += self._storage_vars(base)
            inherited = [v["size"] for v in inherited_vars]

            sizes = [v["size"] for v in variables]
            current = self._pack(inherited + sizes) - self._pack(inherited)
            optimal = self._pack_optimal(sizes, inherited)
            saveable = current - optimal
            if saveable <= 0:
                continue

            reasons = sem.layout_sensitivity(contract, self.index)
            app = sem.CONDITIONAL if reasons else sem.SAFE
            feats = self._slot_contexts(contract, variables, inherited_vars)
            packable = [v for v in variables if v["size"] < 32]
            line = packable[0]["line"] if packable else variables[0]["line"]
            for j in range(saveable):
                self._record("inefficient_storage_slots", line,
                             "state variables of contract %s (%d slots -> %d)"
                             % (contract_name, current, optimal),
                             contract_name,
                             "reorder state variables to pack into fewer slots",
                             app, "; ".join(reasons),
                             features=feats[j] if j < len(feats) else {})

    # -- driver ---------------------------------------------------------------

    def analyze_source(self, source_code):
        stream = InputStream(source_code)
        lexer = SolidityLexer(stream)
        lexer.removeErrorListeners()
        parser = SolidityParser(CommonTokenStream(lexer))
        parser.removeErrorListeners()
        counter = _SyntaxErrorCounter()
        parser.addErrorListener(counter)
        tree_ctx = parser.sourceUnit()
        self.syntax_errors = counter.count
        xg = XMLGenerator()
        ParseTreeWalker().walk(xg, tree_ctx)
        tree = xg.root
        self.tree = tree
        self._words, self._sources = xg.words, {}
        self.version_range = sem.pragma_range(tree)
        self.index = sem.contract_index(tree)
        self._enum_names = {(e.find("./IdentifierContext").text or "")
                            for e in tree.iter("EnumDefinitionContext")
                            if e.find("./IdentifierContext") is not None}
        # the first member of an enum is stored as zero
        self._enum_zero = {"%s.%s" % (e.find("./IdentifierContext").text or "",
                                      e.find("./EnumValueContext").text or "")
                           for e in tree.iter("EnumDefinitionContext")
                           if e.find("./IdentifierContext") is not None and
                           e.find("./EnumValueContext") is not None}

        self._detect_non_payable_constructor(tree)
        self._detect_memory_to_calldata(tree)
        self._detect_expression_patterns(tree)
        self._detect_storage_packing(tree)
        return tree

    def _source(self, el):
        """Source text of a function, block or assembly statement with one space between
        adjacent words. R1: the text of an XML node is concatenated without white space, so in
        it `else x = 1` reads `elsex=1` and `return x` reads `returnx`; looking up a variable
        by name there missed such accesses. The contents of string literals are masked."""
        span = (int(el.get("first")), int(el.get("last")))
        if span not in self._sources:
            out, prev = [], ""
            for w in self._words[span[0]:span[1]]:
                if w[0] in "\"'" and len(w) > 2:
                    w = '"s"'
                if prev and self._WORD.match(prev[-1]) and self._WORD.match(w[0]):
                    out.append(" ")
                out.append(w)
                prev = w
            self._sources[span] = "".join(out)
        return self._sources[span]

    _WORD = re.compile(r"[A-Za-z0-9_$]")

    # An operand that branches: a call other than an elementary type conversion, a division by
    # a variable (checked for zero), a conditional or a short-circuit. Compilers without shift
    # opcodes then cannot fold the exponentiation that implements a shift.
    _JUMPS = re.compile(r"(?<![A-Za-z0-9_$])(?!(?:u?int\d*|bytes\d*|address|bool|payable)\()"
                        r"[A-Za-z_$][A-Za-z0-9_$]*\(|[/%]\(*[A-Za-z_$]|\?|&&|\|\|")

    # -- semantic helpers (S1, S2) -------------------------------------------

    # Parent contexts in which the value of `x++` is discarded, so `++x` is a safe rewrite.
    _VALUE_DISCARDED_PARENTS = ("ExpressionStatementContext", "ForStatementContext")

    _BASE_IDENT = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)")
    _IDENT_ONLY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
    _NUM_LIT = re.compile(r"^(0[xX][0-9a-fA-F]+|\d+)$")

    @staticmethod
    def _constant_names(el):
        """Names of `constant` state variables of the enclosing contract."""
        anc = el.xpath("ancestor::ContractDefinitionContext")
        if not anc:
            return set()
        names = set()
        for v in anc[-1].iter("StateVariableDeclarationContext"):
            if "constant" not in (v.text or ""):
                continue
            ident = v.find("./IdentifierContext")
            if ident is not None and ident.text:
                names.add(ident.text)
        return names

    def _is_compile_time_constant(self, el, text):
        """True if `text` is a literal or a `constant` state variable.

        S3: solc constant-folds expressions whose operands are all compile-time constants,
        so `2 * 32` or `TOTAL_SUPPLY * 16` emit no runtime MUL and there is no gas to save
        by rewriting them as shifts. main5.py reported these as optimisation opportunities.
        """
        if self._NUM_LIT.match(text):
            return True
        if self._IDENT_ONLY.match(text):
            return text in self._constant_names(el)
        # R1: an arithmetic expression whose every operand is a literal or a constant
        # (`2*10**1`, `(DECIMALS*2)`) is folded too. The submitted check accepted only a
        # single operand.
        if re.fullmatch(r"[A-Za-z0-9_.()+\-*/%]+", text) and re.search(r"[+\-*/%]", text):
            parts = [x for x in re.split(r"[()+\-*/%]+", text) if x]
            return bool(parts) and all(self._is_compile_time_constant(el, x) for x in parts)
        return False

    @staticmethod
    def _state_var_names(el):
        """Names of state variables of the contract enclosing `el`."""
        anc = el.xpath("ancestor::ContractDefinitionContext")
        if not anc:
            return set()
        contract = anc[-1]
        names = set()
        for v in contract.xpath("./ContractPartContext/StateVariableDeclarationContext"
                                "|./StateVariableDeclarationContext"):
            ident = v.find("./IdentifierContext")
            if ident is not None and ident.text:
                names.add(ident.text)
        return names

    @staticmethod
    def _local_names(el):
        """Names bound locally (parameters + local declarations) in the function
        enclosing `el`. Locals shadow state variables, so assigning zero to one of
        these frees no storage and earns no refund."""
        anc = el.xpath("ancestor::FunctionDefinitionContext"
                       "|ancestor::ConstructorDefinitionContext"
                       "|ancestor::ModifierDefinitionContext")
        if not anc:
            return set()
        fn = anc[-1]
        names = set()
        for node in fn.iter():
            if node.tag in ("VariableDeclarationContext", "ParameterContext"):
                ident = node.find("./IdentifierContext")
                if ident is not None and ident.text:
                    names.add(ident.text)
        return names

    @staticmethod
    def _storage_pointer_names(el):
        """Locals and parameters of the enclosing callable declared with `storage`."""
        anc = el.xpath("ancestor::FunctionDefinitionContext"
                       "|ancestor::ConstructorDefinitionContext"
                       "|ancestor::ModifierDefinitionContext")
        if not anc:
            return set()
        names = set()
        for node in anc[-1].iter("VariableDeclarationContext", "ParameterContext"):
            loc = node.find("./StorageLocationContext")
            ident = node.find("./IdentifierContext")
            if loc is not None and (loc.text or "") == "storage" and ident is not None:
                names.add(ident.text)
        return names

    @staticmethod
    def _in_constructor(el):
        """True if `el` sits inside a constructor, including the pre-0.5.0 form where the
        constructor is a function whose name equals the contract name.

        Storage is all-zero while a constructor runs, so assigning zero there clears
        nothing and earns no refund.
        """
        if el.xpath("ancestor::ConstructorDefinitionContext"):
            return True
        fns = el.xpath("ancestor::FunctionDefinitionContext")
        if not fns:
            return False
        fn = fns[-1]
        fn_ident = fn.find("./IdentifierContext")
        if fn_ident is None or not fn_ident.text:
            return False
        contracts = el.xpath("ancestor::ContractDefinitionContext")
        if not contracts:
            return False
        c_ident = contracts[-1].find("./IdentifierContext")
        return c_ident is not None and c_ident.text == fn_ident.text

    def _refund_target(self, el, lhs_text):
        """Classify the assignment target of a candidate storage-reset detection.

        Returns 'storage', 'local', or 'unresolved'. main5.py made no such distinction,
        so `localVar = 0` was reported as a 15,000-gas storage refund.
        """
        m = self._BASE_IDENT.match(lhs_text)
        if not m:
            return "unresolved"
        base = m.group(1)
        if base in self._local_names(el):
            # R1: a local or parameter declared `storage` is a pointer into storage
            # (`UserInfo storage user = ...; user.amount = 0;`), so clearing through it
            # does release a slot. main5.py and the submitted tool missed these.
            if base in self._storage_pointer_names(el):
                return "storage"
            return "local"
        if base in self._state_var_names(el):
            return "storage"
        return "unresolved"

    def _shift_applicability(self, el, op, kids, left, right):
        """Decide whether `x * 2**k` -> `x << k` or `x / 2**k` -> `x >> k` preserves
        behaviour, from the operand's declared signedness and the overflow-checking context.

          division,       unsigned  -> SAFE        (DIV and SHR agree exactly)
          division,       signed    -> UNSAFE      (SAR rounds towards -inf, SDIV towards 0)
          multiplication, checked   -> CONDITIONAL (checked MUL reverts on overflow; SHL wraps)
          multiplication, unchecked -> SAFE        (both wrap modulo 2**N, for either sign)
          type not resolved         -> CONDITIONAL
        """
        operand = kids[0] if (op == "/" or not is_power_of_two(left)) else kids[1]
        sign = sem.signedness(operand, self.index, self.tree)
        if op == "/":
            if sign == "unsigned":
                return sem.SAFE, ""
            if sign == "signed":
                return sem.UNSAFE, ("signed division rounds towards zero but an arithmetic right "
                                    "shift rounds towards negative infinity")
            return sem.CONDITIONAL, ("operand type not resolved statically; the shift is "
                                     "equivalent only for unsigned operands")
        checked = sem.checked_arithmetic(self.version_range, el)
        if checked == "no":
            return sem.SAFE, ""       # wrapping MUL and SHL agree bit-for-bit for any integer
        if checked == "yes":
            return sem.CONDITIONAL, ("solc >= 0.8 checks the multiplication for overflow and "
                                     "reverts; a shift wraps silently, so the rewrite is "
                                     "behaviour-preserving only if overflow is impossible or the "
                                     "expression is moved into an unchecked block")
        return sem.CONDITIONAL, ("the pragma admits both checked (>= 0.8) and unchecked "
                                 "compilers; under >= 0.8 the shift drops the overflow check")

    def _detect_expression_patterns(self, tree):
        """Single traversal of ExpressionContext nodes for the three expression-level
        patterns. Functionally identical to running the three detectors separately
        (verified by tests/test_detection.py) but ~3x faster, which matters for the
        runtime-scalability experiment."""
        seen_inc, seen_shift, seen_refund = set(), set(), set()
        for el in tree.iter("ExpressionContext"):
            t = el.text or ""
            if not t:
                continue

            # -- post increment
            if ("++" in t or "--" in t) and self._is_post_inc(el, t):
                # S1: `++x` is only a safe rewrite where the value of `x++` is discarded.
                # In `uint z = i++;` or `a[i++]` the post-increment value IS used, so
                # rewriting changes behaviour - those are false positives.
                parent = el.getparent()
                if parent is None or parent.tag not in self._VALUE_DISCARDED_PARENTS:
                    continue
                key = (el.sourceline, t)
                if key not in seen_inc:
                    seen_inc.add(key)
                    base = self._BASE_IDENT.match(t)
                    bname = base.group(1) if base else ""
                    storage = (bname in self._state_var_names(el)
                               and bname not in self._local_names(el)) or "." in t or "[" in t
                    in_loop = parent.tag == "ForStatementContext" or bool(el.xpath(
                        "ancestor::ForStatementContext|ancestor::WhileStatementContext"
                        "|ancestor::DoWhileStatementContext"))
                    self._record("post_increment", el.sourceline, t, self._contract_of(el),
                                 "use pre-increment (++i) instead of post-increment (i++)",
                                 features={"counter": "storage" if storage else "local",
                                           "position": "loop update" if parent.tag ==
                                           "ForStatementContext" else "statement",
                                           "checked": sem.checked_arithmetic(
                                               self.version_range, el),
                                           "in_loop": in_loop})
                continue

            # -- power-of-two multiply/divide
            if "*" in t or "/" in t:
                kids = [c for c in el if c.tag == "ExpressionContext"]
                if len(kids) == 2:
                    left, right = (kids[0].text or ""), (kids[1].text or "")
                    for op in ("*", "/"):
                        if t != left + op + right:
                            continue
                        if op == "*":
                            powered = is_power_of_two(left) or is_power_of_two(right)
                        else:
                            powered = is_power_of_two(right)
                        if not powered:
                            break
                        # S3: skip expressions solc folds at compile time
                        if (self._is_compile_time_constant(el, left)
                                and self._is_compile_time_constant(el, right)):
                            break
                        key = (el.sourceline, t)
                        if key not in seen_shift:
                            seen_shift.add(key)
                            app, why = self._shift_applicability(el, op, kids, left, right)
                            self._record(
                                "potential_bitshift_optimization", el.sourceline, t,
                                self._contract_of(el),
                                "replace power-of-two %s with bit shift" %
                                ("multiplication" if op == "*" else "division"),
                                app, why,
                                features={"op": "mul" if op == "*" else "div",
                                          "checked": sem.checked_arithmetic(
                                              self.version_range, el),
                                          "jumps": bool(self._JUMPS.search(t)),
                                          "in_loop": bool(el.xpath(
                                              "ancestor::ForStatementContext"
                                              "|ancestor::WhileStatementContext"
                                              "|ancestor::DoWhileStatementContext"))})
                        break

            # -- storage reset / gas refund
            hit = None
            m = self._ZERO_ASSIGN.match(t) if t.endswith("0") else None
            if m:
                # S5: inside a constructor every storage slot is already zero, so writing
                # zero clears nothing and earns no refund (it is a wasted SSTORE, which is
                # a different pattern). main5.py credited these the full refund.
                if self._in_constructor(el):
                    continue
                # S2: only STORAGE resets earn a refund. `uint256 localVar = 0` does not.
                target = self._refund_target(el, m.group("lhs"))
                if target == "local":
                    continue
                hit = "storage slot assigned zero" if target == "storage" \
                    else "assigned zero (target not statically resolved)"
            elif t.startswith("delete") and self._is_delete_expr(el):
                # R1: `delete x` on a memory/stack local releases no storage either.
                target = self._refund_target(el, t[len("delete"):])
                if target == "local" or self._in_constructor(el):
                    continue
                hit = "delete releases the storage slot" if target == "storage" \
                    else "assigned zero (target not statically resolved)"
            if hit:
                key = (el.sourceline, t)
                if key not in seen_refund:
                    seen_refund.add(key)
                    resolved = hit != "assigned zero (target not statically resolved)"
                    target_text = m.group("lhs") if m else t[len("delete"):]
                    tb = self._BASE_IDENT.match(target_text)
                    fn = sem.enclosing_callable(el)
                    warm = False
                    if tb and fn is not None:
                        uses = re.findall(r"(?<![A-Za-z0-9_$.])" + re.escape(tb.group(1)) +
                                          r"(?![A-Za-z0-9_$])", self._source(fn))
                        warm = len(uses) >= 2   # also read/written elsewhere in the function
                    self._record("gas_refund", el.sourceline, t[:120],
                                 self._contract_of(el), hit,
                                 sem.SAFE if resolved else sem.CONDITIONAL,
                                 "" if resolved else "assignment target not resolved to a state "
                                 "variable; a refund applies only to a storage slot",
                                 features={"slot_accessed_in_function": warm})

    def analyze_file(self, file_path):
        self.reset()
        with open(file_path, "rb") as fh:
            raw = fh.read()
        source_code = raw.decode("utf-8", errors="replace")
        self.analyze_source(source_code)

        result = {
            "file_name": os.path.basename(file_path),
            "full_path": file_path,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "syntax_errors": self.syntax_errors,
            "gas_savings": self.gas_savings,
            "total_patterns": sum(self.pattern_occurrences.values()),
        }
        lo, hi = self.version_range
        result["pragma_min"] = "%d.%d.%d" % lo if lo else ""
        for p in PATTERN_NAMES:
            result["%s_count" % p] = self.pattern_occurrences[p]
            result["%s_savings" % p] = (0 if p in INFORMATIONAL_PATTERNS
                                        else self.pattern_occurrences[p] * PATTERN_SAVINGS[p])
            result["%s_conditional" % p] = sum(1 for d in self.detections
                                               if d["pattern"] == p
                                               and d["applicability"] == sem.CONDITIONAL)
            result["%s_rejected" % p] = sum(1 for d in self.rejected if d["pattern"] == p)
        return result
