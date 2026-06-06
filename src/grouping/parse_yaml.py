import yaml
import component
import sys

sys.path.append('../../config')
import config

yaml_file_addr = config.WORKFLOW_YAML_ADDR

def parse(workflow_name):
    """ 将工作流解析为 component.workflow """
    data = yaml.load(open(yaml_file_addr[workflow_name]), Loader=yaml.FullLoader)
    
    # 工作流的全局输入参数及其大小
    # { 'parameter_name': size }
    global_input: dict[str, int] = dict()
    
    # 将工作流的每一个函数保存为 component.function
    functions: dict[str, component.function] = dict()
    
    # 每个函数的入度
    parent_cnt: dict[str, int] = dict()
    
    # 所有入度为 0 函数的名字
    start_functions: list[str] = []
    
    # 被前驱函数以 foreach 的方式传入数据的函数
    # 例如：f1 --- foreach --> f2, f3
    # 则 f2, f3 都会被放入 foreach_functions 中
    foreach_functions: set[str] = set()
    
    # 被超过 1 个前驱函数以 foreach 的方式传入数据的函数
    # 例如：f1 --- foreach --> f2, f3
    #       f4 --- foreach --> f2, f5
    # 则 f2 会被放入 merge_funtions 中
    merge_funtions: set[str] = set()
    
    # 工作流中函数的总数，等于 len(functions)、len(parent_cnt) 
    total = 0
    
    if 'global_input' in data:
        for key in data['global_input']:
            parameter = data['global_input'][key]['value']['parameter']
            global_input[parameter] = data['global_input'][key]['size']
    raw_functions = data['functions']
    parent_cnt[raw_functions[0]['name']] = 0
    for raw_func in raw_functions:
        name = raw_func['name']
        source = raw_func['source']
        runtime = raw_func['runtime']
        input_files = dict()
        output_files = dict()
        next = list()
        nextDis = list()
        send_byte = 0
        if 'input' in raw_func:
            for key in raw_func['input']:
                input_files[key] = {'function': raw_func['input'][key]['value']['function'],
                                    'parameter': raw_func['input'][key]['value']['parameter'],
                                    'size': raw_func['input'][key]['size'], 'arg': key,
                                    'type': raw_func['input'][key]['type']}
        if 'output' in raw_func:
            for key in raw_func['output']:
                output_files[key] = {'size': raw_func['output'][key]['size'], 'type': raw_func['output'][key]['type']}
                send_byte += raw_func['output'][key]['size']
        send_time = send_byte / config.NETWORK_BANDWIDTH
        
        # 若当前函数 output 的传输方式为 switch，存放 switch 的条件
        conditions = list()
        
        if 'next' in raw_func:
            foreach_flag = False
            if raw_func['next']['type'] == 'switch':
                conditions = raw_func['next']['conditions']
            elif raw_func['next']['type'] == 'foreach':
                foreach_flag = True
            for n in raw_func['next']['nodes']:
                if name in foreach_functions:
                    merge_funtions.add(n)
                if foreach_flag:
                    foreach_functions.add(n)
                next.append(n)
                nextDis.append(send_time)
                if n not in parent_cnt:
                    parent_cnt[n] = 1
                else:
                    parent_cnt[n] = parent_cnt[n] + 1
        current_function = component.function(name, [], next, nextDis, source, runtime,
                                              input_files, output_files, conditions)
        if 'scale' in raw_func:
            current_function.set_scale(raw_func['scale'])
        if 'mem_usage' in raw_func:
            current_function.set_mem_usage(raw_func['mem_usage'])
        if 'split_ratio' in raw_func:
            current_function.set_split_ratio(raw_func['split_ratio'])
        total = total + 1
        functions[name] = current_function
        
    for name in functions:
        # 找入度为 0 的函数，将其放入 start_functions 列表中
        if name not in parent_cnt or parent_cnt[name] == 0:
            parent_cnt[name] = 0
            start_functions.append(name)
            
        for next_node in functions[name].next:
            functions[next_node].prev.append(name)
            
    return component.workflow(workflow_name, start_functions, functions, global_input, total, parent_cnt, foreach_functions, merge_funtions)
