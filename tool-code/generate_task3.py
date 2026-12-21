import os
import random
import sys
import tempfile
import shutil
import re
import csv
import io
import contextlib

DATASET_DIR = "/Users/hiirrxnn/Downloads/MTP/gaswise_official_dataset"
OUTPUT_MD = "/Users/hiirrxnn/Downloads/MTP/TABLE_VII.md"
NUM_CONTRACTS = 30

def replace_pragma(file_path, new_version):
    try:
        with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
            code = f.read()
        
        # Replace existing pragma or add one at top
        new_pragma = f"pragma solidity ^{new_version};"
        if "pragma solidity" in code:
            code = re.sub(r'pragma solidity [^;]+;', new_pragma, code)
        else:
            code = new_pragma + "\n" + code
            
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(code)
    except Exception as e:
        print(f"Error modifying {file_path}: {e}")

def run_gaswise_on_dir(target_dir):
    sys.path.append(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'Tool Code'))
    from main5 import GaSaver
    
    files = [os.path.join(target_dir, f) for f in os.listdir(target_dir) if f.endswith('.sol')]
    
    analyzer = GaSaver()
    total_patterns = 0
    total_gas_saved = 0
    total_bytecode_reduction = 0
    
    for f_path in files:
        f = io.StringIO()
        with contextlib.redirect_stdout(f):
            try:
                res = analyzer.analyze_file(f_path, output_csv=os.devnull)
                
                # Compute total patterns
                patterns = sum([v for k, v in res.items() if k.endswith('_count')])
                total_patterns += patterns
                
                if res.get('gas_savings'):
                    total_gas_saved += res['gas_savings']
                if res.get('bytecode_size_reduction'):
                    total_bytecode_reduction += res['bytecode_size_reduction']
                    
            except Exception as e:
                pass
                
    return {
        'avg_patterns': total_patterns / len(files) if len(files) > 0 else 0,
        'avg_gas_saved': total_gas_saved / len(files) if len(files) > 0 else 0,
        'avg_bytecode_reduction': total_bytecode_reduction / len(files) if len(files) > 0 else 0
    }

def main():
    if not os.path.exists(DATASET_DIR):
        print(f"Dataset directory not found: {DATASET_DIR}")
        return

    sol_files = [os.path.join(DATASET_DIR, f) for f in os.listdir(DATASET_DIR) if f.endswith('.sol')]
    if len(sol_files) < NUM_CONTRACTS:
        print(f"Not enough files. Found {len(sol_files)}")
        return

    sampled_files = random.sample(sol_files, NUM_CONTRACTS)
    
    print(f"Running Compiler Version Study on {NUM_CONTRACTS} files...")
    
    with tempfile.TemporaryDirectory() as temp_dir:
        # Copy to temp dir
        for f in sampled_files:
            shutil.copy2(f, os.path.join(temp_dir, os.path.basename(f)))
            
        print("Testing with solc 0.8.20...")
        for f in os.listdir(temp_dir):
            replace_pragma(os.path.join(temp_dir, f), "0.8.20")
        res_8_20 = run_gaswise_on_dir(temp_dir)
        
        print("Testing with solc 0.8.26...")
        for f in os.listdir(temp_dir):
            replace_pragma(os.path.join(temp_dir, f), "0.8.26")
        res_8_26 = run_gaswise_on_dir(temp_dir)
        
    md_lines = []
    md_lines.append("### TABLE VII. Effect of Compiler Version on Gas-Expensive Patterns\n")
    md_lines.append("| Compiler Version | Avg Patterns Detected | Avg Estimated Gas Saved | Avg Bytecode Reduction (bytes) |")
    md_lines.append("| --- | --- | --- | --- |")
    md_lines.append(f"| solc 0.8.20 | {res_8_20['avg_patterns']:.2f} | {res_8_20['avg_gas_saved']:.2f} | {res_8_20['avg_bytecode_reduction']:.2f} |")
    md_lines.append(f"| solc 0.8.26 | {res_8_26['avg_patterns']:.2f} | {res_8_26['avg_gas_saved']:.2f} | {res_8_26['avg_bytecode_reduction']:.2f} |")

    with open(OUTPUT_MD, 'w', encoding='utf-8') as f:
        f.write("\n".join(md_lines))
        
    print(f"Successfully generated {OUTPUT_MD}")

if __name__ == "__main__":
    main()
