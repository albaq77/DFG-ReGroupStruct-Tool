from output_file import parse_json_file, mkdir_outpath
import re
from collections import defaultdict, Counter
import networkx as nx
from typing import Dict, List, Tuple, Set

class StructDataFlowGraphGenerator:
    def __init__(self):
        self.node_counter = 0
        self.node_mapping = {}
        
    def parse_path(self, path: str) -> Tuple[str, int, str]:
        """
        解析路径，返回结构体变量名、INDEX层数、字段路径
        例: "section_path_id_278.path_id_278[INDEX].path_id_200.path_id_202"
        返回: ("section_path_id_278.path_id_278", 1, "path_id_200.path_id_202")
        """
        # 计算INDEX的数量
        index_count = path.count('[INDEX]')
        
        last_index_pos = path.rfind('[INDEX]')
        if last_index_pos == -1:
            # 没有INDEX，整个路径都是结构体变量名
            return path, 0, ""
            
        struct_var = path[:last_index_pos]
        field_path = path[last_index_pos + 7:]  # 7是"[INDEX]"的长度
        if field_path.startswith('.'):
            field_path = field_path[1:]
            
        return struct_var, index_count, field_path
    
    def get_node_id(self, node_name: str) -> int:
        """获取或创建节点ID"""
        if node_name not in self.node_mapping:
            self.node_mapping[node_name] = self.node_counter
            self.node_counter += 1
        return self.node_mapping[node_name]
    
    def group_patterns_by_struct(self, data: Dict) -> Dict[str, List]:
        """按结构体变量名分组patterns"""
        struct_groups = defaultdict(list)
        
        for key, value in data.items():
            patterns = value.get('pattern', None)
            if patterns == None:
                continue
            total_occurrences = value['total_occurrences']
            
            # 解析每个pattern中的路径
            parsed_patterns = []
            for pattern in patterns:
                struct_var, index_count, field_path = self.parse_path(pattern)
                parsed_patterns.append((struct_var, index_count, field_path, pattern))
            
            # 按结构体变量名和INDEX层数分组
            struct_index_groups = defaultdict(list)
            for struct_var, index_count, field_path, original_path in parsed_patterns:
                struct_index_groups[(struct_var, index_count)].append((field_path, original_path))
            
            # 为每个结构体变量创建条目
            for (struct_var, index_count), paths in struct_index_groups.items():
                struct_groups[struct_var].append({
                    'index_count': index_count,
                    'field_paths': [path[0] for path in paths],
                    'original_paths': [path[1] for path in paths],
                    'total_occurrences': total_occurrences
                })
        
        return dict(struct_groups)
    
    def generate_graph_for_struct(self, struct_var: str, patterns: List[Dict], size_data: Dict) -> str:
        """为单个结构体变量生成图"""
        self.node_mapping.clear()
        self.node_counter = 1
        
        # 收集所有节点和边
        nodes = set()
        edges = []
        
        for pattern_data in patterns:
            field_paths = pattern_data['field_paths']
            total_occurrences = pattern_data['total_occurrences']
            
            # 添加节点
            for field_path in field_paths:
                if field_path:  # 非空字段路径
                    nodes.add(field_path)
            
            # 在同一pattern中的字段之间创建边（全连接）
            valid_fields = [f for f in field_paths if f]
            for i in range(len(valid_fields)):
                for j in range(i + 1, len(valid_fields)):
                    edges.append((valid_fields[i], valid_fields[j], total_occurrences))
        
        # 生成DOT格式的图
        dot_lines = [f'strict digraph "{struct_var}" {{']
        dot_lines.append(f'  label="{struct_var}";')
        dot_lines.append('  rankdir=LR;')
        
        # 添加节点定义
        for node in sorted(nodes):
            node_id = self.get_node_id(node)
            dot_lines.append(f'  {node_id} [label="{node}", size="{size_data.get(struct_var + "." + node, 0)}", type=v, color=blue, shape=record];')
        
        # 添加边定义
        edge_weights = Counter()
        for src, dst, weight in edges:
            src_id = self.get_node_id(src)
            dst_id = self.get_node_id(dst)
            # 确保边的方向一致（较小的ID指向较大的ID）
            if src_id > dst_id:
                src_id, dst_id = dst_id, src_id
            edge_weights[(src_id, dst_id)] += weight
        
        for (src_id, dst_id), weight in sorted(edge_weights.items(), key=lambda x:x[1], reverse=True):
            dot_lines.append(f'  {src_id} -> {dst_id} [label="weight={weight}", weight={weight}];')
        
        dot_lines.append('}')
        return '\n'.join(dot_lines)
    
    def generate_all_graphs(self, data: Dict, size_data: Dict) -> Dict[str, str]:
        """为所有结构体变量生成图"""
        struct_groups = self.group_patterns_by_struct(data)
        graphs = {}
        
        for struct_var, patterns in struct_groups.items():
            graph_dot = self.generate_graph_for_struct(struct_var, patterns, size_data)
            graphs[struct_var] = graph_dot
            
        return graphs

# 使用示例
if __name__ == "__main__":
    generator = StructDataFlowGraphGenerator()
    file_path = "./output/pattern/pattern_statistics.json"
    path_size_path = "./output/path_size.json"
    pattern_data = parse_json_file(file_path)
    path_size = parse_json_file(path_size_path)
    graphs = generator.generate_all_graphs(pattern_data, path_size)
    
    # 也可以保存到文件
    for struct_var, graph_dot in graphs.items():
        safe_filename = re.sub(r'[^\w\-_.]', '_', struct_var)
        output_path = f'./output/pattern-dot/{safe_filename}.dot'
        mkdir_outpath(output_path)
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(graph_dot)
        print(f"图已保存到文件: {safe_filename}.dot")