import yaml

with open("flat_workflow.yaml", "r") as f:
    data = yaml.safe_load(f)

functions = data.get("functions", [])
# 1. 建立 output 到 function 的映射
output_to_func = {}
for func in functions:
    name = func["name"]
    outputs = func.get("output", {})
    for out in outputs:
        output_to_func[out] = name

# 2. 建立边
edges = set()
for func in functions:
    this_name = func["name"]
    inputs = func.get("input", {})
    for inp in inputs:
        if inp in output_to_func:
            from_func = output_to_func[inp]
            to_func = this_name
            if from_func != to_func:
                edges.add((from_func, to_func))

# 3. 输出 Mermaid DAG
print("flowchart TD")
for from_func, to_func in edges:
    print(f"    {from_func} --> {to_func}")