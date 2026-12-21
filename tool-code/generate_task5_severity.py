import csv
import os

REPORT_CSV = "/Users/hiirrxnn/Downloads/MTP/Tool Code/huge_dataset_report.csv"
OUTPUT_MD = "/Users/hiirrxnn/Downloads/MTP/TABLE_IX.md"

def main():
    if not os.path.exists(REPORT_CSV):
        print(f"Report not found: {REPORT_CSV}")
        return

    pattern_counts = {}
    total_files = 0

    with open(REPORT_CSV, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            total_files += 1
            for key, val in row.items():
                if key.endswith('_count'):
                    pattern = key.replace('_count', '')
                    try:
                        count = int(val)
                    except ValueError:
                        count = 0
                    if count > 0:
                        pattern_counts[pattern] = pattern_counts.get(pattern, 0) + count

    # Hardcoded gas savings from main5.py
    gas_savings = {
        "non_payable_constructor": 200,
        "inefficient_memory_usage": 320,
        "post_increment": 17,
        "potential_bitshift_optimization": 2,
        "gas_refund": 15000,
        "inefficient_storage_slots": 20000
    }

    # Nice names mapping
    pattern_mapping = {
        'non_payable_constructor': 'Payable Constructor',
        'inefficient_storage_slots': 'Storage Reset',
        'storage_slot_packing': 'Storage Slot Packing',
        'potential_bitshift_optimization': 'Bit Shifting',
        'post_increment': 'Post Increment',
        'inefficient_memory_usage': 'Memory to Calldata',
        'gas_refund': 'Gas Refund'
    }

    md_lines = []
    md_lines.append("### TABLE IX. Severity of Detected Gas-Expensive Patterns\n")
    md_lines.append("| Pattern | Frequency (Total Instances) | Average Gas Saved | Severity |")
    md_lines.append("| --- | --- | --- | --- |")

    # Sort by frequency descending
    sorted_patterns = sorted(pattern_counts.items(), key=lambda x: x[1], reverse=True)

    for pattern, freq in sorted_patterns:
        nice_name = pattern_mapping.get(pattern, pattern)
        gas_saved = gas_savings.get(pattern, 0)
        severity = "High" if gas_saved > 10000 else "Low"
        
        md_lines.append(f"| {nice_name} | {freq} | {gas_saved} | {severity} |")

    with open(OUTPUT_MD, 'w', encoding='utf-8') as f:
        f.write("\n".join(md_lines))
        
    print(f"Successfully generated {OUTPUT_MD}")

if __name__ == "__main__":
    main()
