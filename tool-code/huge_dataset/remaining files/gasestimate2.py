import argparse
from web3 import Web3
from solcx import compile_source, install_solc, set_solc_version


# Function to read Solidity source code from a file
def read_contract(file_path):
    with open(file_path, 'r') as file:
        return file.read()


# Set up argument parsing
parser = argparse.ArgumentParser(description='Estimate gas for Solidity contract deployment.')
parser.add_argument('file_path', type=str, help='Path to the Solidity contract file.')
args = parser.parse_args()

# Install and set the Solidity compiler version
install_solc('0.8.0')
set_solc_version('0.8.0')


# Read the Solidity source code from the provided file path

solidity_source_code = read_contract(args.file_path)

# Compile the Solidity contract
compiled_sol = compile_source(
    solidity_source_code,
    output_values=['abi', 'bin'],
    solc_version='0.8.0'
)

# Extract the contract interface
contract_id, contract_interface = compiled_sol.popitem()
abi = contract_interface['abi']
bytecode = contract_interface['bin']

# Connect to Ethereum node (replace with your actual Alchemy URL)
alchemy_url = 'https://eth-sepolia.g.alchemy.com/v2/2Tg5UcVkYloM4nK8U2ntksFXUsir8b5q'
w3 = Web3(Web3.HTTPProvider(alchemy_url))

# Check connection
if not w3.isConnected():
    raise Exception("Failed to connect to Ethereum node")

# Use a dummy address for gas estimation
dummy_address = '0x742d35Cc6634C0532925a3b844Bc454e4438f44e'

# Prepare contract deployment data
constructor_arguments = ["MyToken", "MTK", 18, 1000000 * 10 ** 18]  # Example arguments
contract = w3.eth.contract(abi=abi, bytecode=bytecode)
contract_data = contract.constructor(*constructor_arguments).data_in_transaction

# Estimate gas for contract deployment
try:
    estimated_gas = w3.eth.estimate_gas({
        'from': dummy_address,
        'data': contract_data
    })
    print(f"Estimated gas for contract deployment: {estimated_gas}")
except Exception as e:
    print(f"Error estimating gas for deployment: {e}")

# from web3 import Web3
# from solcx import compile_source, install_solc, set_solc_version
#
# # Install Solidity 0.8.0 (if not already installed)
# install_solc('0.8.0')
#
# # Set the Solidity version to use
# set_solc_version('0.8.0')
#
# # Compile the Solidity contract
# compiled_sol = compile_source(
#     '''
#     pragma solidity ^0.8.0;
#
#     contract SimpleToken {
#         string public name;
#         string public symbol;
#         uint8 public decimals;
#         uint256 public totalSupply;
#         mapping(address => uint256) public balanceOf;
#
#         event Transfer(address indexed from, address indexed to, uint256 value);
#
#         constructor(string memory _name, string memory _symbol, uint8 _decimals, uint256 _totalSupply) {
#             name = _name;
#             symbol = _symbol;
#             decimals = _decimals;
#             totalSupply = _totalSupply;
#             balanceOf[msg.sender] = _totalSupply;
#         }
#
#         function transfer(address _to, uint256 _value) public returns (bool success) {
#             require(balanceOf[msg.sender] >= _value, "Insufficient balance");
#             balanceOf[msg.sender] -= _value;
#             balanceOf[_to] += _value;
#             emit Transfer(msg.sender, _to, _value);
#             return true;
#         }
#     }
#     ''',
#     output_values=['abi', 'bin'],
#     solc_version='0.8.0'
# )
#
# # Extract the contract interface
# contract_id, contract_interface = compiled_sol.popitem()
# abi = contract_interface['abi']
# bytecode = contract_interface['bin']
#
# # Connect to Alchemy (replace YOUR_ALCHEMY_URL with your actual Alchemy Sepolia URL)
# w3 = Web3(Web3.HTTPProvider('https://eth-sepolia.g.alchemy.com/v2/2Tg5UcVkYloM4nK8U2ntksFXUsir8b5q'))
#
#
# # Check connection
# if not w3.isConnected():
#     raise Exception("Failed to connect to Alchemy")
#
# # Use a dummy address for gas estimation
# dummy_address = '0x742d35Cc6634C0532925a3b844Bc454e4438f44e'
#
# # Prepare contract deployment data
# constructor_arguments = ["MyToken", "MTK", 18, 1000000 * 10**18]  # Example arguments
# contract = w3.eth.contract(abi=abi, bytecode=bytecode)
# contract_data = contract.constructor(*constructor_arguments).data_in_transaction
#
# # Estimate gas for contract deployment
# try:
#     estimated_gas = w3.eth.estimate_gas({
#         'from': dummy_address,
#         'data': contract_data
#     })
#     print(f"Estimated gas for contract deployment: {estimated_gas}")
# except Exception as e:
#     print(f"Error estimating gas for deployment: {e}")
