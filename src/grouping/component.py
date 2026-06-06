from typing import Dict, List, Set, Union


class function:
    def __init__(self, name, prev, next, nextDis, source, runtime, input_files, output_files, conditions):
        self.name: str = name
        self.prev: List[str] = prev
        self.next: List[str] = next
        self.nextDis: List[float] = nextDis
        
        # 没有用到，暂时没有意义
        self.source = source
        
        # 函数的运行时间，单位为秒
        self.runtime: float = runtime
        
        # 函数的输入参数
        # { 'input1':  {'function': function_name, 'parameter': parameter_name, 'size': size, 'arg': arg_name, 'type': type} }
        self.input_files: Dict[str, Dict[str, Union[str, int]]] = input_files
        
        # 函数的输出参数
        # { 'output1':  {'size': size, 'type': type} }
        self.output_files: Dict[str, Dict[str, Union[str, int]]] = output_files
        
        # 若当前函数 output 的传输方式为 switch，存放 switch 的条件
        self.conditions: List[str] = conditions
        
        # 函数的实例数
        self.scale: int = 0
        
        # 函数必要的内存占用，一个 [0, 1] 之间的浮点数，表示占用容器总内存的比例
        self.mem_usage: float = 0
        
        self.split_ratio = 1
    
    def set_scale(self, scale):
        self.scale = scale

    def set_mem_usage(self, mem_usage):
        self.mem_usage = mem_usage
    
    # foreach: multiple container in one workflow
    def set_split_ratio(self, split_ratio):
        self.split_ratio = split_ratio


class workflow:
    def __init__(self, workflow_name, start_functions, functions, global_input, total, parent_cnt, foreach_functions, merge_functions):
        self.workflow_name: str = workflow_name
        self.start_functions: List[str] = start_functions
        self.functions: Dict[str, function] = functions
        
        # 工作流的全局输入参数及其大小
        # { 'parameter_name': size }
        self.global_input: Dict[str, int] = global_input
        
        # 工作流中函数的总数（不是函数实例数的总数）
        self.total: int = total
        
        self.parent_cnt: Dict[str, int] = parent_cnt 
        self.foreach_functions: Set[str] = foreach_functions
        self.merge_functions: Set[str] = merge_functions
    
    def print(self):
        """ 打印工作流的结构，类似 tree 命令 """
        
        def print_tree(func_name, prefix="", is_last=True, visited=None):
            if visited is None:
                visited = set()
            if func_name in visited:
                print(f"{prefix}{'└── ' if is_last else '├── '}{func_name} (cycle)")
                return
            print(f"{prefix}{'└── ' if is_last else '├── '}{func_name}")
            visited.add(func_name)
            children = self.functions[func_name].next
            for i, child in enumerate(children):
                next_prefix = prefix + ("    " if is_last else "│   ")
                print_tree(child, next_prefix, i == len(children) - 1, visited)

        print(f"(workflow.{self.workflow_name})")
        for idx, start_func in enumerate(self.start_functions):
            is_last = idx == len(self.start_functions) - 1
            print_tree(start_func, "    ", is_last)