from main5 import GaSaver, XMLGenerator
from antlr4 import *
from SolidityLexer import SolidityLexer
from SolidityParser import SolidityParser
from lxml import etree

solidity_code = """
pragma solidity ^0.8.0;
contract Test {
    uint256 x;
    function refund() public {
        x = 0;
        delete x;
    }
}
"""

input_stream = InputStream(solidity_code)
lexer = SolidityLexer(input_stream)
stream = CommonTokenStream(lexer)
parser = SolidityParser(stream)
tree = parser.sourceUnit()
xml_generator = XMLGenerator()
walker = ParseTreeWalker()
walker.walk(xml_generator, tree)
xml_tree = xml_generator.root

xpath_query = "//ExpressionContext[(contains(text(), '=0') and not(contains(text(), '==')) and not(contains(text(), '!=')) and not(contains(text(), '<=')) and not(contains(text(), '>='))) or starts-with(text(), 'delete')]"

matches = xml_tree.xpath(xpath_query)
for match in matches:
    print(match.text)
