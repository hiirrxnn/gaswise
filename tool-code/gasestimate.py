import argparse
import re

from web3 import Web3
from solcx import compile_source, install_solc, set_solc_version


def read_contract(file_path):
    with open(file_path, 'r') as file:
        return file.read()


# parser = argparse.ArgumentParser(description='Estimate gas for Solidity contract deployment.')
# parser.add_argument('file_path', type=str, help='Path to the Solidity contract file.')
# args = parser.parse_args()

install_solc('0.4.11')
set_solc_version('0.4.11')


def generate_dummy_args(abi):
    """Generate dummy arguments based on the constructor ABI"""
    constructor = next((item for item in abi if item.get('type') == 'constructor'), None)

    if constructor is None or not constructor.get('inputs'):
        return []  # No constructor or no arguments needed

    dummy_args = []
    for input_param in constructor.get('inputs', []):
        param_type = input_param['type']
        print('param type', param_type)

        # Generate appropriate dummy values based on parameter type
        if 'string[]' in param_type:
            dummy_args.append(["Dummy String1", "Dummy String2"])
        if 'address[]' in param_type:
            dummy_args.append(
                ["0x1000000000000000000000000000000000000000", "0x2000000000000000000000000000000000000000"])
        elif 'string' in param_type:
            dummy_args.append("DummyString")
        elif 'address' in param_type:
            dummy_args.append("0x0000000000000000000000000000000000000000")
        elif 'bool' in param_type:
            dummy_args.append(False)
        elif 'uint' in param_type or 'int' in param_type:
            # For arrays, provide an empty array
            if '[' in param_type:
                dummy_args.append([])
            else:
                dummy_args.append(1)  # Default number for any uint/int type
        elif 'bytes' in param_type:
            if param_type == 'bytes':
                dummy_args.append(b'')
            elif '[' in param_type:
                dummy_args.append([])
            else:
                # For fixed-size bytes (bytes1, bytes32, etc.)
                size = int(re.search(r'bytes(\d+)', param_type).group(1))
                dummy_args.append(b'\x00' * size)
        else:
            # For unknown types, provide a default value
            dummy_args.append(None)

    return dummy_args


def extract_solc_version(source_code):
    """Extract the Solidity compiler version from the source code"""
    version_pattern = r'pragma solidity \^?(\d+\.\d+\.\d+)'
    match = re.search(version_pattern, source_code)

    if match:
        return match.group(1)
    else:
        return '0.4.11'  # Default to 0.8.0 if not specified


def estimate_gas(solidity_source_code):
    solc_version = extract_solc_version(solidity_source_code)

    try:
        install_solc(solc_version)
        set_solc_version(solc_version)
    except Exception as e:
        print(f"Warning: Could not install/set Solidity version {solc_version}. Using default 0.8.0. Error: {e}")
        # solc_version = '0.8.0'
        # install_solc(solc_version)
        # set_solc_version(solc_version)

    try:
        compiled_sol = compile_source(
            solidity_source_code,
            output_values=['abi', 'bin'],
            solc_version=solc_version
        )
    except Exception as e:
        print(f"Compilation failed for gas estimation: {e}")
        return {"gas": None, "bytecode_length": None}

    # Extract the contract interface
    contract_id, contract_interface = compiled_sol.popitem()
    abi = contract_interface['abi']
    bytecode = contract_interface['bin']
    
    bytecode_length = len(bytecode) // 2 if bytecode else 0

    try:
        # Connect to Ethereum node (replace with your actual Alchemy URL)
        alchemy_url = 'https://eth-sepolia.g.alchemy.com/v2/2Tg5UcVkYloM4nK8U2ntksFXUsir8b5q'
        w3 = Web3(Web3.HTTPProvider(alchemy_url))

        # Check connection
        if not w3.is_connected():
            raise Exception("Failed to connect to Ethereum node")

        # Use a dummy address for gas estimation
        dummy_address = '0x742d35Cc6634C0532925a3b844Bc454e4438f44e'

        # Prepare contract deployment data
        constructor_arguments = generate_dummy_args(abi)
        print(f"Using dummy constructor arguments: {constructor_arguments}")
        contract = w3.eth.contract(abi=abi, bytecode=bytecode)
        contract_data = []
        if constructor_arguments:
            contract_data = contract.constructor(*constructor_arguments).data_in_transaction

        # Estimate gas for contract deployment
        if contract_data:
            estimated_gas = w3.eth.estimate_gas({
                'from': dummy_address,
                'data': contract_data
            })
        else:
            estimated_gas = w3.eth.estimate_gas({
                'from': dummy_address
            })

        return {"gas": estimated_gas, "bytecode_length": bytecode_length}
    except Exception as e:
        print(f"Error estimating gas for deployment: {e}")
        return {"gas": None, "bytecode_length": bytecode_length}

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
