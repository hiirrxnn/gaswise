import pandas as pd
import numpy as np

def generate_paper_metrics(csv_path):
    print(f"Reading data from {csv_path}...")
    df = pd.read_csv(csv_path)

    # 2. Strict Deduplication
    # Grouping by gas logic and bytecode length to isolate true duplicates, falling back to all patterns
    pattern_cols = [c for c in df.columns if c.endswith('_count')]
    dedupe_subset = ['estimated_gas', 'bytecode_length'] + pattern_cols
    df = df.drop_duplicates(subset=dedupe_subset)
    
    total_contracts = len(df)
    print(f"\n--- Overall Statistics ---")
    print(f"Total Smart Contracts Analyzed: {total_contracts}")
    
    df['total_patterns'] = df[pattern_cols].sum(axis=1)
    contracts_with_patterns = len(df[df['total_patterns'] > 0])
    pattern_percentage = (contracts_with_patterns / total_contracts) * 100
    print(f"Contracts with at least one gas-expensive pattern: {contracts_with_patterns} ({pattern_percentage:.2f}%)")
    
    high_gas_consumption = len(df[df['gas_savings'] > 5000])
    high_gas_percentage = (high_gas_consumption / total_contracts) * 100
    print(f"Contracts with significantly high gas consumption (>$5000 savings): {high_gas_consumption} ({high_gas_percentage:.2f}%)")
    print(f"Total gas-expensive operations detected: {int(df['total_patterns'].sum())}")
    
    print(f"\n--- Data for Figure 10: Number of Contracts Detected per Pattern ---")
    print(f"| Pattern Name | Number of Contracts Affected | Percentage |")
    print(f"|--------------|-----------------------------|------------|")
    for col in sorted(pattern_cols):
        pattern_name = col.replace('_count', '')
        contracts_affected = len(df[df[col] > 0])
        percentage = (contracts_affected / total_contracts) * 100
        print(f"| {pattern_name} | {contracts_affected} | {percentage:.2f}% |")
        
    print(f"\n--- Data for Figure 9: Number of Occurrences per Pattern ---")
    print(f"| Pattern Name | Total Occurrences |")
    print(f"|--------------|-------------------|")
    for col in sorted(pattern_cols):
        pattern_name = col.replace('_count', '')
        total_occurrences = int(df[col].sum())
        print(f"| {pattern_name} | {total_occurrences} |")

    # Filter out contracts where compilation failed
    valid_gas_df = df.dropna(subset=['estimated_gas']).copy()
    
    # Mathematical Bounds Fix
    # Gas savings cannot exceed estimated_gas
    valid_gas_df['gas_savings'] = valid_gas_df.apply(lambda row: min(row['gas_savings'], row['estimated_gas']), axis=1)
    valid_gas_df['estimated_gas_after_optimization'] = valid_gas_df['estimated_gas'] - valid_gas_df['gas_savings']
    
    # Bytecode size reduction cannot exceed original bytecode size
    # And bytecode_size = bytecode_length / 2 (Hex bytes)
    valid_gas_df['bytecode_size'] = valid_gas_df['bytecode_length'] / 2.0
    valid_gas_df['bytecode_size_reduction'] = valid_gas_df.apply(
        lambda row: min(row['bytecode_size_reduction'], max(0, row['bytecode_size'] - 1)), axis=1
    )
    
    print(f"\n--- Representative Contracts per Pattern (For Table II & Table III) ---")
    cols_to_print = ['file_name', 'estimated_gas', 'gas_savings', 'estimated_gas_after_optimization', 'bytecode_size', 'bytecode_size_reduction']
    print("\t".join(cols_to_print))
    
    seen_files = set()
    for col in sorted(pattern_cols):
        pattern_name = col.replace('_count', '')
        # Get up to 2 clean contracts that have this specific pattern
        pattern_matches = valid_gas_df[
            (valid_gas_df[col] > 0) & 
            (~valid_gas_df['file_name'].isin(seen_files)) &
            (valid_gas_df['bytecode_size'] > 0) &
            (valid_gas_df['estimated_gas_after_optimization'] > 0)
        ]
        
        # Sort by total gas savings to show prominent examples
        pattern_matches = pattern_matches.nlargest(2, 'gas_savings')
        
        if len(pattern_matches) > 0:
            print(f"\n>> Pattern: {pattern_name}")
            for _, row in pattern_matches.iterrows():
                seen_files.add(row['file_name'])
                row_vals = [str(row.get(c, '')) for c in cols_to_print]
                print("\t".join(row_vals))

if __name__ == "__main__":
    import sys
    csv_file = sys.argv[1] if len(sys.argv) > 1 else 'huge_dataset_report.csv'
    generate_paper_metrics(csv_file)
