import json
import re
from collections import defaultdict, Counter
from typing import Dict, List, Tuple

class StructDataFlowGraphGenerator:
    def __init__(self):
        # 全局节点映射表: {struct_var_name: {field_path: node_id}}
        # 保证在处理同一组 Top-N 时，Total 和 Phase 共享同一套 ID
        self.node_mapping = {}

    def parse_path(self, path: str) -> Tuple[str, int, str]:
        # 逻辑保持不变
        index_count = path.count('[INDEX]')
        last_index_pos = path.rfind('[INDEX]')
        if last_index_pos == -1: return path, 0, ""
        struct_var = path[:last_index_pos]
        field_path = path[last_index_pos + 7:].lstrip('.')
        return struct_var, index_count, field_path

    def get_node_id(self, struct_var: str, field: str, is_total: bool) -> int:
        """
        获取节点ID。
        如果是 Total 模式，允许创建新ID。
        如果是 Phase 模式，只查表，查不到则返回 -1 (理论上不应发生，因为Total是全集)
        """
        if struct_var not in self.node_mapping:
            self.node_mapping[struct_var] = {}
        
        mapping = self.node_mapping[struct_var]
        
        if field not in mapping:
            if is_total:
                # 只有 Total 允许定义新节点，ID 从 1 开始 (符合 DOT 习惯，或者从0开始)
                mapping[field] = len(mapping) + 1 
            else:
                return -1 # Phase 中出现了 Total 没见过的变量，忽略或报错
        return mapping[field]

    def generate_all_graphs(self, data: Dict, size_data: Dict, is_total: bool = False) -> Dict[str, str]:
        struct_groups = self._group_data(data)
        graphs = {}

        # 1. 如果是 Total 模式，先遍历所有 pattern 建立完整的 node_mapping
        if is_total:
            for struct_var, pattern_list in struct_groups.items():
                if struct_var not in self.node_mapping: self.node_mapping[struct_var] = {}
                # 收集该结构体下所有出现的字段
                all_fields = set()
                for p in pattern_list:
                    for f in p['field_paths']:
                        if f: all_fields.add(f)
                # 排序以保证 ID 分配确定性
                for field in sorted(list(all_fields)):
                    if field not in self.node_mapping[struct_var]:
                        self.node_mapping[struct_var][field] = len(self.node_mapping[struct_var]) + 1

        # 2. 生成图
        for struct_var, pattern_list in struct_groups.items():
            # 如果是 Phase 模式且该结构体在 Total 中未出现，则跳过
            if not is_total and struct_var not in self.node_mapping:
                continue

            # 获取该结构体的全局映射（基准）
            global_map = self.node_mapping.get(struct_var, {})
            if not global_map: continue

            dot_lines = [f'strict digraph "{struct_var}" {{', f'  label="{struct_var}";', '  rankdir=LR;']

            # --- 关键点：渲染所有节点（包括孤立节点）---
            # 无论当前 Phase 是否访问了该字段，只要 Total 里有，就必须画出来，以保持 ID 一致
            current_phase_fields = set()
            for p in pattern_list:
                for f in p['field_paths']: current_phase_fields.add(f)

            # 按 ID 顺序输出节点定义
            sorted_nodes = sorted(global_map.items(), key=lambda x: x[1])
            for field, n_id in sorted_nodes:
                size = size_data.get(f"{struct_var}.{field}", 0)
                
                # 可选：如果当前 phase 没访问，可以用灰色表示，方便调试
                color = "blue" if field in current_phase_fields else "lightgray"
                dot_lines.append(f'  {n_id} [label="{field}", size="{size}", color={color}, type=v, shape=record];')

            # --- 渲染边 ---
            edge_weights = Counter()
            for p in pattern_list:
                f = p['field_paths']
                occ = p['total_occurrences']
                valid_f = [x for x in f if x and x in global_map]
                for i in range(len(valid_f)):
                    for j in range(i + 1, len(valid_f)):
                        s_id, d_id = global_map[valid_f[i]], global_map[valid_f[j]]
                        if s_id > d_id: s_id, d_id = d_id, s_id
                        edge_weights[(s_id, d_id)] += occ

            for (s, d), w in edge_weights.items():
                dot_lines.append(f'  {s} -> {d} [label="weight={w}", weight={w}];')

            dot_lines.append('}')
            graphs[struct_var] = '\n'.join(dot_lines)
            
        return graphs

    def _group_data(self, data):
        # 辅助函数：解析原始 JSON data 为中间结构
        groups = defaultdict(list)
        for key, value in data.items():
            patterns = value.get('pattern', [])
            if not patterns: continue
            # 简化逻辑：这里假设同一 entry 下的所有 pattern 属于同一结构体
            # 实际需解析 pattern 路径
            for p_path in patterns:
                struct_var, index_count, field = self.parse_path(p_path)
                if index_count > 1:
                    continue
                # 收集该 entry 下的所有字段
                fields = [self.parse_path(p)[2] for p in patterns if self.parse_path(p)[1] == 1 and self.parse_path(p)[2]]
                groups[struct_var].append({
                    'field_paths': fields,
                    'total_occurrences': value['total_occurrences']
                })
                break # 同一组 pattern 只需归类一次
        return groups