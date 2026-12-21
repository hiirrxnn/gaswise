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
            "unnecessary_initialization": "//StateVariableDeclarationContext[TypeNameContext/ElementaryTypeNameContext[text()='uint256' or text()='bool' or text()='address']][contains(ExpressionContext/PrimaryExpressionContext/NumberLiteralContext, '0') or contains(ExpressionContext/PrimaryExpressionContext, 'false')]",
        }

    def analyze_file(self, file_path):
        print('Analyzing...')
        with open(file_path, 'r') as file:
            solidity_code = file.read()
        # estimate_gas(solidity_code)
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

    def detect_gas_patterns(self, xml_tree):
        print('Detecting patterns...')
        for pattern_name, xpath_query in self.gas_patterns.items():
            print(f"Checking pattern: {pattern_name}")
            print(f"XPath query: {xpath_query}")
            matches = xml_tree.xpath(xpath_query)
            print(f"Number of matches: {len(matches)}")
            if matches:
                print(f"Gas-expensive pattern detected: {pattern_name}")
                for match in matches:
                    contract_name = match.xpath("ancestor::ContractDefinitionContext/IdentifierContext")[0].text
                    print(f" Found in contract: {contract_name}")
                    print(f" Line: {match.sourceline}")
                    if pattern_name == "unnecessary_initialization":
                        var_type = match.find(".//ElementaryTypeNameContext").text
                        var_name = match.find(".//IdentifierContext").text
                        print(f" Unnecessary initialization of {var_type} {var_name} to default value")
            else:
                print(f"No matches found for pattern: {pattern_name}")
            print()

def main():
    if len(sys.argv) < 2:
        print("Usage: python gasaver.py <file_path>")
        sys.exit(1)
    file_path = sys.argv[1]
    gas_saver = GaSaver()
    gas_saver.analyze_file(file_path)

if __name__ == "__main__":
    main()