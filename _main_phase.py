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

# 导入子模块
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
    print(f"导入子模块失败，请检查路径: {e}")
    sys.exit(1)

class IntegratedPipeline:
    def __init__(self, base_output_dir: Path):
        self.base_output_dir = base_output_dir
        self.logger = logging.getLogger("Pipeline")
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
                return True
            # 默认算法
            G = parse_dot_to_networkx(dot_path, 1.2)
            G = fill_align_num(G, 20)
            partitions = tree_heuristic(G, size_attr='size', weight_attr='weight', L=64)
            export_to_file(partitions, target_json)
            return True
        except Exception as e:
            self.logger.error(f"Step 5 失败: {e}")
            return False

    def run_pipeline(self, input_csv_path: Path, section_json_path: str, 
                     window_size: int = 10, top_k: int = 5, skip_steps: int = 0, cleanup: bool = False) -> bool:
        try:
            # Step 1-4
            if skip_steps < 1: self.step1_parse_var_trace(input_csv_path, window_size)
            if skip_steps < 2: self.step2_struct_pattern()
            if skip_steps < 3: self.step3_parse_all_section(section_json_path)
            dot_files_map = self.step4_struct_array_dfg()
            
            top_graphs = self.get_top_graphs_by_edges(top_k)
            section_dirs = []

            for struct_var, dot_path, _ in top_graphs:
                section_dir = self.base_output_dir / "nested-fields" / struct_var
                section_dir.mkdir(parents=True, exist_ok=True)

                if skip_steps <= 5:
                    if not self.step5_handle_partitions(dot_path, section_dir): continue
                
                if skip_steps < 6: self.step6_struct_regroup(dot_path, struct_var, section_dir)
                if skip_steps < 7: self.step7_parse_nested_fields(struct_var, section_dir)
                if skip_steps < 8: self.step8_replace_address_map(section_dir)
                
                section_dirs.append(section_dir)

            # Step 9: 强制执行并清理
            self.step9_parse_address_replace(input_csv_path, section_dirs, cleanup)
            return True
        except Exception as e:
            self.logger.error(f"异常: {e}")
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

    def step9_parse_address_replace(self, input_csv, section_dirs, cleanup):
        # 读取完整原始CSV以保留 length 等信息
        df = read_csv_data(str(input_csv))
        for s_d in section_dirs:
            map_file = s_d / "nested_fields_address_map.txt"
            if not map_file.exists(): continue
            
            output_csv = s_d / "address_replaced.csv"
            self.logger.info(f"生成完整地址替换文件: {output_csv}")
            
            # process_address_replacement 逻辑应确保返回保留全列的 DataFrame
            process_address_replacement(df, str(map_file), str(output_csv), 
                                     address_column='address', use_chunked=(df.memory_usage().sum() > 5e8))
            
            # 清理大文件
            if cleanup:
                self.logger.info(f"清理中间大文件: {s_d}")
                files_to_del = ["nested_fields.json", "nested_fields_new.json", "nested_fields_address_map.txt"]
                for f_name in files_to_del:
                    p = s_d / f_name
                    if p.exists(): p.unlink()
                # 清理分块中间文件 (如果有)
                for tmp_f in s_d.glob("output_chunk_*.csv"):
                    tmp_f.unlink()

def main():
    parser = argparse.ArgumentParser(description="集成分析流水线 (支持清理)")
    parser.add_argument('--input_root', default='./output/extracted_results', help='输入根目录')
    parser.add_argument('--prefix', default='section_path_id_31', help='要处理的文件夹名称前缀')
    parser.add_argument('--section_json', required=True, help='static_table.json 路径')
    parser.add_argument('--step', type=int, default=0, help='从哪一步开始运行')
    parser.add_argument('--top_k', type=int, default=5, help='前K个图')
    parser.add_argument('--cleanup', action='store_true', default=True, help='完成后删除中间大文件')
    
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
    
    csv_files = list(Path(args.input_root).rglob("*.csv"))
    target_csvs = []
    for f in csv_files:
        if "address_replaced" in f.name: continue
        # 检查整个路径中是否包含目标前缀
        if any(part.startswith(args.prefix) for part in f.parts):
            target_csvs.append(f)
    for csv_file in target_csvs:
        print(f"\n>>>> 处理目录: {csv_file.parent}")
        pipeline = IntegratedPipeline(base_output_dir=csv_file.parent)
        pipeline.run_pipeline(csv_file, args.section_json, skip_steps=args.step, 
                              top_k=args.top_k, cleanup=args.cleanup)

if __name__ == "__main__":
    main()