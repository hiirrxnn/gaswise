import csv
import os
import sys
from multiprocessing import Pool, cpu_count
from main5 import GaSaver
import time
import tqdm


def analyze_single_file(file_path):
    analyzer = GaSaver()
    try:
        # We only want to return the result dictionary, disable print statements to avoid console spam
        # We temporarily silence stdout for this process
        with open(os.devnull, 'w') as f, open(os.devnull, 'w') as sys.stdout:
            result = analyzer.analyze_file(file_path, output_csv=os.devnull) 
        
        # We add the file path to the result in case file names are duplicated in different dirs
        result['full_path'] = file_path
        return result
    except Exception as e:
        return {'file_name': os.path.basename(file_path), 'full_path': file_path, 'error': str(e)}

def write_results_to_csv(results, output_file='huge_dataset_report.csv'):
    if not results:
        print("No valid results to write.")
        return

    # Filter out errors to find all possible pattern keys
    valid_results = [r for r in results if 'error' not in r]
    if not valid_results:
        print("All files failed to process. See errors for details.")
        return

    # Collect all possible pattern keys from all valid results
    pattern_keys_set = set()
    exclude_keys = {'file_name', 'full_path', 'estimated_gas', 'gas_savings', 'estimated_gas_after_optimization', 'error', 'bytecode_length', 'bytecode_size_reduction'}
    for result in valid_results:
        for key in result.keys():
            if key not in exclude_keys:
                pattern_keys_set.add(key)
    
    pattern_keys = sorted(list(pattern_keys_set))
    
    base_fieldnames = ['file_name', 'full_path', 'estimated_gas', 'gas_savings', 'estimated_gas_after_optimization', 'bytecode_length', 'bytecode_size_reduction']
    fieldnames = base_fieldnames + sorted(pattern_keys)

    with open(output_file, 'w', newline='') as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        
        for result in valid_results:
            # Fill missing keys with 0 
            for key in fieldnames:
                if key not in result:
                    result[key] = 0
                elif result[key] is None:
                    result[key] = '' # Empty string for missing metrics
            writer.writerow(result)
            
    print(f"\nSuccessfully wrote {len(valid_results)} results to {output_file}")
    
    error_results = [r for r in results if 'error' in r]
    if error_results:
        print(f"Encountered errors in {len(error_results)} files.")
        with open('huge_dataset_errors.txt', 'w') as f:
            for r in error_results:
                f.write(f"{r['full_path']}: {r['error']}\n")


def main(folder_path):
    print(f"Scanning directory for .sol files: {folder_path}")
    sol_files = []
    for root, _, files in os.walk(folder_path):
        for file in files:
            if file.endswith(".sol"):
                sol_files.append(os.path.join(root, file))
                
    total_files = len(sol_files)
    print(f"Found {total_files} Solidity files.")
    
    if total_files == 0:
        print("Exiting, no files to process.")
        sys.exit(0)

    num_cores = max(1, cpu_count() - 1)  # Leave one core free
    print(f"Starting analysis using {num_cores} cores. This may take a while...")

    start_time = time.time()
    results = []
    
    # Use imap_unordered to process files as quickly as possible and visualize progress
    with Pool(processes=num_cores) as pool:
        for result in tqdm.tqdm(pool.imap_unordered(analyze_single_file, sol_files), total=total_files):
             results.append(result)

    end_time = time.time()
    print(f"\nAnalysis completed in {end_time - start_time:.2f} seconds.")
    
    output_csv = 'huge_dataset_report.csv'
    write_results_to_csv(results, output_csv)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python run_huge_dataset.py <folder_path>")
        sys.exit(1)

    folder_path = sys.argv[1]

    if not os.path.isdir(folder_path):
        print("Provided path is not a directory.")
        sys.exit(1)

    # Need tqdm for the progress bar
    try:
        import tqdm
    except ImportError:
        print("Installing required package: tqdm")
        import subprocess
        subprocess.check_call([sys.executable, "-m", "pip", "install", "tqdm"])

    main(folder_path)
