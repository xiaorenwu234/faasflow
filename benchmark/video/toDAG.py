import yaml
from collections import defaultdict

with open("flat_workflow.yaml", "r") as f:
    data = yaml.safe_load(f)

functions = data.get("functions", [])
# 1. 建立 output 到 function 的映射
output_to_func = {}
for func in functions:
    name = func["name"]
    outputs = func.get("output", {})
    for out_name, out_info in outputs.items():
        output_to_func.setdefault(out_name, []).append(name)

# 2. 建立边，统计每个output被多少下游调用
edges = []
output_edges = defaultdict(list)  # output_name -> list of (from_func, to_func, inp_name, inp_size)
for func in functions:
    this_name = func["name"]
    inputs = func.get("input", {})
    for inp_name, inp_info in inputs.items():
        if inp_name in output_to_func:
            for from_func in output_to_func[inp_name]:
                to_func = this_name
                if from_func != to_func:
                    output_edges[inp_name].append((from_func, to_func, inp_name, inp_info.get('size', '')))

# 3. 输出 Mermaid DAG，节点突出显示函数名，其他要素小字显示，输出采用集线器样式
print("flowchart TD")
# 输出节点属性（函数名大字，其他小字）
for func in functions:
    name = func["name"]
    mem_usage = func.get("mem_usage", "")
    scale = func.get("scale", "")
    label = f"<b>{name}</b><br/><span style='font-size:10px'>mem_usage={mem_usage}, scale={scale}"  # HTML标签用于美化
    inputs = func.get("input", {})
    if inputs:
        label += "<br/>input: "
        label += ", ".join([f"{k}({v.get('size','')})" for k,v in inputs.items()])
    outputs = func.get("output", {})
    if outputs:
        label += "<br/>output: "
        label += ", ".join([f"{k}({v.get('size','')})" for k,v in outputs.items()])
    label += "</span>"
    print(f"    {name}[\"{label}\"]")
# 输出output集线器节点（只输出一次）
output_hubs = set()
for out_name, edge_list in output_edges.items():
    if len(edge_list) > 1:
        # 创建集线器节点
        hub_name = f"hub_{out_name}"
        output_hubs.add(hub_name)
        from_func = edge_list[0][0]
        print(f"    {from_func} -- {out_name} --> {hub_name}((\"{out_name}\"))")
        for _, to_func, inp_name, inp_size in edge_list:
            print(f"    {hub_name} -- {inp_name}({inp_size}) --> {to_func}")
    else:
        # 只被一个下游调用，直接连线
        from_func, to_func, inp_name, inp_size = edge_list[0]
        print(f"    {from_func} -- {inp_name}({inp_size}) --> {to_func}")