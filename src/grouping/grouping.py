import sys

from click import group
import parse_yaml
import queue
import component
import repository
import yaml

from typing import List, Dict, Tuple, Set, Union

sys.path.append('../../config')
import config

# 当前工作流所使用的弹性内存量
mem_usage = 0

# 最大弹性内存量
max_flex_mem = 0

# 每个组对应的节点 proxy ip 地址
group_ip: Dict[Tuple, str] = {}

# 每个组的函数实例数
group_scale:Dict[Tuple, int] = {}

def init_graph(workflow: component.workflow, group_set: List[Tuple], node_info: Dict[str, float]):
    """ 对工作流进行初始化，生成初始的分组，并计算每个函数的入度 """

    global group_ip, group_scale
    
    # 所有的节点 proxy 地址
    ip_list: List[str] = list(node_info.keys())
    
    # 每个函数的入度
    in_degree_vec: Dict[str, int] = dict()
    
    # 广搜队列
    q: queue.Queue[component.function]  = queue.Queue()
    
    for name in workflow.start_functions:
        q.put(workflow.functions[name])
        group_set.append((name, ))
    while q.empty() is False:
        func = q.get()
        for next_func_name in func.next:
            if next_func_name not in in_degree_vec:
                in_degree_vec[next_func_name] = 1
                q.put(workflow.functions[next_func_name])
                group_set.append((next_func_name, ))    # 每个函数最初都是单独一组
            else:
                in_degree_vec[next_func_name] += 1
    for s in group_set:
        group_ip[s] = ip_list[hash(s) % len(ip_list)]   # 每个组随机分配一个节点
        group_scale[s] = workflow.functions[s[0]].scale
        node_info[group_ip[s]] -= workflow.functions[s[0]].scale
    return in_degree_vec


def find_group(func: str, group_set: List[Tuple]):
    """ 查找函数所在的组 """
    
    for func_group in group_set:
        if func in func_group:
            return func_group
    raise ValueError(f'Function {func} not found in any group.')


def topo_search(workflow: component.workflow, in_degree_vec: Dict[str, int], group_set: List[Tuple]):
    """ 拓扑遍历，计算到达每个函数的最长路径 """
    
    # 到达每个函数的最长路径长度，以及路径上的最大数据传输时间
    # { func_name: [dist, max_trans_time] }
    dist_vec: Dict[str, List] = dict()  
    
    # 每个节点的前驱函数，以及路径上的最大数据传输时间
    # { func_name: [prev_name, max_trans_time] }
    prev_vec: Dict[str, List] = dict()
    
    q: queue.Queue[component.function] = queue.Queue()
    for name in workflow.start_functions:
        q.put(workflow.functions[name])
        dist_vec[name] = [workflow.functions[name].runtime, 0]
        prev_vec[name] = []
    while q.empty() is False:
        func = q.get()
        pre_dist = dist_vec[func.name]
        prev_name = func.name
        for index in range(len(func.next)):
            next_func = workflow.functions[func.next[index]]
            w = func.nextDis[index]
            next_func_name = next_func.name
            
            # 若当前函数和下一个函数在同一组，则使用内存带宽进行通信，传输时间缩短 NET_MEM_BANDWIDTH_RATIO 倍
            if next_func_name in find_group(prev_name, group_set):
                w = w / config.NET_MEM_BANDWIDTH_RATIO
                
            if next_func.name not in dist_vec:  # 下一个函数还没被访问，则初始化它
                dist_vec[next_func_name] = [pre_dist[0] + w + next_func.runtime, max(pre_dist[1], w)]
                prev_vec[next_func_name] = [prev_name, w]
            elif dist_vec[next_func_name][0] < pre_dist[0] + w + next_func.runtime: # 下一个函数的最长路径可以被当前函数更新
                dist_vec[next_func_name] = [pre_dist[0] + w + next_func.runtime, max(pre_dist[1], w)]
                prev_vec[next_func_name] = [prev_name, w]
            elif dist_vec[next_func_name][0] == pre_dist[0] + w + next_func.runtime and max(pre_dist[1], w) > \
                    dist_vec[next_func_name][1]:    # 若下一个函数的最长路径长度相同，但最大数据传输时间可以被更新
                dist_vec[next_func_name][1] = max(pre_dist[1], w)
                prev_vec[next_func_name] = [prev_name, w]
            
            # 拓扑关系更新    
            in_degree_vec[next_func_name] -= 1
            if in_degree_vec[next_func_name] == 0:
                q.put(next_func)
                
    return dist_vec, prev_vec

def mergeable(func1, func2, group_set: List[Tuple], workflow: component.workflow, write_to_mem_funcs: List[str], node_info: Dict[str, float]):
    """ 判断两个函数是否可以合并到同一组中，能则合并 """
    
    global mem_usage, max_flex_mem, group_ip, group_scale
    
    func_group1 = find_group(func1, group_set)

    # 若已经在相同 group 中，则不能合并
    if func2 in func_group1:
        return False
    
    func_group2 = find_group(func2, group_set)

    # 若合并后的函数数量超过限制，则不能合并
    if len(func_group1) + len(func_group2) > config.GROUP_LIMIT:
        return False


    new_node_info = node_info.copy()
    func_group1_scale = group_scale[func_group1]
    func_group2_scale = group_scale[func_group2]
    new_node_info[group_ip[func_group1]] += func_group1_scale
    new_node_info[group_ip[func_group2]] += func_group2_scale  
    best_fit_addr, best_fit_scale = None, 10000000
    
    # 找到剩余 scale 数最大的合适节点
    for addr in new_node_info:
        if new_node_info[addr] >= func_group1_scale + func_group2_scale and new_node_info[addr] < best_fit_scale:
            best_fit_addr = addr
            best_fit_scale = new_node_info[addr]
            
    if best_fit_addr is None:
        print('Hit scale threshold', func_group1_scale, func_group2_scale)
        return False

    # 检查内存使用情况
    if func1 not in write_to_mem_funcs:
        current_mem_usage = workflow.functions[func1].nextDis[0] * config.NETWORK_BANDWIDTH
        if mem_usage + current_mem_usage > max_flex_mem: # 已使用的内存量超过最大弹性内存量
            print('Hit memory consumption threshold')
            return False
        mem_usage += current_mem_usage
        write_to_mem_funcs.append(func1)

    # 合并两个函数所在的组
    new_group_set = (*func_group1, *func_group2)

    group_set.append(new_group_set)
    group_ip[new_group_set] = best_fit_addr
    node_info[best_fit_addr] -= func_group1_scale + func_group2_scale
    group_scale[new_group_set] = func_group1_scale + func_group2_scale

    node_info[group_ip[func_group1]] += func_group1_scale
    node_info[group_ip[func_group2]] += func_group2_scale
    group_set.remove(func_group1)
    group_set.remove(func_group2) 
    group_ip.pop(func_group1)
    group_ip.pop(func_group2)
    group_scale.pop(func_group1)
    group_scale.pop(func_group2)
    
    return True

def merge_path(crit_vec, group_set: List[Tuple], workflow: component.workflow, write_to_mem_funcs: List[str], node_info: Dict[str, float]):
    """  尝试合并最长路径上的函数，一次只合并一条边 """
    
    # 根据传输时间从大到小遍历
    for edge in crit_vec:
        if mergeable(edge[1][0], edge[0], group_set, workflow, write_to_mem_funcs, node_info):
            return True
    return False


def get_longest_dis(workflow: component.workflow, dist_vec):
    """ 获取最长路径的长度和终点函数名称 """
    
    dist: float = 0
    target_func_name = ''
    for func_name in workflow.functions:
        if dist_vec[func_name][0] > dist:
            dist = dist_vec[func_name][0]
            target_func_name = func_name
            
    return dist, target_func_name


def faasflow_grouping(workflow: component.workflow, node_info: Dict[str, float]):
    """ FaaSFlow 的最长路径贪心编排 """
    
    # 每个组的函数详情
    # [(func_name_1, func_name_2, ...), (func_name_3, func_name_4, ...), ...]
    group_set: List[Tuple] = list()
    
    # 最长路径上的函数
    critical_path_functions: Set[str] = set()
    
    # 通过内存进行数据传输的函数
    write_to_mem_func: List[str] = []
    
    # 工作流初始化，并计算每个函数的入度
    in_degree_vec = init_graph(workflow, group_set, node_info)

    while True:
        
        # 当所有函数都在同一组时，直接结束
        if len(group_set) == 1:
            break

        # 拓扑遍历，计算到达每个函数的最长路径长度、前驱函数，以及路上的最大数据传输时间
        dist_vec, prev_vec = topo_search(workflow, in_degree_vec.copy(), group_set)
        
        # 找到最长路径的长度和终点函数名称
        crit_length, tmp_func_name = get_longest_dis(workflow, dist_vec)

        # 最长路径链
        # { func_name: [prev_name, max_trans_time] }
        crit_vec = dict()
        
        # 提取最长路径链 crit_vec
        while tmp_func_name not in workflow.start_functions:
            crit_vec[tmp_func_name] = prev_vec[tmp_func_name]
            tmp_func_name = prev_vec[tmp_func_name][0]
        
        # 按照数据传输时间降序排序
        crit_vec = sorted(crit_vec.items(), key=lambda c: c[1][1], reverse=True)
        # for k, v in crit_vec:
        #     print("crit_vec:", k, v)
        # return group_set, critical_path_functions
        
        # 将最长路径上的函数名保存 critical_path_functions 中
        critical_path_functions.clear()
        for k, v in crit_vec:
            critical_path_functions.add(k)
            critical_path_functions.add(v[0])

        # if can't merge every edge of this path, just break
        if not merge_path(crit_vec, group_set, workflow, write_to_mem_func, node_info):
            break
        
    return group_set, critical_path_functions

def get_output_type(workflow: component.workflow, func: component.function, group_set: List[Tuple]):
    """ 判断当前函数的输出数据存储类型 """
    
    not_in_same_group = False
    in_same_group = False
    for next_func_name in func.next:
        next_func = workflow.functions[next_func_name]
        next_func_group = find_group(next_func.name, group_set)
        if func.name not in next_func_group:
            not_in_same_group = True
        else:
            in_same_group = True
    
    if not_in_same_group and in_same_group:
        return 'DB+MEM'
    elif in_same_group:
        return 'MEM'
    else:
        return 'DB'

def get_max_flex_mem(workflow: component.workflow):
    """ 计算当前工作流的最大弹性内存量 """
    global max_flex_mem
    for func_name in workflow.functions:
        # virtual 开头的函数为虚拟节点，不参与内存计算
        if not func_name.startswith('virtual'):
            # RESERVED_MEM_PERCENTAGE 是保留的内存，不可弹性
            # nodes.mem_usage 是函数运行所必须的内存使用，不可弹性
            max_flex_mem += (1 - config.RESERVED_MEM_PERCENTAGE - workflow.functions[func_name].mem_usage) * config.CONTAINER_MEM * workflow.functions[func_name].split_ratio
    return max_flex_mem


def save_grouping_config(workflow: component.workflow, node_info: Dict[str, float], info_dict, info_raw_dict, critical_path_functions: Set[str]):
    """ 保存分组配置到数据库中 """
    
    repo = repository.Repository(workflow.workflow_name)
    repo.save_function_info(info_dict, workflow.workflow_name + '_function_info')
    repo.save_function_info(info_raw_dict, workflow.workflow_name + '_function_info_raw')
    repo.save_global_input(workflow.global_input, workflow.workflow_name + '_workflow_metadata')
    repo.save_start_functions(workflow.start_functions, workflow.workflow_name + '_workflow_metadata')
    repo.save_foreach_functions(workflow.foreach_functions, workflow.workflow_name + '_workflow_metadata')
    repo.save_merge_functions(workflow.merge_functions, workflow.workflow_name + '_workflow_metadata')
    repo.save_all_addrs(list(node_info.keys()), workflow.workflow_name + '_workflow_metadata')
    repo.save_critical_path_functions(critical_path_functions, workflow.workflow_name + '_workflow_metadata')


def get_grouping_config(workflow: component.workflow, node_info: Dict[str, float]):

    global max_flex_mem, group_ip

    # 计算当前工作流的最大弹性内存量，用来进行数据的局部缓存
    max_flex_mem = get_max_flex_mem(workflow)
    # print('max_flex_mem:', max_flex_mem / 1024 / 1024, 'MB\n')
    
    group_set, critical_path_functions = faasflow_grouping(workflow, node_info)
    print('group_ip:', group_ip, '\n')
    
    # 构建 function_info 和 function_info_raw
    ip_list = list(node_info.keys())
    function_info_dict = {}
    function_info_raw_dict = {}
    for func_name in workflow.functions:
        func = workflow.functions[func_name]
        
        # 获取当前函数的输出数据存储类型
        # "MEM+DB"、 "MEM"、"DB"
        to = get_output_type(workflow, func, group_set)
        
        ip = group_ip[find_group(func_name, group_set)]
        
        # 函数信息字典
        function_info = {'function_name': func.name, 'runtime': func.runtime, 'to': to, 'ip': ip,
                         'parent_cnt': workflow.parent_cnt[func.name], 'conditions': func.conditions}
        
        # 函数信息原始字典
        # 'to' 强制为 'DB';  'ip' 强制随机
        function_info_raw = {'function_name': func.name, 'runtime': func.runtime, 'to': 'DB', 'ip': ip_list[hash(func.name) % len(ip_list)],
                             'parent_cnt': workflow.parent_cnt[func.name], 'conditions': func.conditions}
        
        function_input = dict()
        function_input_raw = dict()
        for arg in func.input_files:
            function_input[arg] = {'size': func.input_files[arg]['size'],
                                   'function': func.input_files[arg]['function'],
                                   'parameter': func.input_files[arg]['parameter'],
                                   'type': func.input_files[arg]['type']}
            function_input_raw[arg] = {'size': func.input_files[arg]['size'],
                                       'function': func.input_files[arg]['function'],
                                       'parameter': func.input_files[arg]['parameter'],
                                       'type': func.input_files[arg]['type']}
        function_output = dict()
        function_output_raw = dict()
        for arg in func.output_files:
            function_output[arg] = {'size': func.output_files[arg]['size'], 'type': func.output_files[arg]['type']}
            function_output_raw[arg] = {'size': func.output_files[arg]['size'], 'type': func.output_files[arg]['type']}
        function_info['input'] = function_input
        function_info['output'] = function_output
        function_info['next'] = func.next
        function_info_raw['input'] = function_input_raw
        function_info_raw['output'] = function_output_raw
        function_info_raw['next'] = func.next
        function_info_dict[func_name] = function_info
        function_info_raw_dict[func_name] = function_info_raw
    
    # 若当前函数的直接后继函数中包含 virtual 函数，则需要将存储类型进行调整
    for func_name in workflow.functions:
        for next_func_name in workflow.functions[func_name].next:
            if next_func_name.startswith('virtual'):
                if function_info_dict[next_func_name]['to'] != function_info_dict[func_name]['to']:
                    function_info_dict[func_name]['to'] = 'DB+MEM'

    return node_info, function_info_dict, function_info_raw_dict, critical_path_functions

if __name__ == '__main__':
    if len(sys.argv) <= 1:
        print('usage: python3 grouping.py <workflow_name>, ...')

    
    # 保存各节点能运行的最大函数实例数
    # {节点 proxy ip: 最大函数实例数}
    node_info: Dict[str, float] = {}
    
    node_info_raw_yaml = yaml.load(open('node_info.yaml'), Loader=yaml.FullLoader)
    for node in node_info_raw_yaml['nodes']:
        node_info[node['worker_address']] = node['scale_limit'] * 0.8
        
    workflow_pool = sys.argv[1:]
    for workflow_name in workflow_pool:
        # 将对应的工作流解析为 component.workflow
        workflow = parse_yaml.parse(workflow_name)
        workflow.print()
        
        node_info, function_info, function_info_raw, critical_path_functions = get_grouping_config(workflow, node_info)
        save_grouping_config(workflow, node_info, function_info, function_info_raw, critical_path_functions)