#!/usr/bin/env python3

import sys
import json
import logging
import argparse
import traceback
from pathlib import Path
from typing import Dict, List, Tuple, Optional
import re

# 导入各个模块的主要类和函数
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
    logging.error(f"导入模块失败: {e}")
    sys.exit(1)

class IntegratedPipeline:
    """集成化数据流图分析流程"""
    
    def __init__(self, base_output_dir: str = "./output"):
        self.base_output_dir = Path(base_output_dir)
        self.setup_logging()
        self.create_directories()
        
    def setup_logging(self):
        """设置日志配置"""
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler('pipeline.log'),
                logging.StreamHandler()
            ]
        )
        self.logger = logging.getLogger(__name__)
        
    def create_directories(self):
        """创建必要的输出目录"""
        directories = [
            "trace-output",
            "pattern", 
            "pattern-dot",
            "nested-fields"
        ]
        
        for dir_name in directories:
            dir_path = self.base_output_dir / dir_name
            dir_path.mkdir(parents=True, exist_ok=True)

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

    def step1_parse_var_trace(self, input_path: str, window_size: int = 10) -> bool:
        """步骤1: 解析变量跟踪"""
        self.logger.info("=== 步骤1: 解析变量跟踪 ===")
        try:
            df_data = read_data_file(input_path)
            if df_data is None:
                self.logger.error("无法读取输入文件")
                return False
                
            vars_list, vars_dict, array_list, struct_array_list, all_array_list = parse_variables(df_data)
            
            # 导出结果
            output_dir = self.base_output_dir / "trace-output"
            export_to_file(vars_list, output_dir / "all_vars_list.json")
            export_to_file(vars_dict, output_dir / "all_vars_dict.json") 
            export_to_file(array_list, output_dir / "array_list.json")
            export_to_file(struct_array_list, output_dir / "struct_array_list.json")
            export_to_file(all_array_list, output_dir / "all_array_list.json")
            
            self.logger.info("步骤1完成")
            return True
            
        except Exception as e:
            self.logger.error(f"步骤1失败: {e}")
            return False
            
    def step2_struct_pattern(self) -> bool:
        """步骤2: 结构模式分析"""
        self.logger.info("=== 步骤2: 结构模式分析 ===")
        try:
            detector = LoopPatternDetector(min_pattern_length=2, max_cycle_length=200)
            
            input_file = self.base_output_dir / "trace-output" / "struct_array_list.json"
            pattern_output = self.base_output_dir / "pattern" / "pattern_statistics.json"
            path_vars_output = self.base_output_dir / "pattern" / "path_vars.json"
            prefix_output = self.base_output_dir / "pattern" / "path_prefix_statistics.json"
            
            results, pattern_stats, index_stats, prefix_stats = detector.run_complete_analysis(
                json_file=str(input_file),
                pattern_output_file=str(pattern_output),
                path_vars_output_file=str(path_vars_output),
                prefix_output_file=str(prefix_output)
            )
            
            if results is None:
                return False
                
            self.logger.info("步骤2完成")
            return True
            
        except Exception as e:
            self.logger.error(f"步骤2失败: {e}")
            return False
            
    def step3_parse_all_section(self, section_json_path: str) -> bool:
        """步骤3: 解析所有section"""
        self.logger.info("=== 步骤3: 解析所有section ===")
        try:
            with open(section_json_path, 'r', encoding='utf-8') as f:
                section_json = json.load(f)
                
            parser = StaticTableParser(section_json)
            json_result = parser.export_to_json_data()
            
            export_to_file(json_result, self.base_output_dir / "resolved_static_table.json")
            export_to_file(parser.path_size, self.base_output_dir / "path_size.json")
            
            self.logger.info("步骤3完成")
            return True
            
        except Exception as e:
            self.logger.error(f"步骤3失败: {e}")
            return False
            
    def step4_struct_array_dfg(self, top_k: int = 10, top_n: int = 40) -> Dict[str, Dict[str, str]]:
        """步骤4: 生成结构数组DFG"""
        self.logger.info("=== 步骤4: 生成结构数组DFG ===")
        try:
            generator = StructDataFlowGraphGenerator()
            
            pattern_file = self.base_output_dir / "pattern" / "pattern_statistics.json"
            path_size_file = self.base_output_dir / "path_size.json"
            
            pattern_data = parse_json_file(str(pattern_file))
            path_size = parse_json_file(str(path_size_file))
            
            graphs = generator.generate_all_graphs(pattern_data, path_size, top_k, top_n)
            
            # 保存所有图文件
            dot_files = {}

            for struct_var, thread_graphs in graphs.items():
                safe_struct_name = re.sub(r'[^\w\-_.]', '_', struct_var)
                for thread_id, graph_dot in thread_graphs.items():
                    safe_thread_id = re.sub(r'[^\w\-_.]', '_', thread_id)
                    output_path = self.base_output_dir / "pattern-dot" / f"{safe_struct_name}" / f"{safe_thread_id}.dot"
                    output_path.parent.mkdir(parents=True, exist_ok=True)
                    with open(output_path, 'w', encoding='utf-8') as f:
                        f.write(graph_dot)
                dot_files[struct_var] = str(self.base_output_dir / "pattern-dot" / f"{safe_struct_name}")
                
            self.logger.info(f"步骤4完成，生成了{len(graphs)}个变量的DOT文件")
            export_to_file(dot_files, str(self.base_output_dir / "pattern-dot" / "dot_files.json"))
            return dot_files
            
        except Exception as e:
            self.logger.error(f"步骤4失败: {e}")
            return {}
            
    def get_top_graphs_by_edges(self, top_k: int = 5) -> List[Tuple[str, str, int]]:
        """获取边数最多的前K个图"""
        graph_edge_counts = []
        dot_files = parse_json_file(str(self.base_output_dir / "pattern-dot" /"dot_files.json"))
        for struct_var, dot_path in dot_files.items():
            try:
                with open(dot_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                    # 计算边的数量（简单统计 -> 的出现次数）
                    edge_count = content.count('->')
                    graph_edge_counts.append((struct_var, dot_path, edge_count))
            except Exception as e:
                self.logger.warning(f"无法读取DOT文件 {dot_path}: {e}")
                continue
                
        # 按边数排序，取前K个
        graph_edge_counts.sort(key=lambda x: x[2], reverse=True)
        return graph_edge_counts[:top_k]
        
    def process_single_section(self, section_info: Tuple[str, str, int], step: int = 0) -> bool:
        """处理单个section的步骤5-9"""
        struct_var, dot_path, edge_count = section_info
        
        self.logger.info(f"=== 处理 {struct_var} (边数: {edge_count}) ===")
        
        # 创建section特定目录
        section_dir = self.base_output_dir / "nested-fields" / struct_var
        section_dir.mkdir(parents=True, exist_ok=True)
        
        try:
            # 步骤5: 计算分区
            if step < 5:
                if not self.step5_compute_partitions(dot_path, section_dir):
                    return False
                
            # 步骤6: 结构重组
            if step < 6:
                if not self.step6_struct_regroup(dot_path, struct_var, section_dir):
                    return False
                
            # 步骤7: 解析嵌套字段
            if step < 7:
                if not self.step7_parse_nested_fields(struct_var, section_dir):
                    return False
                
            # 步骤8: 替换地址映射
            if step < 8:
                if not self.step8_replace_address_map(section_dir):
                    return False
                
            self.logger.info(f"{struct_var} 处理完成")
            return True
            
        except Exception as e:
            self.logger.error(f"处理 {struct_var} 失败: {e}")
            return False
            
    def step5_compute_partitions(self, dot_path: str, section_dir: Path) -> bool:
        """步骤5: 计算分区"""
        try:
            n = 1.2  # 权重乘数
            G = parse_dot_to_networkx(dot_path, n)
            G = fill_align_num(G, 20)
            
            partitions = tree_heuristic(G, size_attr='size', weight_attr='weight', L=64)
            total_weight, partition_weights = calculate_partition_weights(G, partitions, weight_attr='weight')
            partition_data = [
                (partition_weights[partition_id], partitions[partition_id])
                for partition_id in partition_weights
            ]
            sorted_partitions = sorted(partition_data, key=lambda x: x[0], reverse=True)
            
            sorted_partition_weights = {index: weight for index, (weight, _) in enumerate(sorted_partitions)}
            sorted_partitions_dict = {index: elements for index, (_, elements) in enumerate(sorted_partitions)}
            
            export_to_file(partitions, section_dir / "partitions.json")
            export_to_file(partition_weights, section_dir / "partition_weights.json")
            
            return True
        except Exception as e:
            self.logger.error(f"步骤5失败: {e}")
            return False
            
    def step6_struct_regroup(self, dot_path: str, struct_var: str, section_dir: Path) -> bool:
        """步骤6: 结构重组"""
        try:
            struct_file = self.base_output_dir / "resolved_static_table.json"
            partitions_file = section_dir / "partitions.json"
            output_file_struct = section_dir / "struct.json"
            output_file_new_struct = section_dir / "new_struct_hybrid.json"
            
            # 从resolved_static_table.json中提取对应的struct数据
            struct_var = self.format_struct_var_name(struct_var)
            all_structs = parse_json_file(str(struct_file))
            struct_data = {struct_var: all_structs.get(struct_var, {})}
            export_to_file(struct_data, output_file_struct)
            reorganizer = StructReorganizer(
                struct_data=struct_data,
                dot_file_path=dot_path,
                partitions=parse_json_file(str(partitions_file))
            )
            new_struct = reorganizer.reorganize_struct(struct_var)
            export_to_file(new_struct, output_file_new_struct)
            
            partitions_node = {
                pid: [reorganizer.node_id_to_label[nid] for nid in node_list] 
                for pid, node_list in reorganizer.partitions.items()
            }
            export_to_file(partitions_node, section_dir / "partitions_node.json")
            
            return True
        except Exception as e:
            self.logger.error(f"步骤6失败: {e}")
            return False
            
    def step7_parse_nested_fields(self, struct_var: str, section_dir: Path) -> bool:
        """步骤7: 解析嵌套字段"""
        try:
            struct_var = self.format_struct_var_name(struct_var)
            # 原始结构
            struct_file = section_dir / "struct.json"
            structs = parse_json_file(str(struct_file))
            nested_fields_old = parse_nested_fields(structs.get(struct_var, {}), struct_var)
            export_to_file(nested_fields_old, section_dir / "nested_fields.json")
            
            # 新结构
            new_struct_file = section_dir / "new_struct_hybrid.json"
            new_structs = parse_json_file(str(new_struct_file))
            nested_fields_new = parse_nested_fields(new_structs.get(struct_var, {}), struct_var)
            export_to_file(nested_fields_new, section_dir / "nested_fields_new.json")
            
            return True
        except Exception as e:
            self.logger.error(f"步骤7失败: {e}")
            return False
            
    def step8_replace_address_map(self, section_dir: Path) -> bool:
        """步骤8: 替换地址映射"""
        try:
            new_section_file = section_dir / "nested_fields_new.json"
            old_section_file = section_dir / "nested_fields.json"
            
            new_section = parse_json_file(str(new_section_file))
            section = parse_json_file(str(old_section_file))
            
            map_file = section_dir / "nested_fields_address_map.txt"
            with open(map_file, "w", encoding="utf-8") as f:
                for section_name, section_value in section.items():
                    new_map = new_section.get(section_name, {})
                    for var_name, addr in section_value.items():
                        ori_addr = addr
                        opt_addr = new_map.get(var_name, None)
                        if opt_addr and ori_addr != opt_addr:
                            f.write(f"{ori_addr:<25} {opt_addr:<25}\n")
            
            return True
        except Exception as e:
            self.logger.error(f"步骤8失败: {e}")
            return False
            
    def step9_parse_address_replace(self, input_csv_path: str, section_dirs: List[Path]) -> bool:
        """步骤9: 地址替换（可选）"""
        self.logger.info("=== 步骤9: 地址替换 ===")
        try:
            df_data = read_csv_data(input_csv_path)
            if df_data is None:
                self.logger.warning("无法读取CSV文件，跳过地址替换步骤")
                return True
                
            for i, section_dir in enumerate(section_dirs):
                map_file = section_dir / "nested_fields_address_map.txt"
                if not map_file.exists():
                    continue
                    
                output_file = section_dir / f"address_replaced.csv"
                
                data_size_mb = df_data.memory_usage(deep=True).sum() / (1024 * 1024)
                use_chunked = data_size_mb > 500
                
                result_df = process_address_replacement(
                    df_data,
                    str(map_file),
                    str(output_file),
                    address_column='address',
                    use_chunked=use_chunked
                )
                
                if result_df is not None:
                    self.logger.info(f"{section_dir} 地址替换完成")
                    
            return True
        except Exception as e:
            self.logger.error(f"步骤9失败: {e}")
            return False
            
    def run_pipeline(self, input_csv_path: str, section_json_path: str, 
                    window_size: int = 10, top_k: int = 10, top_n: int = 40, repalce_address: bool = False, step: int = 0) -> bool:
        """运行完整流程"""
        self.logger.info("开始执行集成化数据流图分析流程")
        
        try:
            # 步骤1-3: 数据预处理
            if step < 1:
                if not self.step1_parse_var_trace(input_csv_path, window_size):
                    return False
            if step < 2:
                if not self.step2_struct_pattern():
                    return False
            if step < 3:    
                if not self.step3_parse_all_section(section_json_path):
                    return False
            # 步骤4: 生成DFG
            if step < 4:
                dot_files = self.step4_struct_array_dfg(top_k, top_n)
                if not dot_files:
                    return False
                
            # 获取边数最多的前K个图
            top_graphs = self.get_top_graphs_by_edges(top_k)
            self.logger.info(f"选择前{len(top_graphs)}个边数最多的图进行处理")
            
            # 处理每个选中的图
            section_dirs = []
            for i, graph_info in enumerate(top_graphs):
                if self.process_single_section(graph_info, step):
                    struct_var, dot_path, edge_count = graph_info
                    section_dirs.append(self.base_output_dir / "nested-fields" / struct_var)
                    
            # 步骤9: 地址替换（可选）
            if repalce_address:
                self.step9_parse_address_replace(input_csv_path, section_dirs)
                
            self.logger.info("流程执行完成！")
            self.logger.info(f"结果保存在: {self.base_output_dir}")
            return True
            
        except Exception as e:
            self.logger.error(f"流程执行失败: {e}")
            traceback.print_exc()
            return False


def main():
    parser = argparse.ArgumentParser(description="集成化数据流图分析流程")
    parser.add_argument('input_csv', help='输入CSV文件路径')
    parser.add_argument('section_json', help='数据段 JSON文件路径') 
    parser.add_argument('--window_size', '-w', type=int, default=10, help='窗口大小')
    parser.add_argument('--top_k', '-k', type=int, default=5, help='选择前K个边数最多的图')
    parser.add_argument('--top_n', '-n', type=int, default=40, help='每个变量处理访存数量前n的线程')
    parser.add_argument('--output_dir', '-o', default='./output', help='输出目录')
    parser.add_argument('--repalce_address', '-r', type=bool, default=False, help='替换原始Trace地址')
    parser.add_argument('--step', '-s', type=int, default=0, help='跳过前几个步骤')
    
    args = parser.parse_args()
    
    # 创建流程实例并运行
    pipeline = IntegratedPipeline(args.output_dir)
    success = pipeline.run_pipeline(
        input_csv_path=args.input_csv,
        section_json_path=args.section_json,
        window_size=args.window_size,
        top_k=args.top_k,
        top_n=args.top_n,
        repalce_address=args.repalce_address,
        step=args.step
    )
    
    if success:
        print("执行成功")
        sys.exit(0)
    else:
        print("执行失败")
        sys.exit(1)


if __name__ == "__main__":
    main()