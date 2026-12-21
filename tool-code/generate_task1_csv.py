import os
import random
import sys
import csv
import io
import contextlib

from main5 import GaSaver

DATASET_DIR = "/Users/hiirrxnn/Downloads/MTP/gaswise_official_dataset"
OUTPUT_CSV = "/Users/hiirrxnn/Downloads/MTP/task1_manual_validation.csv"
NUM_CONTRACTS = 100

def get_source_snippet(file_path, line_number):
    try:
        with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
            lines = f.readlines()
            idx = int(line_number) - 1
            if 0 <= idx < len(lines):
                return lines[idx].strip()
    except Exception:
        pass
    return ""

def main():
    if not os.path.exists(DATASET_DIR):
        print(f"Dataset directory not found: {DATASET_DIR}")
        return

    sol_files = [os.path.join(DATASET_DIR, f) for f in os.listdir(DATASET_DIR) if f.endswith('.sol')]
    if len(sol_files) < NUM_CONTRACTS:
        print(f"Not enough files. Found {len(sol_files)}")
        return

    sampled_files = random.sample(sol_files, NUM_CONTRACTS)
    
    records = []
    analyzer = GaSaver()

    print(f"Analyzing {NUM_CONTRACTS} files...")
    
    for file_path in sampled_files:
        filename = os.path.basename(file_path)
        
        f = io.StringIO()
        with contextlib.redirect_stdout(f):
            try:
                analyzer.analyze_file(file_path, output_csv=os.devnull)
            except Exception as e:
                pass
        
        output = f.getvalue()
        
        current_pattern = None
        current_line = None
        
        for line in output.split('\n'):
            line = line.strip()
            if line.startswith("Gas-expensive pattern detected:"):
                current_pattern = line.split(":", 1)[1].strip()
            elif line.startswith("Line:"):
                try:
                    current_line = int(line.split(":", 1)[1].strip())
                    if current_pattern and current_line:
                        snippet = get_source_snippet(file_path, current_line)
                        records.append({
                            'Contract Name': filename,
                            'Line Number': current_line,
                            'Pattern Detected': current_pattern,
                            'Source Code Snippet': snippet
                        })
                        current_pattern = None
                        current_line = None
                except ValueError:
                    pass

    with open(OUTPUT_CSV, 'w', newline='', encoding='utf-8') as csvfile:
        fieldnames = ['Contract Name', 'Line Number', 'Pattern Detected', 'Source Code Snippet']
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
        for record in records:
            writer.writerow(record)
            
    print(f"Successfully wrote {len(records)} flagged instances to {OUTPUT_CSV}")

if __name__ == "__main__":
    main()
