import json
import copy
import re
from typing import Dict, List, Any, Tuple
import networkx as nx
import pydot
import output_file as of

class StructReorganizer:
    def __init__(self, struct_data: Dict, dot_file_path: str = None, partitions: Dict[int, List[int]] = None, dataflow_graph: nx.Graph = None):
        """初始化结构体重组器"""
        self.struct_data = struct_data
        self.partitions = partitions or {}
        if dot_file_path:
            try:
                self.dataflow_graph = self.parse_dot_to_networkx(dot_file_path)
            except Exception as e:
                print(f"错误：解析DOT文件 '{dot_file_path}' 失败。错误详情: {e}")
                self.dataflow_graph = nx.Graph()
        elif dataflow_graph:
            self.dataflow_graph = dataflow_graph
        else:
            self.dataflow_graph = nx.Graph()
        
        # 创建节点编号 <-> 标签的双向映射（注意不要偏移）
        self.node_id_to_label = {}
        self.label_to_node_id = {}
        # 创建节点编号到其所在分区的映射，用于排序
        self.node_id_to_partition = {}
        self.partitions_set_label= set()
        self.node_position_map = {}
    
        for node_name in self.dataflow_graph.nodes():
            node_data = self.dataflow_graph.nodes[node_name]
            try:
                node_id = int(node_name) - 1
                label = node_data.get('label', node_name).replace('"', '')
                self.node_id_to_label[node_id] = label
                self.label_to_node_id[label] = node_id
            except (ValueError, TypeError):
                continue
    
        for p_id, nodes in self.partitions.items():
            for node_id in nodes:
                self.node_id_to_partition[int(node_id)] = int(p_id)
                self.partitions_set_label.add(self.node_id_to_label[int(node_id)])  

        for partition_id, nodes_in_order in self.partitions.items():
            for index, node_id in enumerate(nodes_in_order):
                self.node_position_map[int(node_id)] = index
    
    def parse_dot_to_networkx(self, file_path: str) -> nx.Graph:
        """解析DOT文件 (简化版)"""
        (graph,) = pydot.graph_from_dot_file(file_path)
        G = nx.Graph()
        for node in graph.get_nodes():
            node_name = node.get_name()
            if not node_name or node_name in ('graph', 'node', 'edge'): continue
            G.add_node(node_name, label=node.get('label') or node_name, size=node.get("size") or 1)
        return G
    
    def get_all_leaves_under_field(self, field: Dict, current_path: List[str]) -> List[Tuple[Dict, List[str]]]:
        """递归获取一个字段下的所有叶子节点及其路径"""
        leaves = []
        if 'nested_structure' in field and field['nested_structure'] and field['nested_structure'].get('fields'):
            for sub_field in field['nested_structure']['fields']:
                leaves.extend(self.get_all_leaves_under_field(sub_field, current_path + [sub_field['name']]))
        else:
            # 这是一个叶子节点
            leaves.append((field, current_path))
        return leaves
    
    def is_array_field(self, field: Dict) -> bool:
        """判断字段是否是数组"""
        return field.get('count') is not None
    
    def calculate_offset(self, fields: List[Dict], base_address: int = 0) -> List[Dict]:
        """计算字段的新偏移量和绝对地址"""
        current_offset = 0
        for field in fields:
            field['offset'] = current_offset
            field['absolute_address'] = base_address + current_offset
            current_offset += field.get('size', 0)
        return fields
    
    def build_label_from_path(self, path: List[str], start_index: int = 2) -> str:
        """从路径拼接出 DFG 标签，默认从 ['section_path_id_31','path_id_31', ...] 的第3个元素开始"""
        return '.'.join(path[start_index:])
    
    def prune_and_collect(self, field: Dict, current_path: List[str]) -> Tuple[Any, List[Tuple[Dict, List[str], int]]]:
        """
        剪枝并收集：如果叶子在DFG中，移除该叶子并收集；
        如果结构被剪空，则溶解（返回 None）；
        返回 (剪枝后的字段或 None, 被抽取的叶子列表[ (leaf, path, node_id) ] )
        """
        extracted: List[Tuple[Dict, List[str], int]] = []
    
        # 数组按整体保留（如需支持数组元素内部抽取，再扩展这里的逻辑）
        if self.is_array_field(field):
            return field, extracted
    
        nested = field.get('nested_structure')
        if nested and nested.get('fields'):
            new_children = []
            for sub in nested['fields']:
                pruned_child, ex = self.prune_and_collect(sub, current_path + [sub['name']])
                extracted.extend(ex)
                if pruned_child is not None:
                    new_children.append(pruned_child)
    
            if not new_children:
                # 被剪空则溶解
                return None, extracted
    
            nested['fields'] = new_children
            return field, extracted
        else:
            # 叶子：判断是否在 DFG
            label = self.build_label_from_path(current_path)
            if label in self.partitions_set_label:
                node_id = self.label_to_node_id[label]
                extracted.append((field, current_path, node_id))
                return None, extracted
            else:
                return field, extracted
    
    def recalc_offsets_and_sizes(self, fields: List[Dict], base_address: int) -> int:
        """
        递归为一组字段重算 offset/absolute_address/size。
        返回这组字段的总大小。
        - 普通结构：size = 子字段总和
        - 数组（有元素结构）：size = 元素大小 * count
        - 数组（无元素结构信息）：保留原 size 为总大小（不对 count 乘法）
        """
        current_offset = 0
        for f in fields:
            f['offset'] = current_offset
            f['absolute_address'] = base_address + current_offset
    
            nested = f.get('nested_structure')
            has_nested_fields = nested and nested.get('fields')
    
            if self.is_array_field(f):
                if has_nested_fields:
                    # 重算数组“单个元素”的布局与大小
                    elem_base = f['absolute_address']
                    elem_size = self.recalc_offsets_and_sizes(nested['fields'], elem_base)
                    nested['size'] = elem_size
                    nested['base_address'] = elem_base
                    f['size'] = elem_size * f['count']
                    current_offset += f['size']
                else:
                    # 不知道元素结构，保留既有总 size
                    current_offset += f.get('size', 0)
            elif has_nested_fields:
                child_base = f['absolute_address']
                child_size = self.recalc_offsets_and_sizes(nested['fields'], child_base)
                nested['size'] = child_size
                nested['base_address'] = child_base
                f['size'] = child_size
                current_offset += child_size
            else:
                current_offset += f.get('size', 0)
    
        return current_offset
    
    def update_parent_sizes(self, struct_data: Dict, root_name: str):
        """自底向上更新所有父结构的大小，数组仅在有子结构时乘 count"""
        root = struct_data[root_name]
    
        def calc(node: Dict) -> int:
            nested = node.get('nested_structure')
            if nested and nested.get('fields'):
                total = 0
                for child in nested['fields']:
                    total += calc(child)
                nested['size'] = total
                if node.get('count') is not None:
                    node['size'] = total * node['count']
                else:
                    node['size'] = total
                return node['size']
            else:
                return node.get('size', 0)
    
        calc(root)
    
    def reorganize_hybrid(self, target_struct_name: str = "section_path_id_31") -> Dict:
        """
        混合重构：
        - 把 DFG 中的叶子节点抽出并平铺到目标结构顶层（按分区/节点排序）；
        - 原始结构中对应叶子被溶解（从原位移除），剪空的中间结构也被溶解；
        - 递归重算偏移与 size；数组按规则处理。
        """
        new_struct_data = copy.deepcopy(self.struct_data)
    
        try:
            root_struct = new_struct_data[target_struct_name]
            path_id_field = root_struct['nested_structure']['fields'][0]
            target_nested_struct = path_id_field['nested_structure']
            original_fields = target_nested_struct.get('fields', [])
            base_address = target_nested_struct.get('base_address', 0)
            parent_path = target_nested_struct.get('path', [])
        except (KeyError, IndexError) as e:
            print(f"错误: 无法定位到目标结构。错误: {e}")
            return self.struct_data
    
        # 2) 剪枝并收集 DFG 叶子
        pruned_fields: List[Dict] = []
        extracted_leaves: List[Tuple[Dict, List[str], int]] = []
        for field in original_fields:
            pruned, ex = self.prune_and_collect(field, parent_path + [field['name']])
            if pruned is not None:
                pruned_fields.append(pruned)
            extracted_leaves.extend(ex)
    
        # 3) 对抽取的叶子按 (分区, 节点ID) 排序
        extracted_leaves.sort(key=lambda x: (
            self.node_id_to_partition.get(x[2], 999),  # 主排序键：分区ID
            self.node_position_map.get(x[2], float('inf'))  # 次排序键：节点在分区内的位置
        ))
    
        # 4) 构造平铺字段
        flattened_fields: List[Dict] = []
        for leaf_field, path, node_id in extracted_leaves:
            label = self.node_id_to_label.get(node_id, self.build_label_from_path(path))
            flattened_fields.append({
                "name": label,
                "type": leaf_field.get('type', 'unknown'),
                "size": leaf_field.get('size', 0),
                "count": None,
                "nested_structure": None,
                "path": parent_path + [label]
            })
    
        # 5) 最终字段：平铺 + 剪枝后剩余
        final_fields = flattened_fields + pruned_fields
        target_nested_struct['fields'] = final_fields
    
        # 6) 递归重算偏移和大小（从 path_id_32 起）
        total_size = self.recalc_offsets_and_sizes(final_fields, base_address)
        target_nested_struct['size'] = total_size
    
        # 7) 自底向上更新父级 size（包括数组乘法）
        self.update_parent_sizes(new_struct_data, target_struct_name)
        
        return new_struct_data
    
    def reorganize_struct(self, target_struct_name: str = "section_path_id_31") -> Dict:
        """重组结构体的总入口点"""
        print("开始执行混合模式重组（平铺DFG成员，溶解原位叶子，递归更新偏移/size）...")
        return self.reorganize_hybrid(target_struct_name)
    
def parse_partitions_from_print():
    """
    从打印数据中解析回partitions字典
    """
    print_data = """
    分区 0: 节点 [5, 6, 29, 13, 28, 25, 41, 16, 21, 23, 39, 48, 49, 35, 42, 40, 44, 43, 45, 7, 8], 总大小 = 64
    """

    partitions = {}
    
    # 按行分割数据
    lines = print_data.strip().split('\n')
    
    for line in lines:
        if line.strip() and '分区' in line:
            # 解析每一行
            # 格式: 分区 X: 节点 [node1, node2, ...], 总大小 = Y
            
            # 提取分区ID
            partition_id = int(line.split(':')[0].split('分区')[1].strip())
            
            # 提取节点列表部分
            nodes_part = line.split('节点')[1].split(', 总大小')[0].strip()
            
            # 去掉方括号并分割节点
            nodes_str = nodes_part.strip('[]')
            nodes_list = [int(node.strip()) for node in nodes_str.split(',')]
            
            partitions[partition_id] = nodes_list
    
    return partitions

def main():
    struct_name = "section_path_id_3"
    dot_file = "./output/pattern-dot/section_path_id_3.path_id_3.dot"
    all_struct_file = "./output/resolved_static_table.json"
    struct_file = f"./output/nested-fields/{struct_name}/struct.json"
    partitions_file = f"./output/nested-fields/{struct_name}/partitions.json"
    output_file = f"./output/nested-fields/{struct_name}/new_struct_hybrid.json"
    struct_data = of.parse_json_file(all_struct_file).get(struct_name, None)
    if struct_data:
        struct_data = {struct_name: struct_data}
        of.export_to_file(struct_data, struct_file)
        reorganizer = StructReorganizer(
            struct_data=struct_data, 
            dot_file_path=dot_file, 
            partitions=of.parse_json_file(partitions_file)
        )
    
        new_struct = reorganizer.reorganize_struct(struct_name)
        of.export_to_file(new_struct, output_file)
        partitions_node = {pid: [reorganizer.node_id_to_label[nid] for nid in node_list] for pid, node_list in reorganizer.partitions.items()}
        of.export_to_file(partitions_node, f"./output/nested-fields/{struct_name}/partitions_node.json")
    else:
        print(f"解析的结构体不存在")

if __name__ == "__main__":
    main()