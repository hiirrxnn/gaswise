import csv
import os
import sys
from antlr4 import *
from SolidityLexer import SolidityLexer
from SolidityParser import SolidityParser
from SolidityListener import SolidityListener
from lxml import etree
import re

from gasestimate import estimate_gas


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
        self.estimated_gas = 0
        self.gas_savings = 0
        self.pattern_occurrences = {}
        self.report_data = []
        self.gas_patterns = {
            "non_payable_constructor": "//ConstructorDefinitionContext[not(.//ModifierInvocationContext[text()='payable'])]",
            "inefficient_memory_usage": "//FunctionDefinitionContext[not(contains(text(), 'internal')) and not(contains(text(), 'private'))]/ParameterListContext/ParameterContext[contains(./StorageLocationContext, 'memory') and (contains(./TypeNameContext, 'string') or contains(./TypeNameContext, 'bytes') or contains(./TypeNameContext, 'array'))]",
            "post_increment": "//ExpressionContext[contains(text(), '++') and not(starts-with(text(), '++'))]",
            "potential_bitshift_optimization": "//ExpressionContext[contains(text(), '*') or contains(text(), '/')]",
            "count_up_loop": "//WhileStatementContext[.//ExpressionContext[contains(text(), '<')] and (.//ExpressionContext[contains(text(), '++')] or .//ExpressionContext[contains(text(), '+=1')])]",
            "count_up_for_loop": "//ForStatementContext[contains(.//ExpressionContext, '++') and contains(.//ExpressionContext, '<')]",
        }

        self.gsave = {
            "non_payable_constructor": 200,
            "inefficient_memory_usage": 320,
            "post_increment": 17,
            "potential_bitshift_optimization": 2,
            "count_up_loop": 15000,
            "count_up_for_loop": 15000,
            "inefficient_storage_slots": 20000
        }

    def analyze_file(self, file_path, output_csv='gas_optimization_report.csv'):
        print('Analyzing file:', file_path)

        self.pattern_occurrences = {pattern: 0 for pattern in self.gas_patterns.keys()}
        self.gas_savings = 0

        with open(file_path, 'rb') as file:
            binary_data = file.read()
            # Try to decode with different encodings or handle binary data
            try:
                solidity_code = binary_data.decode('utf-8', errors='replace')
            except UnicodeDecodeError:
                solidity_code = binary_data.decode('latin-1', errors='replace')

        # with open(file_path, 'r') as file:
        #     solidity_code = file.read()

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
        self.estimated_gas = estimate_gas(solidity_code)
        estimated_gas_after = self.estimated_gas - self.gas_savings
        print(f"Estimated gas for contract deployment: {self.estimated_gas}")
        print(f"Potential gas savings: {self.gas_savings}")
        print(f"Estimated gas cost after optimization: {self.estimated_gas - self.gas_savings}")

        file_name = os.path.basename(file_path)

        # Create a result dictionary for this file
        result = {
            'file_name': file_name,
            'estimated_gas': self.estimated_gas,
            'gas_savings': self.gas_savings,
            'estimated_gas_after_optimization': estimated_gas_after
        }

        # Add pattern occurrences to the result
        for pattern, count in self.pattern_occurrences.items():
            result[f'{pattern}_count'] = count
            result[f'{pattern}_savings'] = count * self.gsave.get(pattern, 0)

        # Add to report data
        self.report_data.append(result)

        self.append_to_csv_report(result, output_csv)

        return result

    def append_to_csv_report(self, result, output_file='gas_optimization_report.csv'):
        """Append a single file's analysis results to the CSV report"""
        # Create a list of all possible pattern keys for this file
        pattern_keys = [key for key in result.keys() if key not in
                        ['file_name', 'estimated_gas', 'gas_savings', 'estimated_gas_after_optimization']]

        # Define base fieldnames
        base_fieldnames = ['file_name', 'estimated_gas', 'gas_savings', 'estimated_gas_after_optimization']

        # Check if the file exists
        file_exists = os.path.isfile(output_file)

        if file_exists:
            # If file exists, read the existing headers to ensure consistency
            with open(output_file, 'r', newline='') as csvfile:
                reader = csv.reader(csvfile)
                existing_fieldnames = next(reader)  # Get the header row

                # Add any new pattern keys that might not be in the existing file
                for key in pattern_keys:
                    if key not in existing_fieldnames:
                        existing_fieldnames.append(key)

                fieldnames = existing_fieldnames
        else:
            # For new file, use the base fieldnames plus all pattern keys
            fieldnames = base_fieldnames + sorted(pattern_keys)

        # Open file in append mode if it exists, or write mode if it doesn't
        mode = 'a' if file_exists else 'w'
        with open(output_file, mode, newline='') as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)

            # Write header only if we're creating a new file
            if not file_exists:
                writer.writeheader()

            # Fill in any missing pattern keys with zeros before writing
            for key in fieldnames:
                if key not in result:
                    result[key] = 0

            writer.writerow(result)

        print(f"Results for {result['file_name']} appended to {output_file}")
        return output_file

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
            # print(matches)
            print(f"Number of matches: {len(matches)}")
            self.pattern_occurrences[pattern_name] = len(matches)
            self.gas_savings += len(matches) * self.gsave[pattern_name]

            if matches:
                for match in matches:
                    # For power-of-2 operations, we need special handling
                    if pattern_name == "potential_bitshift_optimization":
                        self.handle_bitshift_optimization(match)
                    elif pattern_name == "post_increment":
                        self.handle_post_increment(match)
                    elif pattern_name == "count_up_loop":
                        self.handle_count_up_loop(match)
                    elif pattern_name == "count_up_for_loop":
                        self.handle_count_up_for_loop(match)
                    else:
                        self.handle_standard_pattern(pattern_name, match)
            else:
                print(f"No matches found for pattern: {pattern_name}")

    def handle_count_up_loop(self, match):
        expr_text = match.text
        contract_name, function_name = self.get_context_names(match)

        # Check if this is a loop that counts up from zero or similar
        condition = match.find(".//ExpressionContext")
        condition_text = condition.text if condition else ""

        initialization = match.xpath("ancestor::StatementContext//ExpressionContext[contains(text(), '=')]")
        initialization_text = initialization[0].text if initialization else ""

        print(f"\nGas-expensive pattern detected: count_up_loop")
        print(f" Found in contract: {contract_name}, function: {function_name}")
        print(f" Line: {match.sourceline}")
        print(f" Counting up loop detected: {expr_text}")
        print(f" Initialization: {initialization_text}")
        print(f" Condition: {condition_text}")
        print(f" Recommendation: Count down to zero instead of up from zero")
        print(f" Reasoning: When a storage variable is cleared (set to zero), the EVM gives a gas refund.")
        print(f" This can save up to 15,000 gas when the final state is zero.")

        # Extract variable name if possible
        var_name = re.search(r'([a-zA-Z_][a-zA-Z0-9_]*)\s*<', condition_text)
        counter_var = var_name.group(1) if var_name else "i"

        print(f" Suggested change:")
        print(f"   Instead of: {counter_var} = 0; {counter_var} < length; {counter_var}++")
        print(f"   Use: {counter_var} = length; {counter_var} > 0; {counter_var}--")
        print(f"   And access elements with {counter_var}-1 or decrement before access")
        print(f" Potential savings: ~15,000 gas if {counter_var} is a storage variable")

    def handle_count_up_for_loop(self, match):
        expr_text = match.text
        contract_name, function_name = self.get_context_names(match)

        print(f"\nGas-expensive pattern detected: count_up_for_loop")
        print(f" Found in contract: {contract_name}, function: {function_name}")
        print(f" Line: {match.sourceline}")
        print(f" Counting up for-loop detected: {expr_text}")
        print(f" Recommendation: Count down to zero instead of up from zero")
        print(f" Reasoning: When a storage variable is cleared (set to zero), the EVM gives a gas refund.")
        print(f" This can save up to 15,000 gas when the final state is zero.")

        # Try to extract the for loop parts
        try:
            parts = re.search(r'for\s*\(\s*([^;]+);\s*([^;]+);\s*([^)]+)\)', expr_text)
            init = parts.group(1) if parts else "i = 0"
            condition = parts.group(2) if parts else "i < length"
            increment = parts.group(3) if parts else "i++"

            # Extract variable name if possible
            var_name = re.search(r'([a-zA-Z_][a-zA-Z0-9_]*)\s*=', init)
            counter_var = var_name.group(1) if var_name else "i"

            # Extract length or limit
            length_match = re.search(r'<\s*([a-zA-Z_][a-zA-Z0-9_\.]*)', condition)
            length_var = length_match.group(1) if length_match else "length"

            print(f" Suggested change:")
            print(f"   Instead of: for ({init}; {condition}; {increment})")
            print(f"   Use: for ({counter_var} = {length_var}; {counter_var} > 0; {counter_var}--)")
            print(f"   And access elements with {counter_var}-1 or decrement before access")
            print(f" Potential savings: ~15,000 gas if {counter_var} is a storage variable")
        except Exception as e:
            # Fallback for when regex parsing fails
            print(f" Suggested change: Convert to a counting-down loop")
            print(f" Example: for (uint i = length; i > 0; i--) {{ /* access array at i-1 */ }}")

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
                        print(f" Potential savings: ~3 gas per operation")
                    else:
                        print(f" Change: {expr_text} to {left} >> {shift_amount}")
                        print(f" Potential savings: ~3 gas per operation")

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
            self.pattern_occurrences['inefficient_storage_slots'] = wasted_space // 32
            print(f"\nGas-expensive pattern detected: inefficient_storage_packing")
            print(f" Found in contract: {contract_name}")
            print(f" Wasted storage space: {wasted_space} bytes (potential for saving {wasted_space // 32} slots)")
            self.gas_savings += (wasted_space // 32) * 20000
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


def generate_csv_report(self, output_file='gas_optimization_report.csv'):
    """Generate a CSV report with all the analysis results"""
    if not self.report_data:
        print("No data to generate report from. Run analysis first.")
        return

    # Process each file's results individually
    for result in self.report_data:
        self.append_to_csv_report(result, output_file)

    print(f"CSV report completed: {output_file}")
    return output_file


def main(folder_path):
    analyzer = GaSaver()
    for root, _, files in os.walk(folder_path):
        for file in files:
            print('file', file)
            if file.endswith(".sol"):
                file_path = os.path.join(root, file)
                analyzer.analyze_file(file_path)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python script_name.py <folder_path>")
        sys.exit(1)

    folder_path = sys.argv[1]

    if not os.path.isdir(folder_path):
        print("Provided path is not a directory.")
        sys.exit(1)

    main(folder_path)
