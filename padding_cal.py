import networkx as nx
import parse_dot

def fill_align_num(G: nx.Graph, min_align):
    """为图中所有节点设置对齐属性"""
    for node in G.nodes:
        node_data = G.nodes[node]
        size = node_data.get('size', float('inf'))
        align_val = min(size, min_align)
        G.nodes[node]['align'] = align_val
    return G

def cal_get_padded_partition_size(G, partition):
    """
    计算分组内节点的最优内存布局

    参数:
        G: NetworkX图对象
        partition: 节点ID列表

    返回:
        total_size: 总大小（包括填充）
        max_align: 最大对齐要求
        layout_info: 包含每个节点的偏移、填充、大小等信息
    """
    if not partition:
        return 0, 0, []

    # 1. 收集分区中所有节点的信息（大小和对齐要求）
    nodes_info = []
    for node in partition:
        size = G.nodes[node]['size']
        align = G.nodes[node]['align']
        nodes_info.append((node, size, align))

    # 2. 按照对齐要求降序排序（最优排列）
    sorted_nodes = sorted(nodes_info, key=lambda x: x[2], reverse=True)

    # 3. 计算内存布局
    offset = 0
    max_align_req = max(align for _, _, align in sorted_nodes)
    layout_info = []

    for node_id, size, align in sorted_nodes:
        current_padding = (align - (offset % align)) % align
        layout_info.append({
            'name': G.nodes[node_id].get('name', node_id),
            'padding_before': current_padding,
            'size': size,
            'offset': offset + current_padding,
            'total_occupied': current_padding + size,
        })
        offset += current_padding + size

    # 4. 尾部填充
    tail_padding = (max_align_req - (offset % max_align_req)) % max_align_req
    layout_info.append({
        'name': '__tail_padding__',
        'padding_before': tail_padding,
        'size': 0,
        'offset': offset,
        'total_occupied': tail_padding,
    })
    total_size = offset + tail_padding

    return total_size, max_align_req, layout_info

def get_cur_size(G, partition):
    """
    计算两层结构的内存布局

    参数:
        G: NetworkX图对象
        partition: 节点ID列表

    返回:
        total_size: 总大小（包括所有填充）
        layout_details: 布局详情
    """
    if not partition:
        return 0, []

    group_A = []  # 结构体成员节点（struct不为None或'unknown'）
    group_B = []  # 非结构体成员节点

    for node in partition:
        struct_value = G.nodes[node].get('struct', 'unknown')
        if struct_value is None or struct_value == 'unknown':
            group_B.append(node)
        else:
            group_A.append(node)

    layout_details = []

    # 处理结构体 A 组
    if group_A:
        a_size, a_align, a_layout = cal_get_padded_partition_size(G, group_A)

        layout_details.append({
            'group': 'Group A (struct)',
            'layout': a_layout,
            'total_size': a_size,
        })

        # 创建代表A组结构体的新节点
        struct_node = f"Group A (struct)"  # 生成唯一节点ID
        G.add_node(struct_node, size=a_size, align=a_align, struct='grouped')

        # 将新节点添加到B组
        group_B.append(struct_node)

    # 处理 B 组
    if group_B:
        b_size, b_align, b_layout = cal_get_padded_partition_size(G, group_B)

        # 检查最后一个 layout 项是否是尾部填充
        tail_padding = 0
        if b_layout and b_layout[-1]['name'] == '__tail_padding__':
            tail_padding = b_layout[-1]['padding_before']

        # 去除尾部填充后的实际有效大小
        effective_b_size = b_size - tail_padding

        layout_details.append({
            'group': 'Group B (non-struct)',
            'layout': b_layout,
            'total_size': b_size,
            'effective_size': effective_b_size, 
        })
    else:
        effective_b_size = 0

    return effective_b_size, layout_details

if __name__ == "__main__":
    file_path = "D:\\graduate\\benchmark\\HuaWei\\new_job_10_variable_access_graph.dot"
    n = 1.2  # 同一结构体内部边的权重乘数

    # 解析图文件
    G = parse_dot.parse_dot_to_networkx(file_path, n)

    # 设置节点对齐属性
    G = fill_align_num(G, 20)
