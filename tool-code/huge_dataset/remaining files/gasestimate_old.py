from web3 import Web3
from solcx import compile_source, install_solc, set_solc_version

install_solc('0.8.0')

set_solc_version('0.8.0')

# Compile the Solidity contract
compiled_sol = compile_source(
    '''
    pragma solidity ^0.8.0;

    contract SimpleToken {
        string public name;
        string public symbol;
        uint8 public decimals;
        uint256 public totalSupply;
        mapping(address => uint256) public balanceOf;

        event Transfer(address indexed from, address indexed to, uint256 value);

        constructor(string memory _name, string memory _symbol, uint8 _decimals, uint256 _totalSupply) {
            name = _name;
            symbol = _symbol;
            decimals = _decimals;
            totalSupply = _totalSupply;
            balanceOf[msg.sender] = _totalSupply;
        }

        function transfer(address _to, uint256 _value) public returns (bool success) {
            require(balanceOf[msg.sender] >= _value, "Insufficient balance");
            balanceOf[msg.sender] -= _value;
            balanceOf[_to] += _value;
            emit Transfer(msg.sender, _to, _value);
            return true;
        }
    }
    '''
)

# Extract the contract interface
contract_id, contract_interface = compiled_sol.popitem()
abi = contract_interface['abi']
bytecode = contract_interface['bin']

# Connect to an Ethereum node (replace with your own node URL)
w3 = Web3(Web3.HTTPProvider('https://eth-sepolia.g.alchemy.com/v2/2Tg5UcVkYloM4nK8U2ntksFXUsir8b5q'))

# Set up account
account = w3.eth.account.create()
w3.eth.default_account = account.address

# Estimate gas for contract deployment
constructor_arguments = ["MyToken", "MTK", 18, 1000000 * 10**18]  # Example arguments
contract = w3.eth.contract(abi=abi, bytecode=bytecode)

estimated_gas = w3.eth.estimate_gas({
    'from': account.address,
    'data': bytecode + contract.constructor(*constructor_arguments).data_in_transaction[2:]
})

print(f"Estimated gas for contract deployment: {estimated_gas}")

# Deploy the contract (for demonstration purposes)
tx_hash = contract.constructor(*constructor_arguments).transact()
tx_receipt = w3.eth.wait_for_transaction_receipt(tx_hash)
contract_address = tx_receipt.contractAddress

# Create contract instance
token_contract = w3.eth.contract(address=contract_address, abi=abi)

# Estimate gas for transfer function
transfer_to = '0x742d35Cc6634C0532925a3b844Bc454e4438f44e'  # Example address
transfer_amount = 1000 * 10**18  # 1000 tokens

estimated_gas = token_contract.functions.transfer(transfer_to, transfer_amount).estimate_gas()
print(f"Estimated gas for transfer function: {estimated_gas}")