import matplotlib.pyplot as plt
import numpy as np

# Data extraction
patterns = [
    "Gas Refund Pattern",
    "Inefficient Slots Pattern",
    "Inefficient Memory Pattern",
    "Non-Payable Constructor Pattern",
    "Post Increment Pattern",
    "Bit Shifting Pattern"
]

# Number of contracts for each pattern
contract_counts = [4, 136, 8, 10, 53, 166]

# Create a single figure for the vertical bar chart
plt.figure(figsize=(12, 7))

# Create vertical bar chart with the same color for all bars
bars = plt.bar(patterns, contract_counts, color='steelblue', width=0.6)
# plt.title('Smart Contract Optimization Patterns - Affected Contracts', fontsize=16)
plt.ylabel('Number of Contracts')
plt.xticks(rotation=45, ha='right')  # Rotate x-axis labels for better readability

# Add grid lines for the y-axis
plt.grid(axis='y', linestyle='--', alpha=0.7)

# Add value labels on top of the bars
for i, v in enumerate(contract_counts):
    plt.text(i, v + 3, str(v), ha='center')

# Adjust layout to make sure everything fits
plt.tight_layout()
plt.show()