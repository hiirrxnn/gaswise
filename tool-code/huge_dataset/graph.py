import matplotlib.pyplot as plt
import numpy as np

# Data extraction
patterns = [
    "Gas Refund Pattern",
    "Inefficient Slots Pattern",
    "Inefficient Memory Pattern",
    "Post Increment Pattern",
    "Bit Shifting Pattern",
    "Non-Payable Constructor Pattern",
]

occurrences = [4, 150, 18, 125, 1729, 22]

# Assign colors based on gas consumption levels
# Red: high, Yellow: medium, Blue: low
colors = []
for pattern in patterns:
    if pattern == "Inefficient Slots Pattern":
        colors.append('red')  # High gas consumption
    elif pattern in ["Gas Refund Pattern", "Inefficient Memory Pattern"]:
        colors.append('gold')  # Medium gas consumption
    else:  # "Post Increment Pattern", "Bitshifting Pattern", "Non-Payable Constructor"
        colors.append('royalblue')  # Low gas consumption

# Create a single figure for the horizontal bar chart
plt.figure(figsize=(10, 6))

# Create horizontal bar chart
bars = plt.barh(patterns, occurrences, color=colors)
# plt.title('Smart Contract Gas Optimization Patterns - Occurrence Count', fontsize=14)
plt.xlabel('Number of Occurrences')
plt.grid(axis='x', linestyle='--', alpha=0.7)

# Add value labels on the bars
for i, v in enumerate(occurrences):
    plt.text(v + max(occurrences)*0.01, i, str(v), va='center')

# Add legend
from matplotlib.patches import Patch
legend_elements = [
    Patch(facecolor='red', label='High Gas Consumption'),
    Patch(facecolor='gold', label='Medium Gas Consumption'),
    Patch(facecolor='royalblue', label='Low Gas Consumption')
]
plt.legend(handles=legend_elements, loc='upper right')

plt.tight_layout()
plt.show()