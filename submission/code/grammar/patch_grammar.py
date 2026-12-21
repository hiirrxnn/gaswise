#!/usr/bin/env python3
"""
Patch Solidity.g4 to accept Solidity 0.6-0.8 syntax.

The grammar is Federico Bond's solidity-antlr4, which targets Solidity <= 0.5.
Everything below is additive: no existing parser rule is renamed or removed, so
every XPath query in gaswise_core.py keeps matching the same context classes.
"""
import re
import sys

src = open(sys.argv[1]).read()


def sub1(pattern, repl, label):
    global src
    # lambda repl: re.sub would otherwise interpret \r, \n, \1 in the replacement
    new, n = re.subn(pattern, lambda _m: repl, src, count=1)
    if n != 1:
        sys.exit("PATCH FAILED: %s" % label)
    src = new
    print("  ok  %s" % label)


# ---------------------------------------------------------------- NatSpec
# NatSpec was a visible token admitted only before contract/function/event
# declarations, so NatSpec anywhere else (constructors, structs, enums, state
# variables, statements) was a syntax error. Put it on the hidden channel like
# every other comment. Nothing in gaswise_core.py inspects NatSpec nodes.
sub1(r"NatSpecSingleLine\n  : \('///' \.\*\? \[\\r\\n\]\) \+ ;",
     "NatSpecSingleLine\n  : ('///' .*? [\\r\\n]) + -> channel(HIDDEN) ;",
     "NatSpecSingleLine -> HIDDEN")
sub1(r"NatSpecMultiLine\n  : '/\*\*' \.\*\? '\*/' ;",
     "NatSpecMultiLine\n  : '/**' .*? '*/' -> channel(HIDDEN) ;",
     "NatSpecMultiLine -> HIDDEN")
sub1(r"natSpec\n  : NatSpecSingleLine\n  \| NatSpecMultiLine ;\n",
     "", "drop dead natSpec rule")
src = src.replace("natSpec? ", "")
print("  ok  drop natSpec? references")

# ---------------------------------------------------------------- top level
# Free functions (0.7), file-level constants, enums, structs, custom errors and
# user-defined value types may all appear outside a contract.
sub1(r"sourceUnit\n  : \(pragmaDirective \| importDirective \| contractDefinition\)\* EOF ;",
     "sourceUnit\n  : (pragmaDirective | importDirective | contractDefinition\n"
     "    | functionDefinition | structDefinition | enumDefinition\n"
     "    | errorDefinition | userDefinedValueTypeDefinition\n"
     "    | stateVariableDeclaration | usingForDeclaration)* EOF ;",
     "sourceUnit: file-level declarations")

# abstract contract (0.6)
sub1(r"  : \( 'contract' \| 'interface' \| 'library' \) identifier",
     "  : AbstractKeyword? ( 'contract' | 'interface' | 'library' ) identifier",
     "abstract contract")

# ---------------------------------------------------------------- contract body
sub1(r"contractPart\n  : stateVariableDeclaration",
     "contractPart\n  : receiveDefinition\n  | fallbackDefinition\n"
     "  | errorDefinition\n  | userDefinedValueTypeDefinition\n"
     "  | stateVariableDeclaration",
     "contractPart: receive/fallback/error/UDVT")

# receive() and fallback() lost the 'function' keyword in 0.6.
sub1(r"constructorDefinition\n  : 'constructor'",
     "receiveDefinition\n  : ReceiveKeyword parameterList modifierList block ;\n\n"
     "fallbackDefinition\n  : FallbackKeyword parameterList modifierList returnParameters? block ;\n\n"
     "errorDefinition\n  : ErrorKeyword identifier eventParameterList ';' ;\n\n"
     "userDefinedValueTypeDefinition\n  : TypeKeyword identifier 'is' elementaryTypeName ';' ;\n\n"
     "constructorDefinition\n  : 'constructor'",
     "receive/fallback/error/UDVT rules")

# virtual / override on functions and modifiers (0.6). 'override' may carry a
# base list: override(A, B).
sub1(r"modifierList\n  : \( modifierInvocation \| stateMutability \| ExternalKeyword",
     "overrideSpecifier\n  : OverrideKeyword ( '(' userDefinedTypeName (',' userDefinedTypeName)* ')' )? ;\n\n"
     "modifierList\n  : ( modifierInvocation | stateMutability | ExternalKeyword\n"
     "    | VirtualKeyword | overrideSpecifier",
     "modifierList: virtual/override")

# immutable / override on state variables (0.6).
sub1(r"    \( PublicKeyword \| InternalKeyword \| PrivateKeyword \| ConstantKeyword \)\*",
     "    ( PublicKeyword | InternalKeyword | PrivateKeyword | ConstantKeyword\n"
     "    | ImmutableKeyword | overrideSpecifier )*",
     "stateVariableDeclaration: immutable/override")

# mapping value may itself be a mapping, and keys may be user-defined types.
sub1(r"mapping\n  : 'mapping' '\(' elementaryTypeName '=>' typeName '\)' ;",
     "mapping\n  : 'mapping' '(' ( elementaryTypeName | userDefinedTypeName ) '=>' typeName ')' ;",
     "mapping: user-defined key types")

# ---------------------------------------------------------------- statements
sub1(r"statement\n  : ifStatement",
     "statement\n  : uncheckedBlock\n  | tryStatement\n  | revertStatement\n  | ifStatement",
     "statement: unchecked/try/revert")

sub1(r"expressionStatement\n  : expression ';' ;",
     "uncheckedBlock\n  : UncheckedKeyword block ;\n\n"
     "tryStatement\n  : TryKeyword expression returnParameters? block catchClause+ ;\n\n"
     "catchClause\n  : CatchKeyword ( identifier? parameterList )? block ;\n\n"
     "revertStatement\n  : RevertKeyword userDefinedTypeName '(' functionCallArguments ')' ';' ;\n\n"
     "expressionStatement\n  : expression ';' ;",
     "unchecked/try/catch/revert rules")

# Call options: addr.call{value: v}(data), f{gas: g}(args). Added in 0.6, and by
# far the most common construct the original grammar rejected in modern code.
sub1(r"  \| expression '\(' functionCallArguments '\)'\n",
     "  | expression '{' nameValueList '}' ( '(' functionCallArguments ')' )?\n"
     "  | expression '(' functionCallArguments ')'\n",
     "expression: call options {value:,gas:}")

# modifier foo() virtual override { ... }
sub1(r"modifierDefinition\n  : 'modifier' identifier parameterList\? block ;",
     "modifierDefinition\n  : 'modifier' identifier parameterList?"
     " ( VirtualKeyword | overrideSpecifier )* block ;",
     "modifierDefinition: virtual/override")

# payable(addr) cast (0.6); type(X).max (0.6.8) already covered by TypeKeyword.
sub1(r"primaryExpression\n  : BooleanLiteral",
     "primaryExpression\n  : PayableKeyword\n  | BooleanLiteral",
     "primaryExpression: payable() cast")

# `pragma solidity ^0.8;` — VersionLiteral demanded all three components, so any
# two-component pragma failed and every declaration after it cascaded. Fixed in
# the parser, not the lexer: widening VersionLiteral to [0-9]+.[0-9]+ makes it
# outrank DecimalNumber, and ordinary literals like 0.03 start lexing as versions.
sub1(r"versionConstraint\n  : versionOperator\? VersionLiteral ;",
     "versionConstraint\n  : versionOperator? ( VersionLiteral | DecimalNumber ) ;",
     "versionConstraint: two-component versions")

# gwei denomination (0.6.11)
sub1(r"  : 'wei' \| 'szabo' \| 'finney' \| 'ether'",
     "  : 'wei' | 'gwei' | 'szabo' | 'finney' | 'ether'",
     "NumberUnit: gwei")

# using A for B global;  (0.8.13)
sub1(r"usingForDeclaration\n  : 'using' identifier 'for' \('\*' \| typeName\) ';' ;",
     "usingForDeclaration\n"
     "  : 'using' ( identifier | '{' identifier (',' identifier)* '}' )\n"
     "    'for' ('*' | typeName) 'global'? ';' ;",
     "usingForDeclaration: global + brace form")

# Yul member access on Solidity variables: x.slot, x.offset, x.length. Common in
# 0.8 assembly blocks and the largest remaining source of parse errors.
sub1(r"assemblyCall\n  : \( 'return' \| 'address' \| 'byte' \| identifier \)",
     "assemblyMember\n  : identifier ( '.' identifier )* ;\n\n"
     "assemblyCall\n  : ( 'return' | 'address' | 'byte' | assemblyMember )",
     "assembly: dotted member access")
sub1(r"assemblyIdentifierOrList\n  : identifier \| '\(' assemblyIdentifierList '\)' ;",
     "assemblyIdentifierOrList\n  : assemblyMember | '(' assemblyIdentifierList ')' ;",
     "assemblyIdentifierOrList: dotted")
sub1(r"assemblyIdentifierList\n  : identifier \( ',' identifier \)\* ;",
     "assemblyIdentifierList\n  : assemblyMember ( ',' assemblyMember )* ;",
     "assemblyIdentifierList: dotted")

# ---------------------------------------------------------------- tokens
# 'try' and 'catch' are currently swallowed by ReservedKeyword; give them real
# tokens and drop them from that list.
sub1(r"ReservedKeyword\n  : 'abstract'\n  \| 'after'\n  \| 'case'\n  \| 'catch'\n",
     "ReservedKeyword\n  : 'after'\n  | 'case'\n",
     "ReservedKeyword: release abstract/catch")
sub1(r"  \| 'switch'\n  \| 'try'\n  \| 'typeof' ;",
     "  | 'switch'\n  | 'typeof' ;",
     "ReservedKeyword: release try")

sub1(r"AnonymousKeyword : 'anonymous' ;",
     "AbstractKeyword : 'abstract' ;\n"
     "AnonymousKeyword : 'anonymous' ;\n"
     "CatchKeyword : 'catch' ;\n"
     "ErrorKeyword : 'error' ;\n"
     "FallbackKeyword : 'fallback' ;\n"
     "ImmutableKeyword : 'immutable' ;\n"
     "OverrideKeyword : 'override' ;\n"
     "ReceiveKeyword : 'receive' ;\n"
     "RevertKeyword : 'revert' ;\n"
     "TryKeyword : 'try' ;\n"
     "UncheckedKeyword : 'unchecked' ;\n"
     "VirtualKeyword : 'virtual' ;",
     "new keyword tokens")

# Every one of those words is legal as an ordinary identifier in older contracts
# (`error` and `revert` especially), so they must remain usable as names.
sub1(r"identifier\n  : \('from' \| 'calldata' \| Identifier\) ;",
     "identifier\n  : ('from' | 'calldata' | AbstractKeyword | CatchKeyword | ErrorKeyword\n"
     "    | FallbackKeyword | ImmutableKeyword | OverrideKeyword | ReceiveKeyword\n"
     "    | RevertKeyword | TryKeyword | UncheckedKeyword | VirtualKeyword\n"
     "    | Identifier) ;",
     "identifier: keywords usable as names")

open(sys.argv[1], "w").write(src)
print("\npatched %s" % sys.argv[1])
