import networkx as nx
from typing import List, Dict, Optional, Tuple
import numpy as np
from collections import defaultdict
from ortools.sat.python import cp_model
import time
from tqdm import tqdm
from typing import List, Dict, Set, Tuple
from collections import defaultdict
from parse_dot import parse_dot_to_networkx
from padding_cal import fill_align_num
import output_file as of

def create_weight_matrix(G, nodes, weight_attr):
    """
    为给定节点列表创建权重邻接矩阵
    
    Parameters:
    - G: NetworkX图对象
    - nodes: 节点列表
    - weight_attr: 边权重属性名
    
    Returns:
    - weight_matrix: 邻接矩阵
    """
    n = len(nodes)
    weight_matrix = [[0.0] * n for _ in range(n)]
    
    # 创建节点到索引的映射
    node_to_idx = {node: i for i, node in enumerate(nodes)}
    
    # 填充权重矩阵
    for i, node_u in enumerate(nodes):
        for j, node_v in enumerate(nodes):
            if i != j and G.has_edge(node_u, node_v):
                weight_matrix[i][j] = G[node_u][node_v].get(weight_attr, 0.0)
    
    return weight_matrix

def SWCalg(nodes: List[int], weight_matrix, node_sizes: List[int], capacity_L: int) -> List[int]:
    """
    Optimized Frontier-DP algorithm with:
    1. Bitmask compression for state representation (when frontier ≤ 64 nodes)
    2. Expression caching for frontier calculations
    3. Bucket pruning strategy (group states by capacity)
    
    Parameters:
    nodes: List of node identifiers
    weight_matrix: 2D matrix of edge weights
    node_sizes: List of node sizes/capacities
    capacity_L: Total knapsack capacity
    
    Returns:
    List of selected nodes in the optimal solution
    """
    n = len(nodes)
    if n == 0:
        return []
    
    # 节点映射：将节点映射到连续小整数
    node_to_idx = {node: i for i, node in enumerate(nodes)}
    idx_to_node = {i: node for i, node in enumerate(nodes)}
    n_count = len(nodes)

    # 安全权重获取
    def safe_get_weight(u, v):
        try:
            if hasattr(weight_matrix, '__getitem__'):
                if u < len(weight_matrix) and v < len(weight_matrix[u] if hasattr(weight_matrix[u], '__len__') else []):
                    return weight_matrix[u][v]
            return 0
        except:
            return 0

    # 预计算图结构
    max_node = max(nodes) if nodes else 0
    adj_list = defaultdict(list)
    future_neighbors = defaultdict(list)
    max_future_neighbor = {}
    weight_cache = {}
    
    # 一次性构建所有数据结构
    for u in nodes:
        for v in nodes:
            weight = safe_get_weight(u, v)
            if weight != 0:
                adj_list[u].append(v)
                if v > u:
                    future_neighbors[u].append(v)
                weight_cache[(u, v)] = weight
        # 计算最大未来邻居
        if future_neighbors[u]:
            max_future_neighbor[u] = max(future_neighbors[u])
        else:
            max_future_neighbor[u] = -1

    # 状态管理
    dp_states = {}
    initial_state = (capacity_L, 0)  # (remaining_capacity, bitmask_assignment)
    dp_states[initial_state] = (0, set())  # (value, selected_nodes)
    
    # 为每个节点缓存边界计算表达式
    frontier_expr_cache = {}
    
    # 按节点顺序处理
    for v_idx, v in enumerate(nodes):
        new_dp_states = {}
        
        # 预计算当前节点的边界节点（如果未缓存）
        if v not in frontier_expr_cache:
            # 仅包含比v小且仍有未来邻居的节点
            frontier_nodes = [u for u in nodes if u < v and v < max_future_neighbor[u]]
            frontier_expr_cache[v] = {
                'frontier': frontier_nodes,
                'mask_mapping': {u: (1 << i) for i, u in enumerate(frontier_nodes)}
            }
        
        cache_data = frontier_expr_cache[v]
        frontier = cache_data['frontier']
        mask_mapping = cache_data['mask_mapping']
        use_bitmask = len(frontier) <= 64  # 仅在边界≤64节点时使用位掩码
        
        # 计算新边界（包含v）
        new_frontier = [u for u in nodes if u <= v and v < max_future_neighbor[u]]
        
        for state_key, (current_value, selected_nodes) in dp_states.items():
            remaining_capacity, state_mask = state_key
            
            # 重构边界分配（仅用于计算需要）
            if not use_bitmask or len(frontier) == 0:
                frontier_assignment = tuple()
            else:
                frontier_assignment = tuple(
                    1 if (state_mask & mask_mapping[u]) != 0 else 0 
                    for u in frontier
                )
            
            # SKIP分支：不选择当前节点
            skip_key = (remaining_capacity, 
                        bitmask_from_assignment(new_frontier, selected_nodes, use_bitmask))
            
            if skip_key not in new_dp_states or new_dp_states[skip_key][0] < current_value:
                new_dp_states[skip_key] = (current_value, selected_nodes)
            
            # TAKE分支：选择当前节点
            if remaining_capacity >= node_sizes[v]:
                # 计算价值增量
                value_increment = 0
                for u in selected_nodes:
                    value_increment += weight_cache.get((u, v), 0)
                
                take_value = current_value + value_increment
                take_selected = selected_nodes | {v}
                
                take_capacity = remaining_capacity - node_sizes[v]
                take_key = (take_capacity, 
                            bitmask_from_assignment(new_frontier, take_selected, use_bitmask))
                
                if take_key not in new_dp_states or new_dp_states[take_key][0] < take_value:
                    new_dp_states[take_key] = (take_value, take_selected)
        
        # 桶剪枝优化：按容量分组保留最优状态
        if len(new_dp_states) > 6000:
            pruned_states = {}
            bucket_size = max(2, capacity_L // 20)  # 动态桶大小
            state_buckets = defaultdict(list)
            
            # 按剩余容量分组
            for state_key, state_value in new_dp_states.items():
                cap, _ = state_key
                bucket_id = cap // bucket_size
                state_buckets[bucket_id].append((state_key, state_value))
            
            # 每个桶保留价值最高的100个状态
            for bucket in state_buckets.values():
                sorted_bucket = sorted(bucket, key=lambda x: x[1][0], reverse=True)[:100]
                for state in sorted_bucket:
                    pruned_states[state[0]] = state[1]
            
            dp_states = pruned_states
        else:
            dp_states = new_dp_states

    # 寻找最优解
    if not dp_states:
        return []
    
    best_value = -1
    best_nodes = set()
    
    for state_key, (value, selected_nodes) in dp_states.items():
        if value > best_value:
            best_value = value
            best_nodes = selected_nodes
    
    return list(best_nodes)

def bitmask_from_assignment(frontier: List[int], selected_set: Set[int], use_bitmask: bool) -> int:
    """Convert frontier assignment to bitmask"""
    if not use_bitmask or len(frontier) == 0:
        return 0
    
    mask = 0
    for i, node in enumerate(frontier):
        if node in selected_set:
            mask |= (1 << i)
    return mask

def dynamic_programming_with_sizes(A, B, weight_matrix, node_sizes, capacity_L):
    """
    正确的DP实现：最大化子集内部边权重总和
    
    NP-hard问题，对于小规模用枚举，大规模用近似算法
    """
    nodes = A + B
    n = len(nodes)
    
    if n == 0:
        return []
    
    #print("  -> DP求解：候选节点 {} (总共{}个)".format(nodes, n))
    
    # 对于小规模问题，使用精确枚举
    # if n <= 20:  # 2^14 种组合，可以接受
    return SWCalg(nodes, weight_matrix, node_sizes, capacity_L)

def exact_enumeration_ilp(nodes, weight_matrix, node_sizes, capacity_L):
    """使用OR-Tools CP-SAT求解器的精确求解版本"""
    #print(f"  -> 使用OR-Tools CP-SAT求解器：{len(nodes)}节点，容量{capacity_L}")
    
    model = cp_model.CpModel()
    
    # 决策变量：每个节点是否被选择
    x = {node: model.NewBoolVar(f'x_{node}') for node in nodes}
    
    # 容量约束
    model.Add(sum(x[node] * int(node_sizes[node]) for node in nodes) <= int(capacity_L))
    
    # 目标函数：最大化边权重总和
    objective_terms = []
    for i, node_i in enumerate(nodes):
        for j, node_j in enumerate(nodes):
            if i < j and weight_matrix[node_i][node_j] > 0:
                edge_var = model.NewBoolVar(f'edge_{node_i}_{node_j}')
                model.Add(edge_var <= x[node_i])
                model.Add(edge_var <= x[node_j])
                model.Add(edge_var >= x[node_i] + x[node_j] - 1)
                objective_terms.append(edge_var * int(weight_matrix[node_i][node_j]))
    
    if objective_terms:
        model.Maximize(sum(objective_terms))
    
    # 求解
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 300.0
    solver.parameters.log_search_progress = False
    
    start_time = time.time()
    status = solver.Solve(model)
    solve_time = time.time() - start_time
    
    #print(f"  -> CP-SAT求解时间: {solve_time:.4f}秒")
    
    if status in [cp_model.OPTIMAL, cp_model.FEASIBLE]:
        selected_nodes = [node for node in nodes if solver.Value(x[node]) == 1]
        return selected_nodes
    else:
        #print(f"  -> 求解失败：{solver.StatusName(status)}")
        return []
    
def calculate_subset_internal_weight(subset_nodes, weight_matrix):
    """
    计算节点子集内部所有边的权重总和
    """
    total_weight = 0.0
    for i in range(len(subset_nodes)):
        for j in range(i + 1, len(subset_nodes)):
            node_u = subset_nodes[i]
            node_v = subset_nodes[j]
            total_weight += weight_matrix[node_u][node_v]
    return total_weight

def apply_dp_to_merge(G, nodes_A, nodes_B, size_attr, weight_attr, capacity_L):
    """
    应用支持节点大小的DP算法来合并两个内存行
    """
    # 获取所有候选节点
    all_candidates = nodes_A + nodes_B
    
    # 为候选节点创建连续的索引映射
    node_to_new_idx = {node: i for i, node in enumerate(all_candidates)}
    
    # 转换节点列表为索引列表
    A_indices = [node_to_new_idx[node] for node in nodes_A]
    B_indices = [node_to_new_idx[node] for node in nodes_B]
    
    # 创建权重矩阵
    weight_matrix = create_weight_matrix(G, all_candidates, weight_attr)
    
    # 创建节点大小映射
    node_sizes = {}
    for i, node in enumerate(all_candidates):
        node_sizes[i] = G.nodes[node].get(size_attr, 1.0)
    
    # 调用支持节点大小的DP算法
    optimal_indices = dynamic_programming_with_sizes(A_indices, B_indices, weight_matrix, node_sizes, capacity_L)
    
    # 将索引转换回原始节点
    optimal_subset = [all_candidates[idx] for idx in optimal_indices]
    
    # 验证结果（调试用）
    total_size = sum(G.nodes[node].get(size_attr, 1.0) for node in optimal_subset)
    #print("  -> DP选择的子集 {} 总大小 {:.1f}".format(optimal_subset, total_size))
    
    return optimal_subset

def tree_heuristic(G: nx.Graph,
                   size_attr: str = 'size',
                   weight_attr: str = 'weight',
                   L: float = 64) -> dict:
    """
    Tree-based heuristic with Dynamic Programming + final greedy merge

    Parameters:
    - G: nx.Graph - 数据流图
    - size_attr: str - 节点大小属性名
    - weight_attr: str - 边权重属性名  
    - L: float - 分组最大容量 (M_L)

    Returns:
    - partitions: dict - 分区结果，如 {0: [n1,n2], 1: [n3], ...}
    """
    # Step 1: Initialization - 每个节点单独成一行
    nodes = list(G.nodes())
    if not nodes:
        return {}

    memory_lines = {}    # node -> line_id
    lines = {}           # line_id -> [nodes]
    for i, node in enumerate(nodes):
        memory_lines[node] = i
        lines[i] = [node]

    # Step 2: 按权重降序排列所有正权重边
    edges = [
        (u, v, data.get(weight_attr, 0.0))
        for u, v, data in G.edges(data=True)
        if data.get(weight_attr, 0.0) > 0
    ]
    edges.sort(key=lambda x: x[2], reverse=True)

    # Step 3: 遍历每条边，先尝试直接合并，否则调用 DP
    for edge_count, (u, v, w) in enumerate(tqdm(edges, desc="处理进度"), start=1):
        line_u = memory_lines.get(u)
        line_v = memory_lines.get(v)
        if line_u is None or line_v is None or line_u == line_v:
            continue
        if line_u not in lines or line_v not in lines:
            continue

        nodes_u, nodes_v = lines[line_u], lines[line_v]
        size_u = sum(G.nodes[n].get(size_attr, 1.0) for n in nodes_u)
        size_v = sum(G.nodes[n].get(size_attr, 1.0) for n in nodes_v)

        # 如果容量允许就直接合并
        if size_u + size_v <= L:
            merged = nodes_u + nodes_v
            lines[line_u] = merged
            for n in nodes_v:
                memory_lines[n] = line_u
            del lines[line_v]

        else:
            # 容量超限时调用 DP 子过程
            optimal_subset = apply_dp_to_merge(
                G, nodes_u, nodes_v, size_attr, weight_attr, L
            )
            if not optimal_subset:
                continue

            # 把最优子集单独成一行
            new_id = max(lines.keys()) + 1
            lines[new_id] = optimal_subset
            for n in optimal_subset:
                memory_lines[n] = new_id

            # 把剩余的分别放回原来的两行
            sel = set(optimal_subset)
            rem_u = [n for n in nodes_u if n not in sel]
            rem_v = [n for n in nodes_v if n not in sel]

            if rem_u:
                lines[line_u] = rem_u
            else:
                del lines[line_u]
            if rem_v:
                lines[line_v] = rem_v
            else:
                del lines[line_v]

    # Step 3.5: 对剩下未填满的行做一次贪心合并
    merged = True
    while merged:
        merged = False
        # 构造 (line_id, nodes, total_size) 列表
        info = [
            (lid, nlist, sum(G.nodes[n].get(size_attr, 1.0) for n in nlist))
            for lid, nlist in lines.items()
        ]
        # 尝试任意一对合并
        for i in range(len(info)):
            lid_u, nodes_u, size_u = info[i]
            for j in range(i+1, len(info)):
                lid_v, nodes_v, size_v = info[j]
                if size_u + size_v <= L:
                    # 合并 v 到 u
                    combined = nodes_u + nodes_v
                    lines[lid_u] = combined
                    for n in nodes_v:
                        memory_lines[n] = lid_u
                    del lines[lid_v]
                    merged = True
                    break
            if merged:
                break

    # Step 4: 构造输出 partitions
    partitions = {}
    pid = 0
    for _, nlist in lines.items():
        if nlist:
            partitions[pid] = list(nlist)
            pid += 1

    return partitions

def create_test_graph():
    """创建测试图"""
    G = nx.Graph()
    
    # 添加节点
    nodes_data = [
        (0, {'size': 10}), (1, {'size': 15}), (2, {'size': 20}),
        (3, {'size': 25}), (4, {'size': 30}), (5, {'size': 12})
    ]
    G.add_nodes_from(nodes_data)
    
    # 添加边
    edges_data = [
        (0, 1, {'weight': 5.0}), (1, 2, {'weight': 8.0}),
        (2, 3, {'weight': 3.0}), (3, 4, {'weight': 7.0}),
        (4, 5, {'weight': 2.0}), (0, 3, {'weight': 6.0}),
        (1, 4, {'weight': 4.0})
    ]
    G.add_edges_from(edges_data)
    
    return G

def calculate_partition_weights(G, partitions, weight_attr='weight'):
    """
    计算所有分区内部边的权重和
    
    Parameters:
    - G: NetworkX图对象
    - partitions: 分区结果字典
    - weight_attr: 边权重属性名
    
    Returns:
    - total_weight: 所有分区内部边权重总和
    - partition_weights: 每个分区的内部边权重
    """
    total_weight = 0.0
    partition_weights = {}
    
    for partition_id, nodes_list in partitions.items():
        partition_weight = 0.0
        
        # 计算该分区内所有边的权重和
        for i in range(len(nodes_list)):
            for j in range(i + 1, len(nodes_list)):
                node_u = nodes_list[i]
                node_v = nodes_list[j]
                
                if G.has_edge(node_u, node_v):
                    edge_weight = G[node_u][node_v].get(weight_attr, 0.0)
                    partition_weight += edge_weight
        
        partition_weights[partition_id] = partition_weight
        total_weight += partition_weight
    
    return total_weight, partition_weights

def test_tree_heuristic():
    """测试函数"""
    G = create_test_graph()
    
    print("测试图信息:")
    print("节点数:", G.number_of_nodes())
    print("边数:", G.number_of_edges())
    
    print("\n节点及大小:")
    for node, data in G.nodes(data=True):
        print("节点 {}: 大小 = {}".format(node, data.get('size', 'N/A')))
    
    print("\n边及权重:")
    for u, v, data in G.edges(data=True):
        print("边 ({}, {}): 权重 = {}".format(u, v, data.get('weight', 'N/A')))
    
    # 运行算法
    partitions = tree_heuristic(G, size_attr='size', weight_attr='weight', L=100)
    
    print("\n分区结果 (容量限制 L=50):")
    for partition_id, nodes_list in partitions.items():
        total_size = sum(G.nodes[node]['size'] for node in nodes_list)
        print("分区 {}: 节点 {}, 总大小 = {}".format(partition_id, nodes_list, total_size))
    
    # 计算分区内部边权重和
    total_weight, partition_weights = calculate_partition_weights(G, partitions, weight_attr='weight')
    
    print("\n分区内部边权重:")
    for partition_id, weight in partition_weights.items():
        print("分区 {} 内部边权重和: {:.1f}".format(partition_id, weight))
    
    print("\n总目标函数值 (所有分区内部边权重总和): {:.1f}".format(total_weight))
    
    return partitions

if __name__ == "__main__":
    struct_name = 'section_path_id_3'
    # 设置你的 .dot 文件路径 和 权重乘数 n
    file_path = "./output/pattern-dot/section_path_id_3.path_id_3.dot" 
    n = 1.2  # 同一结构体内部边的权重乘数
    # 解析 DOT 文件构建图
    G = parse_dot_to_networkx(file_path, n)
    G = fill_align_num(G, 20)
    # 运行算法
    partitions = tree_heuristic(G, size_attr='size', weight_attr='weight', L=64)
    # 计算分区内部边权重和
    total_weight, partition_weights = calculate_partition_weights(G, partitions, weight_attr='weight')
    
    # Create a list of tuples (partition_id, weight, elements)
    partition_data = [
        (partition_weights[partition_id], partitions[partition_id])
        for partition_id in partition_weights
    ]
    sorted_partitions = sorted(partition_data, key=lambda x: x[0], reverse=True)
    
    sorted_partition_weights = {index: weight for index, (weight, _) in enumerate(sorted_partitions)}
    sorted_partitions_dict = {index: elements for index, (_, elements) in enumerate(sorted_partitions)}

    of.export_to_file(sorted_partitions_dict, f"./output/nested-fields/{struct_name}/partitions.json")
    of.export_to_file(sorted_partition_weights, f"./output/nested-fields/{struct_name}/partition_weights.json")
    