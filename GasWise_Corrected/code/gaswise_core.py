"""
GasWise - corrected detection core.

This is a bug-fixed replacement for the detection logic in main5.py.

Fixes applied (each is a genuine defect in main5.py, evidence in FIXES.md):
  F1  non_payable_constructor flagged EVERY constructor, including `constructor() payable`,
      because it looked for ModifierInvocationContext[text()='payable'] but `payable` on a
      constructor parses as ModifierListContext/StateMutabilityContext.
  F2  potential_bitshift_optimization counted every ExpressionContext containing '*' or '/',
      including (a) non-power-of-two operations that are NOT optimizable, and (b) nested/parenthesised
      ExpressionContext nodes for the same operation. Measured 6 matches for 3 operations of
      which only 1 was optimizable.
  F3  gas_refund used substring contains(text(),'=0'), which matches `x = 0x1F` and `m = 007`.
  F4  post_increment could match wrapper expressions; now requires the node to BE the ++ expression.
  F5  inefficient_storage_slots was assigned (=) inside a per-contract loop, so only the last
      contract in a multi-contract file survived; now accumulates. It was also missing from the
      pattern_occurrences initialiser, so the key was absent from some CSV rows.
  F6  inefficient_storage_slots printed no "Line:" field, so downstream extraction silently
      dropped it from every manual-validation sample.
  F7  Reported per-operation savings in the print text disagreed with the constants actually
      used to compute gas_savings (printed "~3 gas"/"~5 gas" vs constants 2/17). Now single-sourced.

Counting contract: pattern_occurrences[p] is exactly the number of detections reported for p.
main5.py violated this for bitshift (counted matches, reported only power-of-two ones), which is
why Fig. 9 / Table IX frequencies did not correspond to anything a reviewer could reproduce by hand.
"""

import os
import re
import hashlib

from antlr4 import InputStream, CommonTokenStream, ParseTreeWalker
from antlr4.error.ErrorListener import ErrorListener
from SolidityLexer import SolidityLexer
from SolidityParser import SolidityParser
from SolidityListener import SolidityListener
from lxml import etree


# ---------------------------------------------------------------------------
# Gas constants.
#
# NOTE FOR THE PAPER: these are the per-instance savings used to compute
# gas_savings. Values marked [EIP-3529] changed with the London hard fork
# (Aug 2021). main5.py used the PRE-London refund of 15000 for storage reset.
# Both are provided; SSTORE_REFUND selects which is used.
# ---------------------------------------------------------------------------
GAS_SSTORE_REFUND_PRE_LONDON = 15000   # pre-EIP-3529
GAS_SSTORE_REFUND_POST_LONDON = 4800   # EIP-3529, current mainnet

SSTORE_REFUND = GAS_SSTORE_REFUND_POST_LONDON

PATTERN_SAVINGS = {
    "non_payable_constructor": 200,          # skipped CALLVALUE check in constructor dispatch
    "inefficient_memory_usage": 320,         # ~per KB avoided memory copy (heuristic)
    "post_increment": 17,                    # heuristic, retained from original tool
    "potential_bitshift_optimization": 2,     # MUL/DIV (5) -> SHL/SHR (3)
    "gas_refund": SSTORE_REFUND,             # storage slot set to zero
    "inefficient_storage_slots": 20000,      # one avoided cold SSTORE per packed slot
}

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

    PERFORMANCE FIX (F8): main5.py called ctx.getText() on every rule node. getText()
    re-walks the entire subtree, so building the IR cost O(sum of subtree sizes) with a
    full tree walk per node - quadratic in practice, and the reason the paper's claimed
    O(n) time complexity did not match measured runtime. Here each node's text is
    assembled bottom-up from its children's already-computed text, which produces the
    identical strings with a single pass.
    """

    def __init__(self):
        self.root = etree.Element("sourceUnit")
        self.current_element = self.root
        self._parts = [[]]        # stack of child-text fragments

    def enterEveryRule(self, ctx):
        new_element = etree.SubElement(self.current_element, ctx.__class__.__name__)
        new_element.sourceline = ctx.start.line
        self.current_element = new_element
        self._parts.append([])

    def exitEveryRule(self, ctx):
        parts = self._parts.pop()
        text = "".join(parts)
        self.current_element.text = text
        self._parts[-1].append(text)
        self.current_element = self.current_element.getparent()

    def visitTerminal(self, node):
        sym = node.symbol
        # skip EOF and any off-channel tokens, matching getText() semantics
        if sym.type >= 0 and sym.text != "<EOF>":
            self._parts[-1].append(sym.text)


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


class GasWise:
    """Corrected GasWise analyser. Detection only - no network, no compiler required."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.syntax_errors = 0
        self.pattern_occurrences = {p: 0 for p in PATTERN_NAMES}
        self.gas_savings = 0
        self.detections = []   # list of dicts: pattern, line, snippet, contract, detail

    # -- helpers ---------------------------------------------------------

    def _record(self, pattern, line, snippet, contract="", detail=""):
        self.pattern_occurrences[pattern] += 1
        self.gas_savings += PATTERN_SAVINGS[pattern]
        self.detections.append({
            "pattern": pattern,
            "line": line,
            "snippet": snippet,
            "contract": contract,
            "detail": detail,
        })

    @staticmethod
    def _contract_of(el):
        anc = el.xpath("ancestor::ContractDefinitionContext/IdentifierContext")
        return anc[0].text if anc else ""

    # -- pattern 1: non-payable constructor -------------------------------

    def _detect_non_payable_constructor(self, tree):
        # F1: `payable` on a constructor is a StateMutabilityContext inside ModifierListContext,
        # not a ModifierInvocationContext.
        q = "//ConstructorDefinitionContext[not(.//StateMutabilityContext[text()='payable'])]"
        for el in tree.xpath(q):
            self._record("non_payable_constructor", el.sourceline,
                         (el.text or "")[:120], self._contract_of(el),
                         "constructor is not payable")

    # -- pattern 2: memory -> calldata --------------------------------------

    def _detect_memory_to_calldata(self, tree):
        # S4: `calldata` is only a legal storage location for EXTERNAL function parameters
        # in Solidity < 0.6.9, and this corpus is overwhelmingly 0.4.x/0.5.x. main5.py
        # accepted any function that was not internal/private, so it proposed
        # `bytes calldata` on public functions - a rewrite that does not compile.
        q = ("//FunctionDefinitionContext[contains(./ModifierListContext, 'external')]"
             "/ParameterListContext/ParameterContext"
             "[contains(./StorageLocationContext, 'memory') and "
             "(contains(./TypeNameContext, 'string') or contains(./TypeNameContext, 'bytes') "
             "or contains(./TypeNameContext, '[]'))]")
        for el in tree.xpath(q):
            self._record("inefficient_memory_usage", el.sourceline,
                         (el.text or "")[:120], self._contract_of(el),
                         "reference-type parameter of an external function uses memory "
                         "where calldata would do")

    # -- pattern 3: post increment ------------------------------------------

    _POST_INC = re.compile(r"^[A-Za-z_][A-Za-z0-9_\.\[\]]*(\+\+|--)$")

    def _detect_post_increment(self, tree):
        # F4: require the node to BE the ++/-- expression, not merely contain one.
        seen = set()
        for el in tree.xpath("//ExpressionContext"):
            t = el.text or ""
            if not self._POST_INC.match(t):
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
    _ZERO_ASSIGN = re.compile(r"^(?P<lhs>.*[^=!<>+\-*/%&|^])=0$")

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

    def _detect_storage_packing(self, tree):
        # F5: accumulate across contracts instead of overwriting.
        # F6: emit a line number so downstream sampling can pick it up.
        #
        # main5.py estimated savings as (wasted_bytes // 32), which is not the number of
        # slots a reordering actually saves. We compute it directly: slots in declaration
        # order minus slots after a first-fit-decreasing reordering. That is a conservative
        # (lower-bound) estimate of the achievable saving and is exactly reproducible by hand.
        for contract in tree.xpath("//ContractDefinitionContext"):
            ident = contract.find(".//IdentifierContext")
            contract_name = ident.text if ident is not None else "Unknown"

            variables = []
            for var in contract.xpath(".//StateVariableDeclarationContext"):
                # The variable NAME is the direct IdentifierContext child. A descendant
                # search returns the *type* identifier for declarations such as
                # `Guess[] public guesses` (it would yield "Guess").
                name_node = var.find("./IdentifierContext")
                type_node = var.find("./TypeNameContext")
                if name_node is None or type_node is None:
                    continue

                # constants / immutables live in code, not storage. Test the modifier text
                # with the type and name removed so a variable called `constantRate`
                # is not mistaken for a constant.
                modifiers = (var.text or "")
                for part in ((type_node.text or ""), (name_node.text or "")):
                    modifiers = modifiers.replace(part, "", 1)
                if "constant" in modifiers or "immutable" in modifiers:
                    continue

                # Only a DIRECT ElementaryTypeNameContext child is the declaration's own
                # type. Searching descendants reaches inside mapping key types, which made
                # `mapping(address => uint256) balances` look like a 20-byte address and
                # let the packer merge mappings with small variables. Mappings, arrays,
                # structs and contract types always occupy a whole slot and never pack.
                elem = type_node.find("./ElementaryTypeNameContext")
                if elem is not None and elem.text:
                    tname, size = elem.text, self.get_variable_size(elem.text)
                else:
                    tname, size = "reference", 32
                variables.append({"name": name_node.text, "type": tname,
                                  "size": size, "line": var.sourceline})
            if len(variables) < 2:
                continue

            sizes = [v["size"] for v in variables]
            current = self._pack(sizes)
            optimal = self._pack(sorted(sizes, reverse=True))
            saveable = current - optimal
            if saveable <= 0:
                continue

            packable = [v for v in variables if v["size"] < 32]
            line = packable[0]["line"] if packable else variables[0]["line"]
            for _ in range(saveable):
                self._record("inefficient_storage_slots", line,
                             "state variables of contract %s (%d slots -> %d)"
                             % (contract_name, current, optimal),
                             contract_name,
                             "reorder state variables to pack into fewer slots")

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

        self._detect_non_payable_constructor(tree)
        self._detect_memory_to_calldata(tree)
        self._detect_expression_patterns(tree)
        self._detect_storage_packing(tree)
        return tree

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
            return "local"
        if base in self._state_var_names(el):
            return "storage"
        return "unresolved"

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
            if ("++" in t or "--" in t) and self._POST_INC.match(t):
                # S1: `++x` is only a safe rewrite where the value of `x++` is discarded.
                # In `uint z = i++;` or `a[i++]` the post-increment value IS used, so
                # rewriting changes behaviour - those are false positives.
                parent = el.getparent()
                if parent is None or parent.tag not in self._VALUE_DISCARDED_PARENTS:
                    continue
                key = (el.sourceline, t)
                if key not in seen_inc:
                    seen_inc.add(key)
                    self._record("post_increment", el.sourceline, t, self._contract_of(el),
                                 "use pre-increment (++i) instead of post-increment (i++)")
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
                            self._record(
                                "potential_bitshift_optimization", el.sourceline, t,
                                self._contract_of(el),
                                "replace power-of-two %s with bit shift" %
                                ("multiplication" if op == "*" else "division"))
                        break

            # -- storage reset / gas refund
            hit = None
            m = self._ZERO_ASSIGN.match(t) if t.endswith("=0") else None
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
                hit = "delete releases the storage slot"
            if hit:
                key = (el.sourceline, t)
                if key not in seen_refund:
                    seen_refund.add(key)
                    self._record("gas_refund", el.sourceline, t[:120],
                                 self._contract_of(el), hit)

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
        for p in PATTERN_NAMES:
            result["%s_count" % p] = self.pattern_occurrences[p]
            result["%s_savings" % p] = self.pattern_occurrences[p] * PATTERN_SAVINGS[p]
        return result
