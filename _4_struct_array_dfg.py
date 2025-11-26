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
    
    # def group_patterns_by_struct(self, data: Dict) -> Dict[str, List]:
    #     """按结构体变量名分组patterns"""
    #     struct_groups = defaultdict(list)
        
    #     for key, value in data.items():
    #         patterns = value.get('pattern', None)
    #         if patterns == None:
    #             continue
    #         total_occurrences = value['total_occurrences']
            
    #         # 解析每个pattern中的路径
    #         parsed_patterns = []
    #         for pattern in patterns:
    #             struct_var, index_count, field_path = self.parse_path(pattern)
    #             parsed_patterns.append((struct_var, index_count, field_path, pattern))
            
    #         # 按结构体变量名和INDEX层数分组
    #         struct_index_groups = defaultdict(list)
    #         for struct_var, index_count, field_path, original_path in parsed_patterns:
    #             struct_index_groups[(struct_var, index_count)].append((field_path, original_path))
            
    #         # 为每个结构体变量创建条目
    #         for (struct_var, index_count), paths in struct_index_groups.items():
    #             struct_groups[struct_var].append({
    #                 'index_count': index_count,
    #                 'field_paths': [path[0] for path in paths],
    #                 'original_paths': [path[1] for path in paths],
    #                 'total_occurrences': total_occurrences
    #             })
        
    #     return dict(struct_groups)
    
    # def generate_graph_for_struct(self, struct_var: str, patterns: List[Dict], size_data: Dict) -> str:
    #     """为单个结构体变量生成图"""
    #     self.node_mapping.clear()
    #     self.node_counter = 1
        
    #     # 收集所有节点和边
    #     nodes = set()
    #     edges = []
        
    #     for pattern_data in patterns:
    #         field_paths = pattern_data['field_paths']
    #         total_occurrences = pattern_data['total_occurrences']
            
    #         # 添加节点
    #         for field_path in field_paths:
    #             if field_path:  # 非空字段路径
    #                 nodes.add(field_path)
            
    #         # 在同一pattern中的字段之间创建边（全连接）
    #         valid_fields = [f for f in field_paths if f]
    #         for i in range(len(valid_fields)):
    #             for j in range(i + 1, len(valid_fields)):
    #                 edges.append((valid_fields[i], valid_fields[j], total_occurrences))
        
    #     # 生成DOT格式的图
    #     dot_lines = [f'strict digraph "{struct_var}" {{']
    #     dot_lines.append(f'  label="{struct_var}";')
    #     dot_lines.append('  rankdir=LR;')
        
    #     # 添加节点定义
    #     for node in sorted(nodes):
    #         node_id = self.get_node_id(node)
    #         dot_lines.append(f'  {node_id} [label="{node}", size="{size_data.get(struct_var + "." + node, 0)}", color=blue, shape=record];')
        
    #     # 添加边定义
    #     edge_weights = Counter()
    #     for src, dst, weight in edges:
    #         src_id = self.get_node_id(src)
    #         dst_id = self.get_node_id(dst)
    #         # 确保边的方向一致（较小的ID指向较大的ID）
    #         if src_id > dst_id:
    #             src_id, dst_id = dst_id, src_id
    #         edge_weights[(src_id, dst_id)] += weight
        
    #     for (src_id, dst_id), weight in sorted(edge_weights.items(), key=lambda x:x[1], reverse=True):
    #         dot_lines.append(f'  {src_id} -> {dst_id} [label="weight={weight}", weight={weight}];')
        
    #     dot_lines.append('}')
    #     return '\n'.join(dot_lines)
    
    # def generate_all_graphs(self, data: Dict, size_data: Dict) -> Dict[str, str]:
    #     """为所有结构体变量生成图"""
    #     struct_groups = self.group_patterns_by_struct(data)
    #     graphs = {}
        
    #     for struct_var, patterns in struct_groups.items():
    #         graph_dot = self.generate_graph_for_struct(struct_var, patterns, size_data)
    #         graphs[struct_var] = graph_dot
            
    #     return graphs
    
    def collect_struct_nodes_and_occurrences(self, data: Dict) -> Tuple[Dict[str, Set[str]], Dict[str, Dict[str, int]]]:
        """
        收集每个结构体的所有节点和每个thread的访存次数
        
        Returns:
            struct_all_nodes: {struct_var: set of all field nodes}
            struct_thread_occurrences: {struct_var: {thread_id: total_occurrences}}
        """
        struct_all_nodes = defaultdict(set)
        struct_thread_occurrences = defaultdict(lambda: defaultdict(int))
        
        for thread_id, thread_data in data.items():
            # 跳过汇总信息
            if thread_id in ['global_summary', 'thread_summary']:
                continue
                
            for key, value in thread_data.items():
                # 跳过thread内的汇总信息
                if key == 'thread_summary':
                    continue
                    
                patterns = value.get('pattern', None)
                if patterns is None:
                    continue
                total_occurrences = value['total_occurrences']
                
                # 解析每个pattern中的路径
                for pattern in patterns:
                    struct_var, index_count, field_path = self.parse_path(pattern)
                    
                    # 收集节点
                    if field_path:
                        struct_all_nodes[struct_var].add(field_path)
                    
                    # 累计该struct在该thread的访存次数
                    struct_thread_occurrences[struct_var][thread_id] += total_occurrences
        
        # 转换为普通dict
        result_nodes = {k: v for k, v in struct_all_nodes.items()}
        result_occurrences = {k: dict(v) for k, v in struct_thread_occurrences.items()}
        
        return result_nodes, result_occurrences
    
    def group_patterns_by_thread_and_struct(self, data: Dict) -> Dict[str, Dict[str, List]]:
        """按thread_id和结构体变量名分组patterns"""
        thread_struct_groups = defaultdict(lambda: defaultdict(list))
        
        for thread_id, thread_data in data.items():
            # 跳过汇总信息
            if thread_id in ['global_summary', 'thread_summary']:
                continue
                
            for key, value in thread_data.items():
                # 跳过thread内的汇总信息
                if key == 'thread_summary':
                    continue
                    
                patterns = value.get('pattern', None)
                if patterns is None:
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
                    thread_struct_groups[thread_id][struct_var].append({
                        'index_count': index_count,
                        'field_paths': [path[0] for path in paths],
                        'original_paths': [path[1] for path in paths],
                        'total_occurrences': total_occurrences
                    })
        
        # 转换为普通dict
        result = {}
        for thread_id, struct_groups in thread_struct_groups.items():
            result[thread_id] = dict(struct_groups)
        
        return result
    
    def generate_graph_for_struct(self, thread_id: str, struct_var: str, 
                                  patterns: List[Dict], all_nodes: Set[str], 
                                  size_data: Dict) -> str:
        """为单个thread的单个结构体变量生成图"""
        self.node_mapping.clear()
        self.node_counter = 1
        
        # 收集边信息
        edges = []
        
        for pattern_data in patterns:
            field_paths = pattern_data['field_paths']
            total_occurrences = pattern_data['total_occurrences']
            
            # 在同一pattern中的字段之间创建边（全连接）
            valid_fields = [f for f in field_paths if f]
            for i in range(len(valid_fields)):
                for j in range(i + 1, len(valid_fields)):
                    edges.append((valid_fields[i], valid_fields[j], total_occurrences))
        
        # 生成DOT格式的图
        dot_lines = [f'strict digraph "{thread_id}_{struct_var}" {{']
        dot_lines.append(f'  label="Thread: {thread_id}\\nStruct: {struct_var}";')
        dot_lines.append('  rankdir=LR;')
        
        # 添加所有节点定义（包括没有边的孤立节点）
        for node in sorted(all_nodes):
            node_id = self.get_node_id(node)
            # 尝试从size_data中获取大小信息
            full_path = f"{struct_var}.{node}"
            size = size_data.get(full_path, 0)
            dot_lines.append(f'  {node_id} [label="{node}", size="{size}", type=v, color=blue, shape=record];')
        
        # 添加边定义
        edge_weights = Counter()
        for src, dst, weight in edges:
            src_id = self.get_node_id(src)
            dst_id = self.get_node_id(dst)
            # 确保边的方向一致（较小的ID指向较大的ID）
            if src_id > dst_id:
                src_id, dst_id = dst_id, src_id
            edge_weights[(src_id, dst_id)] += weight
        
        for (src_id, dst_id), weight in sorted(edge_weights.items(), key=lambda x: x[1], reverse=True):
            dot_lines.append(f'  {src_id} -> {dst_id} [label="weight={weight}", weight={weight}];')
        
        dot_lines.append('}')
        return '\n'.join(dot_lines)
    
    def generate_all_graphs(self, data: Dict, size_data: Dict, top_k: int = None, top_n: int = None) -> Dict[str, Dict[str, str]]:
        """
        为所有结构体的top N个thread生成图
        
        Args:
            data: pattern统计数据
            size_data: 路径大小数据
            top_k: 只为访存数量前K个结构体生成图
            top_n: 为每个结构体生成前N个访存最多的thread的图，None表示生成所有
            
        Returns:
            graphs: {struct_var: {thread_id: graph_dot}}
        """
        # 1. 收集每个结构体的所有节点和访存统计
        struct_all_nodes, struct_thread_occurrences = self.collect_struct_nodes_and_occurrences(data)
        
        # 2. 计算每个结构体的总访存数量并排序
        struct_total_occurrences = {}
        for struct_var, thread_occs in struct_thread_occurrences.items():
            total = sum(thread_occs.values())
            struct_total_occurrences[struct_var] = total
        
        # 按总访存数量降序排序，选择前K个结构体
        sorted_structs = sorted(struct_total_occurrences.items(), 
                               key=lambda x: x[1], 
                               reverse=True)
        
        if top_k is not None:
            selected_structs = sorted_structs[:top_k]
        else:
            selected_structs = sorted_structs
        
        # 3. 分组patterns
        thread_struct_groups = self.group_patterns_by_thread_and_struct(data)
        
        # 4. 为选中的结构体生成图
        graphs = defaultdict(dict)
        
        for struct_var, total_occ in selected_structs:
            # 获取该结构体的所有节点
            all_nodes = struct_all_nodes[struct_var]
            
            # 获取该结构体的thread访存统计并排序
            thread_occurrences = struct_thread_occurrences.get(struct_var, {})
            sorted_threads = sorted(thread_occurrences.items(), 
                                   key=lambda x: x[1], 
                                   reverse=True)
            
            # 选择top N个thread
            if top_n is not None:
                selected_threads = sorted_threads[:top_n]
            else:
                selected_threads = sorted_threads
            
            # 为选中的thread生成图
            for thread_id, occurrences in selected_threads:
                if thread_id in thread_struct_groups and struct_var in thread_struct_groups[thread_id]:
                    patterns = thread_struct_groups[thread_id][struct_var]
                    graph_dot = self.generate_graph_for_struct(
                        thread_id, struct_var, patterns, all_nodes, size_data
                    )
                    graphs[struct_var][thread_id] = graph_dot
        
        return dict(graphs)

if __name__ == "__main__":
    generator = StructDataFlowGraphGenerator()
    file_path = "./output/pattern/pattern_statistics.json"
    path_size_path = "./output/path_size.json"
    pattern_data = parse_json_file(file_path)
    path_size = parse_json_file(path_size_path)
    top_k = 10
    # 设置top_n，只为每个结构体生成访存最多的前10个thread的图
    top_n = 10  # 可以修改这个值，或者设为None生成所有thread
    graphs = generator.generate_all_graphs(pattern_data, path_size, top_k=top_k, top_n=top_n)
    # 保存到文件，按struct_var分目录
    for struct_var, thread_graphs in graphs.items():
        safe_struct_name = re.sub(r'[^\w\-_.]', '_', struct_var)
        for thread_id, graph_dot in thread_graphs.items():
            safe_thread_id = re.sub(r'[^\w\-_.]', '_', thread_id)
            output_path = f'./output/pattern-dot/{safe_struct_name}/{safe_thread_id}.dot'
            mkdir_outpath(output_path)
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(graph_dot)
            print(f"图已保存到文件: {safe_struct_name}/{safe_thread_id}.dot")