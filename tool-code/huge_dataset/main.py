import sys
from antlr4 import *
from SolidityLexer import SolidityLexer
from SolidityParser import SolidityParser
from SolidityListener import SolidityListener
from lxml import etree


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
        self.gas_patterns = {
            "non_payable_constructor": "//ConstructorDefinitionContext[not(.//ModifierInvocationContext[text()='payable'])]",
            "inefficient_memory_usage": "//FunctionDefinitionContext[not(contains(text(), 'internal')) and not(contains(text(), 'private'))]/ParameterListContext/ParameterContext[contains(./StorageLocationContext, 'memory') and (contains(./TypeNameContext, 'string') or contains(./TypeNameContext, 'bytes') or contains(./TypeNameContext, 'array'))]",
        }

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
        estimate_gas(solidity_code)

        self.detect_gas_patterns(xml_tree)
        self.analyze_storage_slots(xml_tree)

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

                    if pattern_name == "non_payable_constructor":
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
            else:
                print(f"No matches found for pattern: {pattern_name}")
            print()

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
        print('Checking pattern: Inefficient storage slot usage...')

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
