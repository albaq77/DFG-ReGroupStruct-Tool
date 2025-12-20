#!/usr/bin/env python3
import os
import sys
import json
import logging
import argparse
import traceback
import re
import shutil
from pathlib import Path

# 假设所有子模块都在同一目录下
try:
    from _1_parse_var_trace import read_data_file, parse_variables, export_to_file
    from _2_struct_pattern import LoopPatternDetector, parse_json_file
    from _3_parse_all_section import StaticTableParser
    from _4_struct_array_dfg import StructDataFlowGraphGenerator
    from _5_compute_partitions import parse_dot_to_networkx, fill_align_num, tree_heuristic
    from _6_struct_regroup import StructReorganizer
    from _7_parse_nested_fields import parse_nested_fields
    from _8_replace_address_map import create_address_map
    from _9_parse_address_replace import process_address_replacement, read_data_file as read_csv_data
except ImportError as e:
    print(f"导入失败: {e}")
    sys.exit(1)

class IntegratedPipeline:
    def __init__(self, base_output_dir: Path, mirror_root: Path):
        self.base_output_dir = base_output_dir
        self.mirror_root = mirror_root # 干净的输出根目录
        self.logger = logging.getLogger("Pipeline")
        self._create_directories()

    def _create_directories(self):
        for d in ["trace-output", "pattern", "pattern-dot", "nested-fields"]:
            (self.base_output_dir / d).mkdir(parents=True, exist_ok=True)

    def _sync_to_mirror(self, source_file: Path):
        """将生成的重要文件镜像复制到干净的 results 目录"""
        try:
            parts = source_file.parts
            rel_start = -1
            for i, p in enumerate(parts):
                if p.startswith("top_") or p.startswith("section_"):
                    rel_start = i
                    break
            
            if rel_start != -1:
                rel_path = Path(*parts[rel_start:])
                dest_path = self.mirror_root / rel_path
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_file, dest_path)
                self.logger.info(f"镜像同步: {dest_path}")
        except Exception as e:
            self.logger.warning(f"镜像同步失败: {e}")


    def format_struct_var_name(self, struct_var: str) -> str:
        if struct_var.startswith("."):
            first_dot_index = struct_var.find(".")
            second_dot_index = struct_var.find(".", first_dot_index + 1)
            if second_dot_index != -1:
                struct_var = struct_var[:second_dot_index]
        else:
            first_dot_index = struct_var.find(".")
            if first_dot_index != -1:
                struct_var = struct_var[:first_dot_index]
        return struct_var
    
    def run_folder_logic(self, csv_path: Path, section_json: str, 
                         dfg_generator: StructDataFlowGraphGenerator,
                         is_total: bool,
                         top_k: int, skip_steps: int, cleanup: bool):
        
        self.logger.info(f"--- 处理: {self.base_output_dir.name} (Total模式: {is_total}) ---")
        
        try:
            # Step 1: Parse Trace
            if skip_steps < 1:
                df = read_data_file(str(csv_path))
                _, _, _, s_list, _ = parse_variables(df)
                export_to_file(s_list, self.base_output_dir / "trace-output" / "struct_array_list.json")

            # Step 2: Pattern
            if skip_steps < 2:
                detector = LoopPatternDetector()
                detector.run_complete_analysis(
                    str(self.base_output_dir / "trace-output" / "struct_array_list.json"),
                    str(self.base_output_dir / "pattern" / "pattern_statistics.json"),
                    str(self.base_output_dir / "pattern" / "path_vars.json"),
                    str(self.base_output_dir / "pattern" / "path_prefix_statistics.json")
                )

            # Step 3: Static Table
            if skip_steps < 3:
                with open(section_json, 'r') as f: sj = json.load(f)
                parser = StaticTableParser(sj)
                export_to_file(parser.export_to_json_data(), self.base_output_dir / "resolved_static_table.json")
                export_to_file(parser.path_size, self.base_output_dir / "path_size.json")

            # Step 4: DFG Generation (核心修改：传入生成器实例和模式)
            # 注意：无论 skip 多少，如果是 Total，必须运行 DFG 生成以填充 Mapping
            # 如果是 Phase，必须依赖 Total 填充好的 Mapping
            
            p_data = parse_json_file(str(self.base_output_dir / "pattern" / "pattern_statistics.json"))
            p_size = parse_json_file(str(self.base_output_dir / "path_size.json"))
            
            # 这里调用修改后的 generate_all_graphs
            graphs = dfg_generator.generate_all_graphs(p_data, p_size, is_total=is_total)
            
            dot_map = {}
            for sv, dot_str in graphs.items():
                safe_name = re.sub(r'[^\w\-_.]', '_', sv)
                out_dot = self.base_output_dir / "pattern-dot" / f"{safe_name}.dot"
                with open(out_dot, 'w') as f: f.write(dot_str)
                dot_map[sv] = out_dot
                # 镜像输出 DOT
                self._sync_to_mirror(out_dot)
            
            # # 获取 Top K (基于边的数量)
            # top_selected = []
            # for sv, path in dot_map.items():
            #     with open(path, 'r') as f: cnt = f.read().count('->')
            #     top_selected.append((sv, path, cnt))
            # top_selected = sorted(top_selected, key=lambda x: x[2], reverse=True)[:top_k]

            # section_dirs = []
            # for sv, dot_path, _ in top_selected:
            #     s_dir = self.base_output_dir / "nested-fields" / sv
            #     s_dir.mkdir(parents=True, exist_ok=True)

            #     # Step 5: Partitions
            #     # 注意：因为 Total 和 Phase 的节点 ID 一致，所以 partitions.json 在理论上应该是一致的
            #     # 不，Phase 的边权重不同，分区结果可能不同。
            #     # 但由于节点 ID 对齐了，这里生成的 partitions 是针对同一套 ID 的。
                
            #     G = parse_dot_to_networkx(str(dot_path), 1.2)
            #     G = fill_align_num(G, 20)
            #     parts = tree_heuristic(G, size_attr='size', weight_attr='weight', L=64)
            #     export_to_file(parts, s_dir / "partitions.json")

            #     # Step 6: Regroup
            #     # 需要读取 Step 3 的 static table
            #     all_s = parse_json_file(str(self.base_output_dir / "resolved_static_table.json"))
            #     base_name = self.format_struct_var_name(sv)
            #     s_data = {base_name: all_s.get(base_name, {})}
                
            #     reorg = StructReorganizer(s_data, str(dot_path), parts)
            #     new_s = reorg.reorganize_struct(base_name)
            #     # export intermediate jsons if needed...

            #     # Step 7 & 8: Nested Fields & Address Map
            #     old_f = parse_nested_fields(s_data[base_name], base_name)
            #     new_f = parse_nested_fields(new_s[base_name], base_name)
                
            #     map_file = s_dir / "nested_fields_address_map.txt"
            #     self.logger.info(f"--- 处理: nested_fields_address_map.txt ---")
            #     with open(map_file, "w", encoding="utf-8") as f:
            #         for section_name, section_value in old_f.items():
            #             new_map = new_f.get(section_name, {})
            #             for var_name, addr in section_value.items():
            #                 ori_addr = addr
            #                 opt_addr = new_map.get(var_name, None)
            #                 if opt_addr and ori_addr != opt_addr:
            #                     f.write(f"{ori_addr:<25} {opt_addr:<25}\n")
                
            #     section_dirs.append(s_dir)

            # # Step 9: Replace CSV
            # if section_dirs:
            #     orig_df = read_csv_data(str(csv_path))
            #     for s_d in section_dirs:
            #         map_txt = s_d / "nested_fields_address_map.txt"
            #         if not map_txt.exists(): continue
                    
            #         out_csv = s_d / "address_replaced.csv"
            #         process_address_replacement(orig_df, str(map_txt), str(out_csv))
                    
            #         # 镜像输出 CSV
            #         self._sync_to_mirror(out_csv)

            #         # Cleanup
            #         if cleanup:
            #             # 删除中间的大文件
            #             for tmp in ["nested_fields_address_map.txt", "nested_fields.json", "nested_fields_new.json"]:
            #                 p = s_d / tmp
            #                 if p.exists(): p.unlink()

        except Exception:
            self.logger.error(traceback.format_exc())

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input_root', default='./output/extracted_results', help='原始 CSV 所在的一级目录')
    parser.add_argument('--section_json', default='./output/static_table.json')
    parser.add_argument('--top_k', type=int, default=1)
    parser.add_argument('--step', type=int, default=0)
    parser.add_argument('--cleanup', action='store_true', default=True)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
    
    input_root = Path(args.input_root)
    # 创建镜像根目录 results (与 input_root 同级)
    mirror_results = input_root.parent / "results"
    mirror_results.mkdir(parents=True, exist_ok=True)
    
    # 找到所有的 top_xx 目录
    top_dirs = set()
    for p in input_root.rglob("top_*"):
        if p.is_dir(): top_dirs.add(p)
    
    for top_dir in sorted(list(top_dirs)):
        print(f"\n>>>> 正在处理变量组: {top_dir}")
        
        # 实例化 DFG 生成器 (一个 top 组共用一个生成器以保持 ID 一致)
        dfg_gen = StructDataFlowGraphGenerator()
        
        # 2. 在该组内，优先寻找并运行 'total' (通常包含 total 关键字 或 a_total 排序在前)
        # 假设 total 文件夹命名包含 'total'
        subdirs = sorted([d for d in top_dir.iterdir() if d.is_dir()])
        total_dir = next((d for d in subdirs if "total" in d.name.lower()), None)
        phase_dirs = [d for d in subdirs if "total" not in d.name.lower()]
        
        # 运行 Total
        if total_dir:
            csv_file = next(total_dir.glob("*.csv"), None)
            if csv_file:
                pipe = IntegratedPipeline(total_dir, mirror_results)
                pipe.run_folder_logic(csv_file, args.section_json, dfg_gen, 
                                      is_total=True, # 关键：标记为 Total
                                      top_k=args.top_k, skip_steps=args.step, cleanup=args.cleanup)
        else:
            print("警告: 未找到 Total 文件夹，Phases 的节点 ID 可能不一致！")

        # 运行 Phases
        for p_dir in phase_dirs:
            csv_file = next(p_dir.glob("*.csv"), None)
            if csv_file and "address_replaced" not in csv_file.name:
                pipe = IntegratedPipeline(p_dir, mirror_results)
                pipe.run_folder_logic(csv_file, args.section_json, dfg_gen, 
                                      is_total=False, # 关键：标记为 Phase
                                      top_k=args.top_k, skip_steps=args.step, cleanup=args.cleanup)

if __name__ == "__main__":
    main()