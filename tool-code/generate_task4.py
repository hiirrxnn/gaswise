import os
import random
import sys
import time
import resource
import matplotlib.pyplot as plt

DATASET_DIR = "/Users/hiirrxnn/Downloads/MTP/gaswise_official_dataset"
OUTPUT_MD = "/Users/hiirrxnn/Downloads/MTP/TABLE_VIII.md"
CHART_OUT = "/Users/hiirrxnn/Downloads/MTP/scalability_chart.png"
BATCH_SIZES = [50, 100, 250, 500, 1000, 1354]

def get_peak_memory_mb():
    # macOS ru_maxrss is in bytes, Linux is in KB. 
    # Python documentation says: ru_maxrss: max resident set size
    # We will assume macOS bytes since user is on macOS
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return usage / (1024 * 1024)

def run_gaswise_on_batch(files):
    sys.path.append(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'Tool Code'))
    from main5 import GaSaver
    import io
    import contextlib

    analyzer = GaSaver()
    start_time = time.time()
    
    for f_path in files:
        f = io.StringIO()
        with contextlib.redirect_stdout(f):
            try:
                analyzer.analyze_file(f_path, output_csv=os.devnull)
            except Exception:
                pass

    total_time = time.time() - start_time
    mem_mb = get_peak_memory_mb()
    return total_time, mem_mb

def main():
    if not os.path.exists(DATASET_DIR):
        print(f"Dataset directory not found: {DATASET_DIR}")
        return

    all_sol_files = [os.path.join(DATASET_DIR, f) for f in os.listdir(DATASET_DIR) if f.endswith('.sol')]
    
    print(f"Total files available: {len(all_sol_files)}")

    results = []
    
    for size in BATCH_SIZES:
        if size > len(all_sol_files):
            print(f"Skipping batch size {size} (not enough files)")
            continue
            
        # Get subset of files
        sampled_files = random.sample(all_sol_files, size)
        
        print(f"Benchmarking batch size {size}...")
        total_time, mem_mb = run_gaswise_on_batch(sampled_files)
        avg_time_ms = (total_time / size) * 1000 if size > 0 else 0
        
        results.append({
            'batch_size': size,
            'total_time': total_time,
            'avg_time_ms': avg_time_ms,
            'mem_mb': mem_mb
        })
        print(f"  Time: {total_time:.2f}s, Avg: {avg_time_ms:.2f}ms, Mem: {mem_mb:.2f}MB")

    # Generate Markdown Table
    md_lines = []
    md_lines.append("### TABLE VIII. Runtime Scalability\n")
    md_lines.append("| Number of Contracts | Total Runtime (s) | Average Runtime per Contract (ms) | Peak Memory Usage (MB) |")
    md_lines.append("| --- | --- | --- | --- |")
    
    for r in results:
        md_lines.append(f"| {r['batch_size']} | {r['total_time']:.2f} | {r['avg_time_ms']:.2f} | {r['mem_mb']:.2f} |")

    with open(OUTPUT_MD, 'w', encoding='utf-8') as f:
        f.write("\n".join(md_lines))
    print(f"Successfully generated {OUTPUT_MD}")

    # Generate Line Chart
    if results:
        x_vals = [r['batch_size'] for r in results]
        y_vals = [r['total_time'] for r in results]

        plt.figure(figsize=(8, 6))
        plt.plot(x_vals, y_vals, marker='o', linestyle='-', color='b')
        plt.title('GasWise Runtime Scalability')
        plt.xlabel('Number of Contracts')
        plt.ylabel('Runtime (seconds)')
        plt.grid(True)
        plt.savefig(CHART_OUT)
        print(f"Successfully generated {CHART_OUT}")

if __name__ == "__main__":
    main()
