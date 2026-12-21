import os
import random
import sys
import csv
import time
import subprocess
import glob

DATASET_DIR = "/Users/hiirrxnn/Downloads/MTP/gaswise_official_dataset"
OUTPUT_MD = "/Users/hiirrxnn/Downloads/MTP/TABLE_VI.md"
NUM_CONTRACTS = 100
# Ensure this matches the selection from Task 1 if we had a specific list, but random sample is fine since it asks to run on "the 100 contracts". 
# To be perfectly precise, we can read the 100 contracts from the CSV generated in Task 1.
CSV_FILE = "/Users/hiirrxnn/Downloads/MTP/task1_manual_validation.csv"

def get_target_files():
    files = set()
    try:
        with open(CSV_FILE, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                files.add(row['Contract Name'])
    except FileNotFoundError:
        pass

    if len(files) == NUM_CONTRACTS:
        return [os.path.join(DATASET_DIR, f) for f in files]
    
    # Fallback to random
    sol_files = [os.path.join(DATASET_DIR, f) for f in os.listdir(DATASET_DIR) if f.endswith('.sol')]
    return random.sample(sol_files, NUM_CONTRACTS) if len(sol_files) >= NUM_CONTRACTS else sol_files

def run_gaswise(files):
    # Run GasWise (main5.py via analyze_single_file from run_huge_dataset if available)
    # Actually, we can just time analyze_file
    sys.path.append(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'Tool Code'))
    from main5 import GaSaver
    
    analyzer = GaSaver()
    start_time = time.time()
    for f in files:
        # Redirect stdout
        with open(os.devnull, 'w') as null:
            sys.stdout = null
            try:
                analyzer.analyze_file(f, output_csv=os.devnull)
            except Exception:
                pass
            sys.stdout = sys.__stdout__
    return (time.time() - start_time) / len(files) if files else 0

def run_slither(files):
    start_time = time.time()
    for f in files:
        try:
            # Hide output and error
            subprocess.run(
                ["slither", f, "--solc-disable-warnings"], 
                stdout=subprocess.DEVNULL, 
                stderr=subprocess.DEVNULL,
                timeout=10 # Prevent hanging
            )
        except Exception:
            pass
    return (time.time() - start_time) / len(files) if files else 0

def run_smartcheck(files):
    start_time = time.time()
    for f in files:
        try:
            subprocess.run(
                ["smartcheck", "-p", f], 
                stdout=subprocess.DEVNULL, 
                stderr=subprocess.DEVNULL,
                timeout=10
            )
        except Exception:
            pass
    return (time.time() - start_time) / len(files) if files else 0

def main():
    files = get_target_files()
    if not files:
        print("No files to analyze.")
        return

    print(f"Benchmarking {len(files)} files...")
    
    print("Running GasWise...")
    gaswise_avg = run_gaswise(files)
    
    print("Running Slither...")
    slither_avg = run_slither(files)
    
    print("Running SmartCheck...")
    smartcheck_avg = run_smartcheck(files)

    md_lines = []
    md_lines.append("### TABLE VI. Comparison with Existing Tools\n")
    md_lines.append("| Tool Name | Average Runtime (s) | Focus Area |")
    md_lines.append("| --- | --- | --- |")
    md_lines.append(f"| **GasWise** | {gaswise_avg:.4f} | Gas Optimization |")
    md_lines.append(f"| Slither | {slither_avg:.4f} | Security & Gas |")
    md_lines.append(f"| SmartCheck | {smartcheck_avg:.4f} | General Code Quality |")

    with open(OUTPUT_MD, 'w', encoding='utf-8') as f:
        f.write("\n".join(md_lines))
        
    print(f"Successfully generated {OUTPUT_MD}")

if __name__ == "__main__":
    main()
