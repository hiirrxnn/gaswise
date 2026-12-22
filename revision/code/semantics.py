"""
Lightweight semantic layer for GasWise (revision 1).

The submitted version of GasWise matched patterns syntactically. Some
rewrites are only valid under semantic conditions the syntax does not show:

  * a shift is equivalent to division by 2**k only for UNSIGNED operands (SAR rounds towards
    negative infinity, signed division rounds towards zero);
  * from Solidity 0.8.0, `x * 2**k` reverts on overflow while `x << k` silently wraps, so the
    rewrite removes a safety check unless it sits in an `unchecked` block;
  * `memory -> calldata` only compiles if the function never writes to the parameter;
  * reordering state variables changes the storage layout, which breaks upgradeable
    (proxy-based) contracts and any inline assembly that addresses slots directly.

This module resolves just enough static information to decide those conditions on the XML IR
without a compiler: the declared Solidity version range, the declared type of an expression's
operands (locals, parameters, return variables, state variables of the contract and of base
contracts declared in the same file, file-level constants, casts and literals), whether an
expression sits in an `unchecked` block, and storage-layout facts about a contract.

Every decision is three-valued. Where the information cannot be resolved statically the
detection is kept but marked CONDITIONAL with the reason, rather than silently accepted
(which would overstate precision) or silently dropped (which would understate recall).
"""

import re

SAFE = "safe"
CONDITIONAL = "conditional"
UNSAFE = "unsafe"

# ---------------------------------------------------------------------------
# Solidity version range from the pragma
# ---------------------------------------------------------------------------

_VER = re.compile(r"(\^|~|>=|<=|>|<|=)?\s*(\d+)\.(\d+)(?:\.(\d+))?")


def _next_minor(v):
    return (v[0], v[1] + 1, 0)


def pragma_range(tree):
    """(min_inclusive, max_exclusive) of the first `pragma solidity`, or (None, None).

    Handles ^, ~, >=, >, <, <=, = and bare versions, and conjunctions such as
    `>=0.4.22 <0.6.0`. Disjunctions (`||`) take the widest range.
    """
    for p in tree.iter("PragmaDirectiveContext"):
        name = p.find("./PragmaNameContext")
        if name is None or (name.text or "") != "solidity":
            continue
        text = (p.find("./PragmaValueContext").text or "") if p.find("./PragmaValueContext") is not None else ""
        lo, hi = None, None
        for alt in text.split("||"):
            alo, ahi = None, None
            for op, a, b, c in _VER.findall(alt):
                v = (int(a), int(b), int(c or 0))
                if op in ("^", "~"):
                    alo, ahi = v, (_next_minor(v) if v[0] == 0 else (v[0] + 1, 0, 0))
                elif op in (">=", ">"):
                    alo = v
                elif op == "<":
                    ahi = v
                elif op == "<=":
                    ahi = (v[0], v[1], v[2] + 1)
                else:  # exact
                    alo, ahi = v, (v[0], v[1], v[2] + 1)
            if alo is None and ahi is None:
                continue
            alo = alo if alo is not None else (0, 0, 0)
            ahi = ahi if ahi is not None else (99, 0, 0)
            lo = alo if lo is None else min(lo, alo)
            hi = ahi if hi is None else max(hi, ahi)
        return lo, hi
    return None, None


def checked_arithmetic(version_range, el):
    """'yes' | 'no' | 'maybe': does arithmetic at `el` revert on overflow?"""
    if el.xpath("ancestor::UncheckedBlockContext"):
        return "no"
    lo, hi = version_range
    if lo is not None and lo >= (0, 8, 0):
        return "yes"
    if hi is not None and hi <= (0, 8, 0):
        return "no"
    return "maybe"


def version_at_least(version_range, v):
    """'yes' | 'no' | 'maybe' that every compiler admitted by the pragma is >= v."""
    lo, hi = version_range
    if lo is not None and lo >= v:
        return "yes"
    if hi is not None and hi <= v:
        return "no"
    return "maybe"


# ---------------------------------------------------------------------------
# Contracts, inheritance and declarations within one file
# ---------------------------------------------------------------------------

def contract_index(tree):
    """name -> ContractDefinitionContext for every contract/library/interface in the file."""
    idx = {}
    for c in tree.iter("ContractDefinitionContext"):
        ident = c.find("./IdentifierContext")
        if ident is not None and ident.text:
            idx.setdefault(ident.text, c)
    return idx


def base_names(contract):
    out = []
    for spec in contract.findall("./InheritanceSpecifierContext"):
        udt = spec.find("./UserDefinedTypeNameContext")
        if udt is not None and udt.text:
            out.append(udt.text.split(".")[-1])
    return out


def linearized_bases(contract, index, _seen=None):
    """Base contracts in storage-layout order (most base first), restricted to those defined
    in the same file. Approximates C3 linearisation, which agrees with it for the single and
    simple multiple inheritance found in practice."""
    _seen = set() if _seen is None else _seen
    order = []
    for name in base_names(contract):
        if name in _seen or name not in index:
            continue
        _seen.add(name)
        for b in linearized_bases(index[name], index, _seen) + [index[name]]:
            if b not in order:
                order.append(b)
    return order


def own_state_vars(contract):
    return contract.xpath("./ContractPartContext/StateVariableDeclarationContext"
                          "|./StateVariableDeclarationContext")


def _decl_type(node):
    t = node.find("./TypeNameContext")
    return (t.text or "") if t is not None else ""


def _decl_name(node):
    i = node.find("./IdentifierContext")
    return (i.text or "") if i is not None else ""


def enclosing_contract(el):
    anc = el.xpath("ancestor::ContractDefinitionContext")
    return anc[-1] if anc else None


def enclosing_callable(el):
    anc = el.xpath("ancestor::FunctionDefinitionContext|ancestor::ConstructorDefinitionContext"
                   "|ancestor::ModifierDefinitionContext|ancestor::FallbackFunctionDefinitionContext"
                   "|ancestor::ReceiveFunctionDefinitionContext")
    return anc[-1] if anc else None


def declared_type(el, name, index, tree):
    """Declared type text of identifier `name` as seen from `el`, or None."""
    fn = enclosing_callable(el)
    if fn is not None:
        for node in fn.iter("VariableDeclarationContext", "ParameterContext"):
            if _decl_name(node) == name:
                return _decl_type(node)
    c = enclosing_contract(el)
    if c is not None:
        for owner in [c] + list(reversed(linearized_bases(c, index))):
            for v in own_state_vars(owner):
                if _decl_name(v) == name:
                    return _decl_type(v)
    for v in tree.xpath("./StateVariableDeclarationContext"):   # file-level constants
        if _decl_name(v) == name:
            return _decl_type(v)
    return None


# ---------------------------------------------------------------------------
# Expression typing (signedness only)
# ---------------------------------------------------------------------------

_INT_T = re.compile(r"^int\d*$")
_UINT_T = re.compile(r"^uint\d*$")
_NUM = re.compile(r"^(0[xX][0-9a-fA-F_]+|[0-9][0-9_]*(e[0-9]+)?)$")
_IDENT = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")
_ARITH = ("+", "-", "*", "/", "%", "**", "&", "|", "^", "<<", ">>")


def element_type(type_text):
    """Type of `x[i]` given the type of `x`."""
    if type_text is None:
        return None
    m = re.match(r"^mapping\((?:[^=]*)=>(.*)\)$", type_text)
    if m:
        return m.group(1)
    m = re.match(r"^(.*)\[[^\[\]]*\]$", type_text)
    if m:
        return m.group(1)
    return None


def signedness_of_type(type_text):
    if type_text is None:
        return None
    if _INT_T.match(type_text):
        return "signed"
    if _UINT_T.match(type_text):
        return "unsigned"
    return None


def signedness(el, index, tree, depth=0):
    """'signed' | 'unsigned' | None (unknown) for an ExpressionContext."""
    if depth > 12:
        return None
    t = el.text or ""
    kids = [c for c in el if c.tag == "ExpressionContext"]

    if not kids:
        if _NUM.match(t):
            return "unsigned"
        if _IDENT.match(t):
            return signedness_of_type(declared_type(el, t, index, tree))
        return None

    if len(kids) == 1:
        k = kids[0]
        kt = k.text or ""
        if t == "(" + kt + ")":
            return signedness(k, index, tree, depth + 1)
        if t == "-" + kt:
            return "signed" if _NUM.match(kt) else signedness(k, index, tree, depth + 1)
        if t == kt + ".length":
            return "unsigned"
        # cast: uint256(x) / int(x)
        m = re.match(r"^((?:u?int)\d*)\(", t)
        if m and t.endswith(")"):
            return signedness_of_type(m.group(1))
        return None

    if len(kids) == 2:
        a, b = (kids[0].text or ""), (kids[1].text or "")
        if t == a + "[" + b + "]":
            base = kids[0]
            if _IDENT.match(a):
                return signedness_of_type(element_type(declared_type(base, a, index, tree)))
            return None
        for op in _ARITH:
            if t == a + op + b:
                if op in ("<<", ">>", "**"):          # result has the type of the left operand
                    return signedness(kids[0], index, tree, depth + 1)
                sa = signedness(kids[0], index, tree, depth + 1)
                sb = signedness(kids[1], index, tree, depth + 1)
                if "signed" in (sa, sb):
                    return "signed"
                if sa == "unsigned" and sb == "unsigned":
                    return "unsigned"
                return None
    return None


# ---------------------------------------------------------------------------
# Storage-layout sensitivity
# ---------------------------------------------------------------------------

_UPGRADEABLE_BASE = re.compile(r"(Upgradeable|Initializable|UUPS|Proxy|Upgradable)", re.I)
_INITIALIZER = ("initializer", "reinitializer", "onlyInitializing")
# A contract that delegates to itself (multicall) uses its own layout on both sides.
_DELEGATES = re.compile(r"(?<!address\(this\))\.(?:delegatecall|callcode)\b"
                        r"|(?<![A-Za-z0-9_$.])(?:delegatecall|callcode)\(")
_SLOT_ACCESS = re.compile(r"(?<![A-Za-z0-9_$])s(?:load|store)\(|[._]slot(?![A-Za-z0-9_$])")


def layout_sensitivity(contract, index):
    """List of reasons why reordering this contract's state variables may not be a safe
    rewrite. Empty list: no indicator found.

    The layout of a contract is a prefix of the layout of every contract that inherits from
    it, so the whole inheritance chain is examined in both directions (within the file)."""
    own = _decl_name(contract)
    heirs = [c for c in index.values() if c is not contract and
             any(b is contract for b in linearized_bases(c, index))]
    family = [contract] + linearized_bases(contract, index) + heirs
    reasons = []
    names = {n for c in family for n in [_decl_name(c)] + base_names(c) if n != own}
    upgradeable = sorted(n for n in names if _UPGRADEABLE_BASE.search(n))
    if upgradeable or _UPGRADEABLE_BASE.search(own):
        reasons.append("is part of an upgradeable/proxy design (%s); reordering breaks "
                       "storage-layout compatibility with deployed implementations"
                       % ", ".join(upgradeable or [own]))
    gap = [_decl_name(v) for c in family for v in own_state_vars(c)
           if _decl_name(v).startswith("__gap")]
    if gap:
        reasons.append("declares a storage gap (%s), a convention of upgradeable contracts"
                       % gap[0])
    if any(_decl_name(m) in _INITIALIZER for c in family
           for m in c.iter("ModifierInvocationContext", "ModifierDefinitionContext")):
        reasons.append("uses an `initializer` modifier, a convention of upgradeable contracts")
    if any(_SLOT_ACCESS.search(a.text or "") for c in family
           for a in c.iter("InlineAssemblyStatementContext")):
        reasons.append("inline assembly addresses storage slots directly")
    if any(_DELEGATES.search(c.text or "") for c in family):
        reasons.append("uses delegatecall, so its storage may be shared with another contract")
    return reasons


# ---------------------------------------------------------------------------
# Parameter usage, for memory -> calldata
# ---------------------------------------------------------------------------

def parameter_writes(source, name):
    """True if the function body writes to parameter `name` or to any element or member of it.
    A `calldata` parameter is read-only, so such a write makes the rewrite fail to compile.
    `source` separates adjacent words with a space, see GasWise._source."""
    n = re.escape(name)
    lead, end = r"(?<![A-Za-z0-9_$.])", r"(?![A-Za-z0-9_$])"
    access = r"(?:\[[^\[\]]*(?:\[[^\[\]]*\][^\[\]]*)*\]|\.[A-Za-z_$][A-Za-z0-9_$]*)*"
    if re.search(lead + n + access + r"(?:=(?!=)|\+=|-=|\*=|/=|%=|\|=|&=|\^=|<<=|>>=|\+\+|--)",
                 source):
        return True
    if re.search(r"(?:\+\+|--|delete )" + n + end, source):
        return True
    return re.search(lead + n + access + r"\.(push|pop)\(", source) is not None


def parameter_passed_on(source, name):
    """True if `name` is passed whole as an argument to another call: if the callee takes a
    `memory` parameter the copy is only moved, not avoided."""
    n = re.escape(name)
    return re.search(r"[(,]" + n + r"(?=[,)])", source) is not None


def parameter_in_assembly(blocks, name):
    """True if one of the inline assembly statements mentions `name`."""
    pat = r"(?<![A-Za-z0-9_$.])" + re.escape(name) + r"(?![A-Za-z0-9_$])"
    return any(re.search(pat, b) for b in blocks)
