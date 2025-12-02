import re
import networkx as nx
import pydot
import os
import pickle


def parse_dot_to_networkx(file_path, n):
    """
    解析DOT文件并生成带权重的networkx图

    参数:
    file_path (str): DOT文件路径
    n (float/int): 结构体内部边的权重乘数

    返回:
    networkx.DiGraph: 带节点size和边weight属性的有向图
    """
    # 读取DOT文件
    graphs = pydot.graph_from_dot_file(file_path)
    dot_graph = graphs[0]

    # 初始化networkx有向图
    G = nx.Graph()

    # 预编译正则表达式用于提取结构体名称
    struct_pattern = re.compile(r'Struct\s(\w+).')

    # 节点处理：记录结构体信息并添加节点属性
    node_struct = {}
    for node in dot_graph.get_nodes():
        node_name = node.get_name().strip('"')
        label = node.get("label")
        type = node.get("type")

        # 提取结构体名称
        struct_match = struct_pattern.search(label)
        struct_name = struct_match.group(1) if struct_match else None

        # 记录节点所属结构体
        node_struct[node_name] = struct_name

        # 添加节点到图并设置size属性
        size = int(node.get("size").strip('"'))
        G.add_node(node_name, size=size, type=type, struct=struct_name, label=label, name=node_name)

    # 边处理：根据结构体关系调整权重
    for edge in dot_graph.get_edges():
        src = edge.get_source().strip('"')
        dst = edge.get_destination().strip('"')

        # 解析原始权重值
        raw_weight = edge.get("weight")
        weight = float(raw_weight.strip('"'))  # 去掉双引号后再转成 float

        # 如果是同一结构体的成员则应用乘数
        if node_struct[src] and node_struct[src] == node_struct[dst]:
            weight *= n

        # 添加边到图并设置weight属性
        G.add_edge(src, dst, weight=weight)
        
    # 将字符串节点名转换为整数，同时以 0 为起点
    mapping = {n: str(int(n) - 1) for n in G.nodes}
    G = nx.relabel_nodes(G, mapping, copy=True)

    return G

if __name__ == "__main__":
    # # 设置你的 .dot 文件路径 和 权重乘数 n
    # file_path = "D:\\graduate\\benchmark\\HuaWei\\new_job_10_variable_access_graph.dot"  # 替换为你的实际文件路径
    # n = 1.2  # 同一结构体内部边的权重乘数

    # # 解析 DOT 文件构建图
    # G = parse_dot_to_networkx(file_path, n)
    # G.dump()

    folder_path = "D:\\graduate\\codeProgram\\HUAWEIProject\\DFG-ReGroupStruct-Tool\\output\\pattern-dot\\section_path_id_31.path_id_31"
    n = 1.2
    pkl_folder_path = f"{folder_path}\\pkl-mutli-thread"
    # for filename in os.listdir(folder_path):
    #     file_path = os.path.join(folder_path, filename)
    #     pkl_path = os.path.join(pkl_folder_path, f"{filename}.pkl")
    #     G = parse_dot_to_networkx(file_path, n)
    #     with open(pkl_path, "wb") as f:
    #         pickle.dump(G, f)

    pkl_path = os.path.join(pkl_folder_path, "0.pkl")
    # 打开文件并加载
    with open(pkl_path, 'rb') as f:  # 'rb'表示以二进制方式读取
        G = pickle.load(f)
    G = G.subgraph(i for i in list(G.nodes) if G.nodes[i]['type'] == 'v')
    weight_var = sum(d['weight'] for u, v, d in G.edges(data=True))
    print(weight_var)
