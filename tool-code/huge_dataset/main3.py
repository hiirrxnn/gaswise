import sys
from antlr4 import *
from SolidityLexer import SolidityLexer
from SolidityParser import SolidityParser
from SolidityListener import SolidityListener
from lxml import etree
import re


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
            "non_payable_constructor": "//ConstructorDefinitionContext[not(.//ModifierInvocationContext[text()='payable'])]",
            "inefficient_memory_usage": "//FunctionDefinitionContext[not(contains(text(), 'internal')) and not(contains(text(), 'private'))]/ParameterListContext/ParameterContext[contains(./StorageLocationContext, 'memory') and (contains(./TypeNameContext, 'string') or contains(./TypeNameContext, 'bytes') or contains(./TypeNameContext, 'array'))]",
            # Pattern to catch any multiplication or division expressions
            "potential_bitshift_optimization": "//MultiplicativeExpressionContext",
            # Pattern for post-increment operations
            "post_increment": "//ExpressionContext[contains(text(), '++') and not(starts-with(text(), '++'))]",
            # Pattern for string errors (which could be replaced with custom errors)
            "require_with_strings": "//FunctionCallContext[.//IdentifierContext[text()='require']]"

        }

    def analyze_file(self, file_path):
        print('Analyzing file:', file_path)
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

        print('\n=== GAS OPTIMIZATION ANALYSIS ===\n')
        self.detect_gas_patterns(xml_tree)
        self.analyze_storage_slots(xml_tree)
        print('\n=== ANALYSIS COMPLETE ===\n')

    def is_power_of_two(self, n):
        """Check if a number is a power of 2"""
        try:
            n = int(n)
            return n > 0 and (n & (n - 1)) == 0
        except (ValueError, TypeError):
            return False

    def extract_number_from_expression(self, expr_text):
        """Extract a numeric literal from an expression"""
        # Try to find numeric literals using regex
        numbers = re.findall(r'\b\d+\b', expr_text)
        if numbers:
            for num in numbers:
                if self.is_power_of_two(num):
                    return int(num)
        return None

    def detect_gas_patterns(self, xml_tree):
        print('Detecting gas optimization patterns...')
        for pattern_name, xpath_query in self.gas_patterns.items():
            print(f"\nChecking pattern: {pattern_name}")
            matches = xml_tree.xpath(xpath_query)
            print(matches)
            print(f"Number of matches: {len(matches)}")

            if matches:
                for match in matches:
                    # For power-of-2 operations, we need special handling
                    if pattern_name == "potential_bitshift_optimization":
                        self.handle_bitshift_optimization(match)
                    elif pattern_name == "post_increment":
                        self.handle_post_increment(match)
                    elif pattern_name == "require_with_strings":
                        self.handle_require_with_strings(match)
                    else:
                        self.handle_standard_pattern(pattern_name, match)
            else:
                print(f"No matches found for pattern: {pattern_name}")

    def handle_bitshift_optimization(self, match):
        expr_text = match.text

        # Check if this is a multiplication or division operation
        if '*' in expr_text or '/' in expr_text:
            operator = '*' if '*' in expr_text else '/'
            parts = expr_text.split(operator)

            if len(parts) == 2:
                left, right = parts[0].strip(), parts[1].strip()

                # Try to extract power of 2 number from either side
                power_of_two = None
                variable = None

                if self.is_power_of_two(left):
                    power_of_two = int(left)
                    variable = right
                elif self.is_power_of_two(right):
                    power_of_two = int(right)
                    variable = left
                else:
                    # Try more complex extraction
                    power_of_two = self.extract_number_from_expression(expr_text)
                    if power_of_two:
                        variable = "x"  # Placeholder when we can't determine the variable name

                if power_of_two:
                    contract_name, function_name = self.get_context_names(match)
                    shift_amount = power_of_two.bit_length() - 1

                    print(f"\nGas-expensive pattern detected: inefficient_power_of_two_math")
                    print(f" Found in contract: {contract_name}, function: {function_name}")
                    print(f" Line: {match.sourceline}")
                    print(
                        f" Inefficient power of two {'multiplication' if operator == '*' else 'division'} detected: {expr_text}")
                    print(
                        f" Recommendation: Use bit shifting instead of {'multiplication' if operator == '*' else 'division'} for powers of 2")

                    if operator == '*':
                        if variable == left:  # If power of 2 is on the right
                            print(f" Change: {expr_text} to {variable} << {shift_amount}")
                        else:  # If power of 2 is on the left or we couldn't determine
                            print(f" Change: {expr_text} to {variable} << {shift_amount}")
                        print(f" Potential savings: ~5 gas per operation")
                    else:
                        print(f" Change: {expr_text} to {left} >> {shift_amount}")
                        print(f" Potential savings: ~20 gas per operation")

    def handle_post_increment(self, match):
        expr_text = match.text
        contract_name, function_name = self.get_context_names(match)

        print(f"\nGas-expensive pattern detected: post_increment")
        print(f" Found in contract: {contract_name}, function: {function_name}")
        print(f" Line: {match.sourceline}")
        print(f" Post-increment operation detected: {expr_text}")
        print(f" Recommendation: Use pre-increment instead of post-increment")

        # Extract variable name
        var_name = re.match(r'([a-zA-Z_][a-zA-Z0-9_]*)\+\+', expr_text)
        if var_name:
            print(f" Change: {var_name.group(1)}++ to ++{var_name.group(1)}")
        else:
            print(f" Change: i++ to ++i")
        print(f" Potential savings: ~5 gas per operation")

    def handle_unchecked_math(self, match):
        expr_text = match.text

        # Only consider arithmetic operations that are likely to be safe
        if '+' in expr_text or '-' in expr_text:
            # Check if this looks like a counter or index manipulation
            if re.search(r'[a-zA-Z_][a-zA-Z0-9_]*\s*[\+\-]=?\s*\d+', expr_text) or \
                    re.search(r'\d+\s*[\+\-]=?\s*[a-zA-Z_][a-zA-Z0-9_]*', expr_text):
                contract_name, function_name = self.get_context_names(match)

                print(f"\nGas-expensive pattern detected: unchecked_math")
                print(f" Found in contract: {contract_name}, function: {function_name}")
                print(f" Line: {match.sourceline}")
                print(f" Arithmetic operation that could be unchecked: {expr_text}")
                print(f" Recommendation: Use unchecked block for operations where overflow/underflow is impossible")
                print(f" Change: {expr_text} to unchecked {{ {expr_text} }}")
                print(f" Potential savings: ~40 gas per operation by skipping overflow/underflow checks")

    def handle_require_with_strings(self, match):
        expr_text = match.text
        contract_name, function_name = self.get_context_names(match)

        print(f"\nGas-expensive pattern detected: require_with_strings")
        print(f" Found in contract: {contract_name}, function: {function_name}")
        print(f" Line: {match.sourceline}")
        print(f" Require statement with string message detected: {expr_text}")
        print(f" Recommendation: Use custom errors instead of require with string messages")

        # Extract error message - this is a simplified approach
        error_msg_match = re.search(r'"([^"]*)"', expr_text)
        if error_msg_match:
            error_msg = error_msg_match.group(1)
            # Create a camelCase error name from the error message
            error_name = ''.join(word.capitalize() for word in error_msg.split())
            if not error_name[0].isupper() and error_name:  # Make sure first letter is uppercase
                error_name = error_name[0].upper() + error_name[1:]

            # Try to extract the condition
            condition_match = re.search(r'require\s*\(\s*([^,]+),', expr_text)
            condition = condition_match.group(1) if condition_match else "condition"

            print(f" Change: {expr_text} to:")
            print(f"   // Define at contract level:")
            print(f"   error {error_name}();")
            print(f"   // Replace require with:")
            print(f"   if (!({condition})) revert {error_name}();")
        else:
            print(f" Define a custom error and use it instead of require with string messages")

        print(f" Potential savings: ~2000 gas per error when it occurs")

    def handle_standard_pattern(self, pattern_name, match):
        contract_name, function_name = self.get_context_names(match)

        print(f"\nGas-expensive pattern detected: {pattern_name}")
        print(f" Found in contract: {contract_name}, function: {function_name}")
        print(f" Line: {match.sourceline}")

        if pattern_name == "non_payable_constructor":
            print(f" Non-payable constructor detected")
            print(f" Recommendation: Make constructor payable to save ~200 gas on deployment")
            print(f" Simply add the 'payable' modifier: constructor() payable {{ ... }}")
        elif pattern_name == "inefficient_memory_usage":
            param_type = match.find(".//TypeNameContext").text
            param_name = match.find(".//IdentifierContext").text
            print(f" Inefficient memory usage: Parameter '{param_name}' of type '{param_type}' uses 'memory'")
            print(
                f" Recommendation: Use 'calldata' instead of 'memory' for external/public read-only function parameters")
            print(f" Potential savings: ~320 gas per 1KB of data by avoiding unnecessary memory copying")
            print(
                f" Change: function example({param_type} memory {param_name}) to function example({param_type} calldata {param_name})")

    def get_context_names(self, element):
        """Extract contract and function names from the context"""
        contract_name_elements = element.xpath("ancestor::ContractDefinitionContext/IdentifierContext")
        contract_name = contract_name_elements[0].text if contract_name_elements else "Unknown Contract"

        function_name_elements = element.xpath("ancestor::FunctionDefinitionContext/IdentifierContext")
        function_name = function_name_elements[0].text if function_name_elements else "Unknown Function"

        return contract_name, function_name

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
        print('\nChecking pattern: Inefficient storage slot usage...')

        # Get all contracts
        contracts = xml_tree.xpath("//ContractDefinitionContext")

        for contract in contracts:
            contract_name = contract.find(".//IdentifierContext").text
            print(f"\nAnalyzing storage for contract: {contract_name}")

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
            print(f"\nGas-expensive pattern detected: inefficient_storage_packing")
            print(f" Found in contract: {contract_name}")
            print(f" Wasted storage space: {wasted_space} bytes (potential for saving {wasted_space // 32} slots)")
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
        print("Usage: python gas_saver.py <file_path>")
        sys.exit(1)
    file_path = sys.argv[1]
    gas_saver = GaSaver()
    gas_saver.analyze_file(file_path)


if __name__ == "__main__":
    main()
