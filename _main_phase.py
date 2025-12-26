#!/usr/bin/env python3
import os
import sys
import json
import logging
import argparse
import traceback
import re
import shutil
import pickle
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
    def __init__(self, base_output_dir: Path, mirror_root: Path, flat_root: Path = None):
        self.base_output_dir = base_output_dir
        self.mirror_root = mirror_root  # 层级结构镜像目录
        self.flat_root = flat_root      # 扁平化输出目录
        self.logger = logging.getLogger("Pipeline")
        self._create_directories()
        
        # 用于构建扁平化文件名的上下文
        self.current_top_dir = None
        self.current_phase_name = None

    def _create_directories(self):
        for d in ["trace-output", "pattern", "pattern-dot", "nested-fields"]:
            (self.base_output_dir / d).mkdir(parents=True, exist_ok=True)
        
        # 创建扁平化输出目录
        if self.flat_root:
            self.flat_root.mkdir(parents=True, exist_ok=True)

    def set_context(self, top_dir: Path, phase_name: str):
        """设置当前处理的上下文信息，用于生成扁平化文件名"""
        self.current_top_dir = top_dir.name
        self.current_phase_name = phase_name

    def _sync_to_mirror(self, source_file: Path):
        """将生成的重要文件镜像复制到干净的 results 目录（层级结构）"""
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
                self.logger.info(f"镜像同步(层级): {dest_path}")
        except Exception as e:
            self.logger.warning(f"镜像同步失败: {e}")

    def _sync_to_flat(self, source_file: Path, struct_var: str, file_type: str):
        """
        将文件同步到扁平化目录，文件名格式：
        {struct_var}_{top_dir}_{phase_name}.{ext}
        
        Args:
            source_file: 源文件路径
            struct_var: 结构体变量名（如 section_path_id_31.path_id_31）
            file_type: 文件类型（'dot', 'csv', 等）
        """
        if not self.flat_root:
            return
        
        try:
            # 清理结构体名称中的特殊字符
            safe_struct = re.sub(r'[^\w\-_.]', '_', struct_var)
            
            # 构建扁平化文件名
            flat_name = f"{safe_struct}_{self.current_top_dir}_{self.current_phase_name}"
            
            if file_type == 'dot':
                # DOT 文件转换为 PKL
                pkl_name = f"{flat_name}.pkl"
                pkl_path = self.flat_root / pkl_name
                
                # 解析 DOT 并保存为 PKL
                G = parse_dot_to_networkx(str(source_file), 1.2)
                with open(pkl_path, "wb") as f:
                    pickle.dump(G, f)
                self.logger.info(f"扁平化同步(PKL): {pkl_path}")
                
            elif file_type == 'csv':
                # CSV 文件直接复制
                csv_name = f"{flat_name}.csv"
                csv_path = self.flat_root / csv_name
                shutil.copy2(source_file, csv_path)
                self.logger.info(f"扁平化同步(CSV): {csv_path}")
                
            else:
                # 其他文件类型直接复制
                ext = source_file.suffix
                dest_path = self.flat_root / f"{flat_name}{ext}"
                shutil.copy2(source_file, dest_path)
                self.logger.info(f"扁平化同步: {dest_path}")
                
        except Exception as e:
            self.logger.warning(f"扁平化同步失败: {e}")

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

            # Step 4: DFG Generation
            p_data = parse_json_file(str(self.base_output_dir / "pattern" / "pattern_statistics.json"))
            p_size = parse_json_file(str(self.base_output_dir / "path_size.json"))
            
            graphs = dfg_generator.generate_all_graphs(p_data, p_size, is_total=is_total)
            
            dot_map = {}
            for sv, dot_str in graphs.items():
                safe_name = re.sub(r'[^\w\-_.]', '_', sv)
                out_dot = self.base_output_dir / "pattern-dot" / f"{safe_name}.dot"
                with open(out_dot, 'w') as f: f.write(dot_str)
                dot_map[sv] = out_dot
                
                # 层级镜像同步
                self._sync_to_mirror(out_dot)
                
                # 扁平化同步（DOT -> PKL）
                self._sync_to_flat(out_dot, sv, 'dot')
            
            # 获取 Top K (基于边的数量)
            top_selected = []
            for sv, path in dot_map.items():
                with open(path, 'r') as f: cnt = f.read().count('->')
                top_selected.append((sv, path, cnt))
            top_selected = sorted(top_selected, key=lambda x: x[2], reverse=True)[:top_k]

            section_dirs = []
            for sv, dot_path, _ in top_selected:
                s_dir = self.base_output_dir / "nested-fields" / sv
                s_dir.mkdir(parents=True, exist_ok=True)

                # # Step 5: Partitions
                # if skip_steps < 5:
                #     G = parse_dot_to_networkx(str(dot_path), 1.2)
                #     G = fill_align_num(G, 20)
                #     parts = tree_heuristic(G, size_attr='size', weight_attr='weight', L=64)
                #     export_to_file(parts, s_dir / "partitions.json")

                # Step 6: Regroup
                all_s = parse_json_file(str(self.base_output_dir / "resolved_static_table.json"))
                base_name = self.format_struct_var_name(sv)
                s_data = {base_name: all_s.get(base_name, {})}
                parts = parse_json_file(str(self.base_output_dir / "nested-fields"  / "partitions.json"))
                self._sync_to_flat(self.base_output_dir / "nested-fields"  / "partitions.json", sv, 'json')
                
                reorg = StructReorganizer(s_data, str(dot_path), parts)
                new_s = reorg.reorganize_struct(base_name)

                export_to_file(s_data, s_dir / "source_struct.json")
                export_to_file(new_s, s_dir / "optim_struct.json")

                # Step 7 & 8: Nested Fields & Address Map
                old_f = parse_nested_fields(s_data[base_name], base_name)
                new_f = parse_nested_fields(new_s[base_name], base_name)
                
                map_file = s_dir / "nested_fields_address_map.txt"
                self.logger.info(f"--- 处理: nested_fields_address_map.txt ---")
                with open(map_file, "w", encoding="utf-8") as f:
                    for section_name, section_value in old_f.items():
                        new_map = new_f.get(section_name, {})
                        for var_name, addr in section_value.items():
                            ori_addr = addr
                            opt_addr = new_map.get(var_name, None)
                            if opt_addr and ori_addr != opt_addr:
                                f.write(f"{ori_addr:<25} {opt_addr:<25}\n")
                
                section_dirs.append(s_dir)

            # Step 9: Replace CSV
            if section_dirs:
                orig_df = read_data_file(str(csv_path))
                for s_d in section_dirs:
                    map_txt = s_d / "nested_fields_address_map.txt"
                    if not map_txt.exists(): continue
                    
                    out_csv = s_d / "address_replaced.csv"
                    out_all_csv = s_d / "address_all_replaced.csv"
                    replaced_df = process_address_replacement(orig_df, str(map_txt), str(out_csv))
                    # 验证行数是否相等
                    if replaced_df is not None and orig_df is not None:
                        if len(replaced_df) != len(orig_df):
                            self.logger.error(f"行数不匹配: orig_df={len(orig_df)}, replaced_df={len(replaced_df)}")
                            continue
                        
                        # 方案1：如果 process_address_replacement 返回完整的 DataFrame
                        # 直接使用返回的 DataFrame
                        if 'address' in replaced_df.columns and len(replaced_df.columns) > 1:
                            # 已经是完整的 DataFrame
                            final_df = replaced_df
                        else:
                            # 方案2：如果只返回 address 列，需要替换原始 DataFrame 的 address 列
                            final_df = orig_df.copy()
                            
                            # 替换 address 列
                            if 'address' in replaced_df.columns:
                                final_df['address'] = replaced_df['address']
                            elif len(replaced_df.columns) == 1:
                                # 如果只有一列但列名不是 'address'
                                final_df['address'] = replaced_df.iloc[:, 0]
                            else:
                                self.logger.error(f"无法识别 replaced_df 的格式")
                                continue
                        
                        # 保存完整的替换后的 CSV
                        final_df.to_csv(out_all_csv, index=False)
                        self.logger.info(f"地址替换完成，保存到: {out_all_csv}")
                            
                    # # # 层级镜像同步
                    # self._sync_to_mirror(out_csv)
                    
                    # 扁平化同步 CSV
                    # 提取 struct_var 从 section 目录名
                    struct_var = s_d.name
                    self._sync_to_flat(out_all_csv, struct_var, 'csv')

                    # Cleanup
                    if cleanup:
                        for tmp in ["nested_fields_address_map.txt", "nested_fields.json", "nested_fields_new.json"]:
                            p = s_d / tmp
                            if p.exists(): p.unlink()

        except Exception:
            self.logger.error(traceback.format_exc())

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input_root', default='./output/extracted_results', help='原始 CSV 所在的一级目录')
    parser.add_argument('--section_json', default='./output/static_table.json')
    parser.add_argument('--top_k', type=int, default=1)
    parser.add_argument('--step', type=int, default=0)
    parser.add_argument('--cleanup', action='store_true', default=True)
    parser.add_argument('--enable_flat', action='store_true', default=True, help='启用扁平化输出模式')
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
    
    input_root = Path(args.input_root)
    
    # 创建层级镜像根目录 results
    mirror_results = input_root.parent / "results"
    mirror_results.mkdir(parents=True, exist_ok=True)
    
    # 创建扁平化输出目录（如果启用）
    flat_results = None
    if args.enable_flat:
        flat_results = input_root.parent / "flat_results"
        flat_results.mkdir(parents=True, exist_ok=True)
        print(f"扁平化输出已启用: {flat_results}")
    
    # 找到所有的 top_xx 目录
    top_dirs = set()
    for p in input_root.rglob("top_*"):
        if p.is_dir(): top_dirs.add(p)
    
    for top_dir in sorted(list(top_dirs)):
        print(f"\n>>>> 正在处理变量组: {top_dir}")
        
        # 实例化 DFG 生成器
        dfg_gen = StructDataFlowGraphGenerator()
        
        # 找到 total 和 phase 目录
        subdirs = sorted([d for d in top_dir.iterdir() if d.is_dir()])
        total_dir = next((d for d in subdirs if "total" in d.name.lower()), None)
        phase_dirs = [d for d in subdirs if "total" not in d.name.lower()]
        
        # 运行 Total
        if total_dir:
            csv_file = next(total_dir.glob("*.csv"), None)
            if csv_file and "address_replaced" not in csv_file.name:
                pipe = IntegratedPipeline(total_dir, mirror_results, flat_results)
                pipe.set_context(top_dir, total_dir.name)  # 设置上下文
                pipe.run_folder_logic(csv_file, args.section_json, dfg_gen, 
                                      is_total=True,
                                      top_k=args.top_k, skip_steps=args.step, cleanup=args.cleanup)
        else:
            print("警告: 未找到 Total 文件夹，Phases 的节点 ID 可能不一致！")

        # 运行 Phases
        for p_dir in phase_dirs:
            csv_file = next(p_dir.glob("*.csv"), None)
            if csv_file and "address_replaced" not in csv_file.name:
                pipe = IntegratedPipeline(p_dir, mirror_results, flat_results)
                pipe.set_context(top_dir, p_dir.name)  # 设置上下文
                pipe.run_folder_logic(csv_file, args.section_json, dfg_gen, 
                                      is_total=False,
                                      top_k=args.top_k, skip_steps=args.step, cleanup=args.cleanup)

if __name__ == "__main__":
    main()