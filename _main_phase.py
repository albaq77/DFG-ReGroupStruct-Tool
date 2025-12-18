#!/usr/bin/env python3

import os
import sys
import json
import pickle
import logging
import argparse
import traceback
import re
from pathlib import Path
from typing import Dict, List, Tuple

# 尝试导入子模块
try:
    from _1_parse_var_trace import read_data_file, parse_variables, export_to_file
    from _2_struct_pattern import LoopPatternDetector, parse_json_file
    from _3_parse_all_section import StaticTableParser
    from _4_struct_array_dfg import StructDataFlowGraphGenerator
    from _5_compute_partitions import parse_dot_to_networkx, fill_align_num, tree_heuristic, calculate_partition_weights
    from _6_struct_regroup import StructReorganizer
    from _7_parse_nested_fields import parse_nested_fields
    from _8_replace_address_map import create_address_map
    from _9_parse_address_replace import process_address_replacement, read_data_file as read_csv_data
except ImportError as e:
    print(f"导入失败: {e}")
    sys.exit(1)

class IntegratedPipeline:
    def __init__(self, base_output_dir: Path):
        self.base_output_dir = base_output_dir
        self.logger = logging.getLogger(f"Pipeline")
        self._create_directories()

    def _create_directories(self):
        dirs = ["trace-output", "pattern", "pattern-dot", "nested-fields"]
        for d in dirs:
            (self.base_output_dir / d).mkdir(parents=True, exist_ok=True)

    def format_struct_var_name(self, struct_var: str) -> str:
        if struct_var.startswith("."):
            parts = struct_var.split('.')
            return ".".join(parts[:2]) if len(parts) > 2 else struct_var
        return struct_var.split('.')[0]

    def step5_handle_partitions(self, dot_path: str, section_dir: Path) -> bool:
        """步骤5：读取 pkl/json 并统一规范为 partitions.json"""
        target_json = section_dir / "partitions.json"
        source_pkl = section_dir / "partitions.pkl"
        try:
            if source_pkl.exists():
                self.logger.info(f"转换 pkl -> json: {source_pkl}")
                with open(source_pkl, 'rb') as f:
                    data = pickle.load(f)
                with open(target_json, 'w', encoding='utf-8') as f:
                    json.dump(data, f, indent=4)
            
            if target_json.exists():
                self.logger.info(f"加载分组结果: {target_json}")
                return True

            self.logger.info("执行初始算法分组...")
            G = parse_dot_to_networkx(dot_path, 1.2)
            G = fill_align_num(G, 20)
            partitions = tree_heuristic(G, size_attr='size', weight_attr='weight', L=64)
            export_to_file(partitions, target_json)
            return True
        except Exception as e:
            self.logger.error(f"Step 5 失败: {e}")
            return False

    def run_pipeline(self, input_csv_path: Path, section_json_path: str, 
                     window_size: int = 10, top_k: int = 5, skip_steps: int = 0) -> bool:
        try:
            # Step 1-3
            if skip_steps < 1: self.step1_parse_var_trace(input_csv_path, window_size)
            if skip_steps < 2: self.step2_struct_pattern()
            if skip_steps < 3: self.step3_parse_all_section(section_json_path)
            
            # Step 4: DFG (即使跳过也需获取dot信息)
            dot_files_map = self.step4_struct_array_dfg()
            
            # 根据边数筛选 Top K 变量
            top_graphs = self.get_top_graphs_by_edges(top_k)
            self.logger.info(f"选择边数最多的前 {len(top_graphs)} 个变量进行处理")
            
            section_dirs = []
            for struct_var, dot_path, _ in top_graphs:
                section_dir = self.base_output_dir / "nested-fields" / struct_var
                section_dir.mkdir(parents=True, exist_ok=True)

                if skip_steps <= 5:
                    if not self.step5_handle_partitions(dot_path, section_dir):
                        continue
                
                if skip_steps < 6: self.step6_struct_regroup(dot_path, struct_var, section_dir)
                if skip_steps < 7: self.step7_parse_nested_fields(struct_var, section_dir)
                if skip_steps < 8: self.step8_replace_address_map(section_dir)
                
                section_dirs.append(section_dir)

            # Step 9: 强制执行替换
            self.step9_parse_address_replace(input_csv_path, section_dirs)
            return True
        except Exception as e:
            self.logger.error(f"流程执行异常: {e}")
            return False

    def step1_parse_var_trace(self, input_path, window):
        df = read_data_file(str(input_path))
        _, _, _, s_a_l, _ = parse_variables(df)
        export_to_file(s_a_l, self.base_output_dir / "trace-output" / "struct_array_list.json")

    def step2_struct_pattern(self):
        detector = LoopPatternDetector()
        in_f = self.base_output_dir / "trace-output" / "struct_array_list.json"
        detector.run_complete_analysis(str(in_f), str(self.base_output_dir / "pattern" / "pattern_statistics.json"), 
                                      str(self.base_output_dir / "pattern" / "path_vars.json"), 
                                      str(self.base_output_dir / "pattern" / "path_prefix_statistics.json"))

    def step3_parse_all_section(self, path):
        with open(path, 'r') as f: sj = json.load(f)
        parser = StaticTableParser(sj)
        export_to_file(parser.export_to_json_data(), self.base_output_dir / "resolved_static_table.json")
        export_to_file(parser.path_size, self.base_output_dir / "path_size.json")

    def step4_struct_array_dfg(self):
        gen = StructDataFlowGraphGenerator()
        p_data = parse_json_file(str(self.base_output_dir / "pattern" / "pattern_statistics.json"))
        p_size = parse_json_file(str(self.base_output_dir / "path_size.json"))
        graphs = gen.generate_all_graphs(p_data, p_size)
        dot_files = {}
        for sv, g_dot in graphs.items():
            safe_name = re.sub(r'[^\w\-_.]', '_', sv)
            op = self.base_output_dir / "pattern-dot" / f"{safe_name}.dot"
            with open(op, 'w') as f: f.write(g_dot)
            dot_files[sv] = str(op)
        export_to_file(dot_files, str(self.base_output_dir / "pattern-dot" / "dot_files.json"))
        return dot_files

    def get_top_graphs_by_edges(self, k):
        dot_json = self.base_output_dir / "pattern-dot" / "dot_files.json"
        if not dot_json.exists(): return []
        dots = parse_json_file(str(dot_json))
        res = []
        for sv, path in dots.items():
            if os.path.exists(path):
                with open(path, 'r') as f: cnt = f.read().count('->')
                res.append((sv, path, cnt))
        return sorted(res, key=lambda x: x[2], reverse=True)[:k]

    def step6_struct_regroup(self, dot_path, struct_var, section_dir):
        all_s = parse_json_file(str(self.base_output_dir / "resolved_static_table.json"))
        base_name = self.format_struct_var_name(struct_var)
        s_data = {base_name: all_s.get(base_name, {})}
        reg = StructReorganizer(struct_data=s_data, dot_file_path=dot_path, 
                                partitions=parse_json_file(str(section_dir / "partitions.json")))
        new_s = reg.reorganize_struct(base_name)
        export_to_file(s_data, section_dir / "struct.json")
        export_to_file(new_s, section_dir / "new_struct_hybrid.json")

    def step7_parse_nested_fields(self, struct_var, section_dir):
        base_name = self.format_struct_var_name(struct_var)
        old_s = parse_json_file(str(section_dir / "struct.json"))
        new_s = parse_json_file(str(section_dir / "new_struct_hybrid.json"))
        export_to_file(parse_nested_fields(old_s.get(base_name, {}), base_name), section_dir / "nested_fields.json")
        export_to_file(parse_nested_fields(new_s.get(base_name, {}), base_name), section_dir / "nested_fields_new.json")

    def step8_replace_address_map(self, section_dir):
        old = parse_json_file(str(section_dir / "nested_fields.json"))
        new = parse_json_file(str(section_dir / "nested_fields_new.json"))
        with open(section_dir / "nested_fields_address_map.txt", "w") as f:
            for s_n, s_v in old.items():
                n_m = new.get(s_n, {})
                for v_n, addr in s_v.items():
                    opt = n_m.get(v_n)
                    if opt and addr != opt:
                        f.write(f"{addr:<25} {opt:<25}\n")

    def step9_parse_address_replace(self, input_csv, section_dirs):
        df = read_csv_data(str(input_csv))
        for s_d in section_dirs:
            m_f = s_d / "nested_fields_address_map.txt"
            if m_f.exists():
                process_address_replacement(df, str(m_f), str(s_d / "address_replaced.csv"), 
                                         address_column='address', use_chunked=(df.memory_usage().sum() > 5e8))

def main():
    parser = argparse.ArgumentParser(description="集成分析流水线")
    parser.add_argument('--input_root', default='./output/extracted_results', help='输入根目录')
    parser.add_argument('--section_json', required=True, help='static_table.json 路径')
    parser.add_argument('--step', type=int, default=0, help='跳过前n步 (0-9)')
    parser.add_argument('--top_k', type=int, default=1, help='筛选前K个复杂变量')
    parser.add_argument('--window', type=int, default=10, help='分析窗口大小')
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
    
    root = Path(args.input_root)
    csv_files = list(root.rglob("*.csv"))
    
    for csv_file in csv_files:
        if "address_replaced" in csv_file.name: continue
        
        print(f"\n>>>> 正在处理文件夹: {csv_file.parent}")
        pipeline = IntegratedPipeline(base_output_dir=csv_file.parent)
        pipeline.run_pipeline(
            input_csv_path=csv_file,
            section_json_path=args.section_json,
            skip_steps=args.step,
            top_k=args.top_k,
            window_size=args.window
        )

if __name__ == "__main__":
    main()