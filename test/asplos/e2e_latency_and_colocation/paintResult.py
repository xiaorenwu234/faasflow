import os
import re
import matplotlib.pyplot as plt
import seaborn as sns

def find_keyword_files(root, keywords):
    files = []
    for dirpath, _, filenames in os.walk(root):
        for fname in filenames:
            for kw in keywords:
                if fname.startswith(kw):
                    files.append(os.path.join(dirpath, fname))
                    break
    return files

def parse_latencies(filepath):
    pattern = re.compile(r"Workflow (\w+) request [\w-]+ returned with latency: ([\d.]+)")
    results = {}
    with open(filepath, "r") as f:
        for line in f:
            match = pattern.search(line)
            if match:
                workflow = match.group(1)
                latency = float(match.group(2))
                results.setdefault(workflow, []).append(latency)
    return results

def main():
    root = os.getcwd()
    keywords = ["wasm", "container"]  # 在这里填写你的关键词列表
    keyword_files = find_keyword_files(root, keywords)
    workflow_latencies = {}  # {workflow: {filename: [latency, ...]}}
    for f in keyword_files:
        file_latencies = parse_latencies(f)
        print(f"File: {f}, Parsed Latencies: {file_latencies}")
        for workflow, latencies in file_latencies.items():
            workflow_latencies.setdefault(workflow, {})[f.split("/")[-1].split("_")[0]] = latencies

    for workflow, file_dict in workflow_latencies.items():
        plt.figure(figsize=(8, 6))
        for idx, (fname, latencies) in enumerate(file_dict.items()):
            latencies_sorted = sorted(latencies)
            cdf_y = list(range(1, len(latencies_sorted) + 1))
            label = os.path.basename(fname)
            sns.lineplot(x=latencies_sorted, y=cdf_y, label=label)
        plt.xlabel("Latency (s)")
        plt.ylabel("Sequence Number")
        plt.title(f"CDF of Latency for Workflow: {workflow}")
        plt.legend()
        plt.tight_layout()
        plt.savefig(f"CDF_{workflow}.png")
        plt.close()

if __name__ == "__main__":
    main()