import sys
from antlr4 import *
from SolidityLexer import SolidityLexer
from SolidityParser import SolidityParser
from SolidityListener import SolidityListener
from lxml import etree


# from gasestimate import estimate_gas

class XMLGenerator(SolidityListener):
    def __init__(self):
        self.root = etree.Element("sourceUnit")
        self.current_element = self.root

    def enterEveryRule(self, ctx):
        new_element = etree.SubElement(self.current_element, ctx.__class__.__name__)
        new_element.text = ctx.getText()
        new_element.sourceline = ctx.start.line
        self.current_element = new_element

    def exitEveryRule(self, ctx):
        self.current_element = self.current_element.getparent()


class GaSaver:
    def __init__(self):
        self.gas_patterns = {
            "unnecessary_initialization": "//StateVariableDeclarationContext[TypeNameContext/ElementaryTypeNameContext[text()='uint256' or text()='bool' or text()='address']][contains(ExpressionContext/PrimaryExpressionContext/NumberLiteralContext, '0') or contains(ExpressionContext/PrimaryExpressionContext, 'false')]",
            "non_payable_constructor": "//ConstructorDefinitionContext[not(.//ModifierInvocationContext[text()='payable'])]",
            "inefficient_memory_usage": "//FunctionDefinitionContext[not(contains(text(), 'internal')) and not(contains(text(), 'private'))]/ParameterListContext/ParameterContext[contains(./StorageLocationContext, 'memory') and (contains(./TypeNameContext, 'string') or contains(./TypeNameContext, 'bytes') or contains(./TypeNameContext, 'array'))]",
            "revert_strings": "//FunctionCallContext[PrimaryExpressionContext/IdentifierContext[text()='require' or text()='revert'] and contains(FunctionCallArgumentsContext, '\"')]",
            "inefficient_min_max": "//FunctionDefinitionContext[contains(.//AssignmentContext/ExpressionContext/ConditionalExpressionContext, '>') or contains(.//AssignmentContext/ExpressionContext/ConditionalExpressionContext, '<')]",
        }

    def check_solidity_version(self, xml_tree, solidity_code):
        """Check if the solidity version supports custom errors (>= 0.8.4)"""
        # Extract pragma directive
        pragma_directives = xml_tree.xpath("//PragmaDirectiveContext")
        supports_custom_errors = False

        for pragma in pragma_directives:
            pragma_text = pragma.text if pragma.text else ""
            # Check for solidity version specification
            if "solidity" in pragma_text:
                # Extract version number
                import re
                version_match = re.search(r'(\d+\.\d+\.\d+)', pragma_text)
                if version_match:
                    version = version_match.group(1)
                    major, minor, patch = map(int, version.split('.'))
                    # Custom errors were introduced in Solidity 0.8.4
                    if major > 0 or (major == 0 and minor >= 8 and patch >= 4):
                        supports_custom_errors = True
                        print(f"Solidity version {version} supports custom errors")
                    else:
                        print(f"Solidity version {version} does not support custom errors (requires >=0.8.4)")

        return supports_custom_errors

    def analyze_file(self, file_path):
        print('Analyzing...')
        with open(file_path, 'r') as file:
            solidity_code = file.read()

        input_stream = InputStream(solidity_code)
        lexer = SolidityLexer(input_stream)
        stream = CommonTokenStream(lexer)
        parser = SolidityParser(stream)
        tree = parser.sourceUnit()
        xml_generator = XMLGenerator()
        walker = ParseTreeWalker()
        walker.walk(xml_generator, tree)
        xml_tree = xml_generator.root
        self.detect_gas_patterns(xml_tree)
        self.analyze_storage_slots(xml_tree)
        self.check_solidity_version(xml_tree, solidity_code)
        # estimate_gas(solidity_code)

    def detect_gas_patterns(self, xml_tree):
        print('Detecting patterns...')
        for pattern_name, xpath_query in self.gas_patterns.items():
            print(f"Checking pattern: {pattern_name}")
            # print(f"XPath query: {xpath_query}")
            matches = xml_tree.xpath(xpath_query)
            print(f"Number of matches: {len(matches)}")
            if matches:
                print(f"Gas-expensive pattern detected: {pattern_name}")
                for match in matches:
                    contract_name_elements = match.xpath("ancestor::ContractDefinitionContext/IdentifierContext")
                    contract_name = contract_name_elements[0].text if contract_name_elements else "Unknown Contract"

                    # Try to find function name
                    function_name_elements = match.xpath("ancestor::FunctionDefinitionContext/IdentifierContext")
                    function_name = function_name_elements[0].text if function_name_elements else "Unknown Function"

                    print(f" Found in contract: {contract_name}, function: {function_name}")
                    print(f" Line: {match.sourceline}")

                    if pattern_name == "unnecessary_initialization":
                        var_type = match.find(".//ElementaryTypeNameContext").text
                        var_name = match.find(".//IdentifierContext").text
                        print(f" Unnecessary initialization of {var_type} {var_name} to default value")
                    elif pattern_name == "non_payable_constructor":
                        print(f" Non-payable constructor detected")
                        print(f" Recommendation: Make constructor payable to save ~200 gas on deployment")
                        print(f" Simply add the 'payable' modifier: constructor() payable {{ ... }}")
                    elif pattern_name == "inefficient_memory_usage":
                        param_type = match.find(".//TypeNameContext").text
                        param_name = match.find(".//IdentifierContext").text
                        print(
                            f" Inefficient memory usage: Parameter '{param_name}' of type '{param_type}' uses 'memory'")
                        print(
                            f" Recommendation: Use 'calldata' instead of 'memory' for external/public read-only function parameters")
                        print(f" Potential savings: ~320 gas per 1KB of data by avoiding unnecessary memory copying")
                        print(
                            f" Change: function example({param_type} memory {param_name}) to function example({param_type} calldata {param_name})")
                    elif pattern_name == "inefficient_min_max":
                        # Analyze the ternary expression to determine if it's a min or max operation
                        expression_text = match.text if match.text else ""

                        # Check if this is truly a min/max operation (not all conditionals are min/max)
                        is_min_max = self.is_min_max_operation(expression_text)

                        if is_min_max:
                            # Determine if it's a min or max operation
                            operation_type = "max" if ">" in expression_text else "min"

                            # Extract operands if possible
                            left_expr = match.find(".//ExpressionContext[1]/PrimaryExpressionContext/IdentifierContext")
                            right_expr = match.find(
                                ".//ExpressionContext[2]/PrimaryExpressionContext/IdentifierContext")

                            left_var = left_expr.text if left_expr is not None else "x"
                            right_var = right_expr.text if right_expr is not None else "y"

                            print(f" Inefficient {operation_type} operation using ternary operator: {expression_text}")
                            print(f" Recommendation: Use assembly for gas-efficient {operation_type} operations")
                            print(f" Potential savings: ~13 gas per operation")

                            # Provide the appropriate assembly optimization
                            if operation_type == "max":
                                print(f" Example implementation:")
                                print(
                                    f"   function {operation_type}(uint256 {left_var}, uint256 {right_var}) public pure returns (uint256 z) {{")
                                print(f"       /// @solidity memory-safe-assembly")
                                print(f"       assembly {{")
                                print(
                                    f"           z := xor({left_var}, mul(xor({left_var}, {right_var}), gt({right_var}, {left_var})))")
                                print(f"       }}")
                                print(f"   }}")
                            else:  # min operation
                                print(f" Example implementation:")
                                print(
                                    f"   function {operation_type}(uint256 {left_var}, uint256 {right_var}) public pure returns (uint256 z) {{")
                                print(f"       /// @solidity memory-safe-assembly")
                                print(f"       assembly {{")
                                print(
                                    f"           z := xor({left_var}, mul(xor({left_var}, {right_var}), gt({left_var}, {right_var})))")
                                print(f"       }}")
                                print(f"   }}")
                    elif pattern_name == "revert_strings":
                        args = match.find(".//FunctionCallArgumentsContext")
                        revert_msg = "Unknown message"
                        if args is not None and '"' in args.text:
                            import re
                            msg_match = re.search(r'"([^"]*)"', args.text)
                            if msg_match:
                                revert_msg = msg_match.group(1)

                        # Check if it's a require or revert
                        function_type = match.find(".//PrimaryExpressionContext/IdentifierContext").text

                        print(
                            f" Inefficient error handling: Using {function_type}() with string message '{revert_msg}'")
                        print(f" Recommendation: Use custom errors instead of revert strings to save 200-250 gas")

                        # Generate proposed custom error name from the message
                        error_name = ''.join(word.capitalize() for word in revert_msg.split())
                        if not error_name:
                            error_name = "CustomError"

                        print(f" Example implementation:")
                        print(f"   // Define at contract or file level:")
                        print(f"   error {error_name}();")
                        print(f"   // Replace in function:")
                        if function_type == "require":
                            print(
                                f"   if (!condition) revert {error_name}();  // Replace require(condition, \"{revert_msg}\");")
                        else:
                            print(f"   revert {error_name}();  // Replace revert(\"{revert_msg}\");")
            else:
                print(f"No matches found for pattern: {pattern_name}")
            print()

    def is_min_max_operation(self, expression_text):
        """Determine if the conditional expression is likely a min/max operation"""
        if not expression_text:
            return False

        # Check for common min/max patterns
        import re

        # Pattern like: x > y ? x : y (max) or x < y ? x : y (min)
        max_pattern = re.search(r'(\w+)\s*>\s*(\w+)\s*\?\s*\1\s*:\s*\2', expression_text)
        min_pattern = re.search(r'(\w+)\s*<\s*(\w+)\s*\?\s*\1\s*:\s*\2', expression_text)

        # Pattern like: x > y ? y : x (min) or x < y ? y : x (max)
        alt_min_pattern = re.search(r'(\w+)\s*>\s*(\w+)\s*\?\s*\2\s*:\s*\1', expression_text)
        alt_max_pattern = re.search(r'(\w+)\s*<\s*(\w+)\s*\?\s*\2\s*:\s*\1', expression_text)

        return bool(max_pattern or min_pattern or alt_min_pattern or alt_max_pattern)
    def get_variable_size(self, type_text):
        """Determine the size in bytes of a Solidity type."""
        if type_text.startswith("uint") or type_text.startswith("int"):
            try:
                bits = int(type_text[4:]) if type_text.startswith("uint") else int(type_text[3:])
                return bits // 8
            except ValueError:
                return 32  # Default uint/int size (uint256/int256)
        elif type_text == "bool":
            return 1
        elif type_text == "address":
            return 20
        elif type_text.startswith("bytes") and len(type_text) > 5:
            try:
                size = int(type_text[5:])
                return size
            except ValueError:
                return 32
        elif type_text == "string" or type_text == "bytes":
            return 32  # Dynamic types use a full slot for their pointer
        else:
            return 32  # Default to full slot for unknown or complex types

    def analyze_storage_slots(self, xml_tree):
        print('Analyzing storage slot usage...')

        # Get all contracts
        contracts = xml_tree.xpath("//ContractDefinitionContext")

        for contract in contracts:
            contract_name = contract.find(".//IdentifierContext").text
            print(f"Analyzing storage for contract: {contract_name}")

            # Get all state variable declarations
            state_vars = contract.xpath(".//StateVariableDeclarationContext")

            if not state_vars:
                print(f" No state variables found in contract {contract_name}")
                continue

            # Track variables and their sizes
            variables = []
            for var in state_vars:
                var_name = var.find(".//IdentifierContext").text
                type_node = var.find(".//ElementaryTypeNameContext")

                if type_node is not None:
                    type_text = type_node.text
                    size = self.get_variable_size(type_text)
                    variables.append({
                        "name": var_name,
                        "type": type_text,
                        "size": size,
                        "line": var.sourceline
                    })

            # Analyze for inefficient packing
            self.detect_inefficient_packing(contract_name, variables)

    def detect_inefficient_packing(self, contract_name, variables):
        """Detect inefficient variable packing in storage slots."""
        if not variables:
            return

        # Simulate current slot usage
        current_slots = []
        current_slot = {"used": 0, "vars": []}

        for var in variables:
            size = var["size"]

            # If variable is larger than what's left in the current slot, move to a new slot
            if size > 32 - current_slot["used"]:
                if current_slot["used"] > 0:
                    current_slots.append(current_slot)
                current_slot = {"used": size, "vars": [var]}
            else:
                current_slot["used"] += size
                current_slot["vars"].append(var)

        # Add the last slot
        if current_slot["used"] > 0:
            current_slots.append(current_slot)

        # Check for inefficient packing
        inefficient = False
        wasted_space = 0
        problematic_vars = []

        for i, slot in enumerate(current_slots):
            # Check if slot has wasted space
            if slot["used"] < 32 and i < len(current_slots) - 1:
                wasted_space += (32 - slot["used"])

                # Find variables that could potentially fit in this wasted space
                for future_slot in current_slots[i + 1:]:
                    for future_var in future_slot["vars"]:
                        if future_var["size"] <= (32 - slot["used"]):
                            problematic_vars.append(future_var)

        if wasted_space > 0 and problematic_vars:
            inefficient = True

        if inefficient:
            print(f"Gas-expensive pattern detected: inefficient_storage_packing")
            print(f" Found in contract: {contract_name}")
            print(f" Wasted storage space: {wasted_space} bytes (potential for saving {wasted_space // 16} slots)")
            print(f" Recommendation: Reorder variables to optimize storage packing")

            # Group variables by size categories
            print(f" Suggested ordering strategy:")
            print(f"  1. Place uint256, int256, and other 32-byte variables first")
            print(f"  2. Group smaller variables together to fit within 32-byte slots:")

            # List problematic variables
            print(f" Variables to consider reordering:")
            for var in problematic_vars:
                print(f"  - {var['type']} {var['name']} (size: {var['size']} bytes) on line {var['line']}")

            # Give specific recommendations if possible
            if len(problematic_vars) > 1:
                print(f" Example optimization: Group these variables together in adjacent declarations")


def main():
    if len(sys.argv) < 2:
        print("Usage: python main.py <file_path>")
        sys.exit(1)
    file_path = sys.argv[1]
    gas_saver = GaSaver()
    gas_saver.analyze_file(file_path)


if __name__ == "__main__":
    main()
