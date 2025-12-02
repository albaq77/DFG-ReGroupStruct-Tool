#!/usr/bin/env python3

import sys
import json
import logging
import argparse
import traceback
import pickle
from pathlib import Path
from typing import Dict, List, Tuple, Optional
import re

# 导入各个模块的主要类和函数
try:
    from _2_struct_pattern import parse_json_file
    from _6_struct_regroup import StructReorganizer
    from _7_parse_nested_fields import parse_nested_fields
    from _9_parse_address_replace import process_address_replacement, read_data_file as read_csv_data
except ImportError as e:
    # 假设这些模块在实际环境中是可用的
    class DummyClass:
        def __init__(self, *args, **kwargs): pass
        def reorganize_struct(self, *args, **kwargs): return {}
    
    def parse_json_file(file_path): 
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return {}
    def parse_nested_fields(data, var): return {}
    def process_address_replacement(*args, **kwargs): return None
    def read_csv_data(path): return None

    # 如果实际运行需要，请取消下面两行的注释
    # logging.error(f"导入模块失败: {e}")
    # sys.exit(1)
    
    # 仅为演示修改逻辑，使用默认的导入错误处理
    StructReorganizer = DummyClass
    logging.warning(f"使用模拟模块替代实际导入失败的模块: {e}")


# --- 步骤编号常量定义 ---
STEP_PKL_LOAD = 5
STEP_STRUCT_REGROUP = 6
STEP_PARSE_NESTED_FIELDS = 7
STEP_REPLACE_ADDRESS_MAP = 8
STEP_PARSE_ADDRESS_REPLACE = 9
# -------------------------

class MultiThreadPartitionProcessor:
    """多线程分区处理流程，支持断点续传/步骤跳过"""
    
    def __init__(self, base_output_dir: str = "./output"):
        self.base_output_dir = Path(base_output_dir)
        self.setup_logging()
        # 存储步骤执行状态
        self.steps_to_run: List[int] = [] 
        
    def setup_logging(self):
        """设置日志配置"""
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler('multithread_pipeline.log'),
                logging.StreamHandler()
            ]
        )
        self.logger = logging.getLogger(__name__)

    def format_struct_var_name(self, struct_var: str) -> str:
        """格式化结构体变量名"""
        # 保持原逻辑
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
    
    def _cleanup_intermediate_files(self, thread_dir: Path):
        """
        清理指定线程目录下的中间文件：
        nested_fields_address_map.txt
        nested_fields_new.json
        nested_fields.json
        """
        files_to_delete = [
            thread_dir / "nested_fields_address_map.txt",
            thread_dir / "nested_fields_new.json",
            thread_dir / "nested_fields.json",
        ]

        self.logger.info(f"清理 {thread_dir.name} 中间文件...")
        deleted_count = 0
        for file_path in files_to_delete:
            if file_path.exists():
                try:
                    file_path.unlink()  # 删除文件
                    deleted_count += 1
                except Exception as e:
                    self.logger.warning(f"无法删除文件 {file_path.name}: {e}")
            else:
                pass # self.logger.debug(f"文件 {file_path.name} 不存在，跳过删除")
        
        self.logger.info(f"成功清理了 {deleted_count} 个中间文件。")

    def load_pkl_partition(self, pkl_path: Path) -> Optional[Dict]:
        """加载pkl分区文件"""
        # 保持原逻辑
        try:
            with open(pkl_path, 'rb') as f:
                partitions = pickle.load(f)
            
            converted_partitions = {}
            for partition_id, node_list in partitions.items():
                converted_nodes = []
                for node_id in node_list:
                    if isinstance(node_id, str):
                        try:
                            converted_nodes.append(int(node_id))
                        except ValueError:
                            converted_nodes.append(node_id)
                    else:
                        converted_nodes.append(node_id)
                converted_partitions[partition_id] = converted_nodes
            
            return converted_partitions
        except Exception as e:
            self.logger.error(f"加载pkl文件失败 {pkl_path}: {e}")
            return None

    def process_single_thread_partition(self, struct_var: str, thread_id: str, 
                                        pkl_path: Path, dot_path: Path, df_data) -> bool:
        """处理单个线程的分区文件"""
        self.logger.info(f"=== 处理 {struct_var} - Thread {thread_id} ===")
        
        # 定义线程特定输出目录
        thread_dir = self.base_output_dir / "nested-fields" / struct_var / f"thread_{thread_id}"
        thread_dir.mkdir(parents=True, exist_ok=True)
        
        try:
            partitions = None
            partitions_file = thread_dir / "partitions.json"
            
            # 步骤5/6的中间依赖: 加载pkl分区并保存partitions.json
            if STEP_PKL_LOAD in self.steps_to_run or STEP_STRUCT_REGROUP in self.steps_to_run:
                if not partitions_file.exists():
                    self.logger.info(f"[S{STEP_PKL_LOAD}] 加载pkl分区...")
                    partitions = self.load_pkl_partition(pkl_path)
                    if partitions is None:
                        return False
                    
                    # 仅在需要时生成依赖文件
                    if STEP_STRUCT_REGROUP in self.steps_to_run:
                        with open(partitions_file, 'w', encoding='utf-8') as f:
                            json.dump(partitions, f, indent=2, ensure_ascii=False)
                        self.logger.info(f"[S{STEP_PKL_LOAD}] {partitions_file.name} 保存成功")
                else:
                    self.logger.info(f"[S{STEP_PKL_LOAD}] {partitions_file.name} 已存在，跳过pkl加载/保存")

            # 步骤6: 结构重组 (依赖 partitions.json)
            if STEP_STRUCT_REGROUP in self.steps_to_run:
                if not self.step6_struct_regroup(str(dot_path), struct_var, thread_dir):
                    return False
            else:
                self.logger.info(f"[S{STEP_STRUCT_REGROUP}] 跳过结构重组步骤")
                
            # 步骤7: 解析嵌套字段 (依赖 new_struct_hybrid.json, struct.json)
            if STEP_PARSE_NESTED_FIELDS in self.steps_to_run:
                if not self.step7_parse_nested_fields(struct_var, thread_dir):
                    return False
            else:
                self.logger.info(f"[S{STEP_PARSE_NESTED_FIELDS}] 跳过解析嵌套字段步骤")
            
            # 步骤8: 替换地址映射 (依赖 nested_fields.json, nested_fields_new.json)
            if STEP_REPLACE_ADDRESS_MAP in self.steps_to_run:
                if not self.step8_replace_address_map(thread_dir):
                    return False
            else:
                self.logger.info(f"[S{STEP_REPLACE_ADDRESS_MAP}] 跳过替换地址映射步骤")

            if STEP_PARSE_ADDRESS_REPLACE in self.steps_to_run:
                if not self.step9_single_parse_address_replace(df_data, thread_dir):
                    return False
            else:
                self.logger.info(f"[S{STEP_PARSE_ADDRESS_REPLACE}] 跳过地址替换步骤")
        
            
            self.logger.info(f"{struct_var} - Thread {thread_id} 处理完成")
            return True
            
        except Exception as e:
            self.logger.error(f"处理 {struct_var} - Thread {thread_id} 失败: {e}")
            traceback.print_exc()
            return False

    def step6_struct_regroup(self, dot_path: str, struct_var: str, thread_dir: Path) -> bool:
        """步骤6: 结构重组"""
        self.logger.info(f"[S{STEP_STRUCT_REGROUP}] 开始结构重组...")
        output_file_new_struct = thread_dir / "new_struct_hybrid.json"
        
        if output_file_new_struct.exists():
            self.logger.info(f"[S{STEP_STRUCT_REGROUP}] {output_file_new_struct.name} 已存在，跳过步骤6")
            return True
        
        try:
            struct_file = self.base_output_dir / "resolved_static_table.json"
            partitions_file = thread_dir / "partitions.json"
            output_file_struct = thread_dir / "struct.json"
            
            # 从resolved_static_table.json中提取对应的struct数据 (仅在需要时读取)
            formatted_struct_var = self.format_struct_var_name(struct_var)
            all_structs = parse_json_file(str(struct_file))
            struct_data = {formatted_struct_var: all_structs.get(formatted_struct_var, {})}
            
            # 保存依赖文件
            if not output_file_struct.exists():
                with open(output_file_struct, 'w', encoding='utf-8') as f:
                    json.dump(struct_data, f, indent=2, ensure_ascii=False)
            
            reorganizer = StructReorganizer(
                struct_data=struct_data,
                dot_file_path=dot_path,
                partitions=parse_json_file(str(partitions_file))
            )
            
            new_struct = reorganizer.reorganize_struct(formatted_struct_var)
            
            # 保存中间结果 (new_struct_hybrid.json)
            with open(output_file_new_struct, 'w', encoding='utf-8') as f:
                json.dump(new_struct, f, indent=2, ensure_ascii=False)
            
            # 保存分区节点标签 (partitions_node.json)
            partitions_node = {
                pid: [reorganizer.node_id_to_label[nid] for nid in node_list] 
                for pid, node_list in reorganizer.partitions.items()
            }
            with open(thread_dir / "partitions_node.json", 'w', encoding='utf-8') as f:
                json.dump(partitions_node, f, indent=2, ensure_ascii=False)
            
            self.logger.info(f"[S{STEP_STRUCT_REGROUP}] 结构重组完成，结果保存在 {output_file_new_struct.name}")
            return True
        except Exception as e:
            self.logger.error(f"[S{STEP_STRUCT_REGROUP}] 步骤6失败: {e}")
            traceback.print_exc()
            return False

    def step7_parse_nested_fields(self, struct_var: str, thread_dir: Path) -> bool:
        """步骤7: 解析嵌套字段"""
        self.logger.info(f"[S{STEP_PARSE_NESTED_FIELDS}] 开始解析嵌套字段...")
        output_file_new = thread_dir / "nested_fields_new.json"
        
        if output_file_new.exists():
            self.logger.info(f"[S{STEP_PARSE_NESTED_FIELDS}] {output_file_new.name} 已存在，跳过步骤7")
            return True
        
        try:
            formatted_struct_var = self.format_struct_var_name(struct_var)
            
            # 原始结构 (依赖 struct.json)
            struct_file = thread_dir / "struct.json"
            structs = parse_json_file(str(struct_file))
            nested_fields_old = parse_nested_fields(structs.get(formatted_struct_var, {}), formatted_struct_var)
            with open(thread_dir / "nested_fields.json", 'w', encoding='utf-8') as f:
                json.dump(nested_fields_old, f, indent=2, ensure_ascii=False)
            
            # 新结构 (依赖 new_struct_hybrid.json)
            new_struct_file = thread_dir / "new_struct_hybrid.json"
            new_structs = parse_json_file(str(new_struct_file))
            nested_fields_new = parse_nested_fields(new_structs.get(formatted_struct_var, {}), formatted_struct_var)
            
            # 保存中间结果 (nested_fields_new.json)
            with open(output_file_new, 'w', encoding='utf-8') as f:
                json.dump(nested_fields_new, f, indent=2, ensure_ascii=False)
            
            self.logger.info(f"[S{STEP_PARSE_NESTED_FIELDS}] 解析嵌套字段完成，结果保存在 {output_file_new.name}")
            return True
        except Exception as e:
            self.logger.error(f"[S{STEP_PARSE_NESTED_FIELDS}] 步骤7失败: {e}")
            traceback.print_exc()
            return False

    def step8_replace_address_map(self, thread_dir: Path) -> bool:
        """步骤8: 替换地址映射"""
        self.logger.info(f"[S{STEP_REPLACE_ADDRESS_MAP}] 开始生成地址映射文件...")
        map_file = thread_dir / "nested_fields_address_map.txt"

        if map_file.exists():
            self.logger.info(f"[S{STEP_REPLACE_ADDRESS_MAP}] {map_file.name} 已存在，跳过步骤8")
            return True
        
        try:
            new_section_file = thread_dir / "nested_fields_new.json"
            old_section_file = thread_dir / "nested_fields.json"
            
            new_section = parse_json_file(str(new_section_file))
            section = parse_json_file(str(old_section_file))
            
            # 生成中间结果 (nested_fields_address_map.txt)
            with open(map_file, "w", encoding="utf-8") as f:
                for section_name, section_value in section.items():
                    new_map = new_section.get(section_name, {})
                    for var_name, addr in section_value.items():
                        ori_addr = addr
                        opt_addr = new_map.get(var_name, None)
                        if opt_addr and ori_addr != opt_addr:
                            f.write(f"{ori_addr:<25} {opt_addr:<25}\n")
            
            self.logger.info(f"[S{STEP_REPLACE_ADDRESS_MAP}] 地址映射文件生成完成，保存在 {map_file.name}")
            return True
        except Exception as e:
            self.logger.error(f"[S{STEP_REPLACE_ADDRESS_MAP}] 步骤8失败: {e}")
            traceback.print_exc()
            return False
        
    def step9_single_parse_address_replace(self, df_data, thread_dir: Path) -> bool:
        """步骤9: 地址替换（可选）"""
        self.logger.info(f"=== [S{STEP_PARSE_ADDRESS_REPLACE}] 步骤9: 地址替换 ===")
        if STEP_PARSE_ADDRESS_REPLACE not in self.steps_to_run:
            self.logger.info(f"[S{STEP_PARSE_ADDRESS_REPLACE}] 跳过地址替换步骤")
            return True

        try:
            if df_data is None:
                self.logger.warning("无法读取CSV文件，跳过地址替换步骤")
                return True
            
            map_file = thread_dir / "nested_fields_address_map.txt"
            output_file = thread_dir / "address_replaced.csv"
                
            if not map_file.exists():
                self.logger.warning(f"跳过 {thread_dir.name}：未找到映射文件 {map_file.name}")
                
            if output_file.exists():
                self.logger.info(f"跳过 {thread_dir.name}：结果文件 {output_file.name} 已存在")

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
                self.logger.info(f"{thread_dir.name} 地址替换完成，结果保存在 {output_file.name}")

            self._cleanup_intermediate_files(thread_dir)

            return True
        except Exception as e:
            self.logger.error(f"[S{STEP_PARSE_ADDRESS_REPLACE}] 步骤9失败: {e}")
            traceback.print_exc()
            return False

    def step9_parse_address_replace(self, input_csv_path: str, thread_dirs: List[Path]) -> bool:
        """步骤9: 地址替换（可选）"""
        self.logger.info(f"=== [S{STEP_PARSE_ADDRESS_REPLACE}] 步骤9: 地址替换 ===")
        if STEP_PARSE_ADDRESS_REPLACE not in self.steps_to_run:
            self.logger.info(f"[S{STEP_PARSE_ADDRESS_REPLACE}] 跳过地址替换步骤")
            return True

        try:
            df_data = read_csv_data(input_csv_path)
            if df_data is None:
                self.logger.warning("无法读取CSV文件，跳过地址替换步骤")
                return True
            
            success_count = 0
            for thread_dir in thread_dirs:
                map_file = thread_dir / "nested_fields_address_map.txt"
                output_file = thread_dir / "address_replaced.csv"
                
                if not map_file.exists():
                    self.logger.warning(f"跳过 {thread_dir.name}：未找到映射文件 {map_file.name}")
                    continue
                
                if output_file.exists():
                    self.logger.info(f"跳过 {thread_dir.name}：结果文件 {output_file.name} 已存在")
                    success_count += 1
                    continue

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
                    self.logger.info(f"{thread_dir.name} 地址替换完成，结果保存在 {output_file.name}")
                    success_count += 1
                self._cleanup_intermediate_files(thread_dir)
            
            self.logger.info(f"共成功完成 {success_count} 个线程的地址替换")
            return True
        except Exception as e:
            self.logger.error(f"[S{STEP_PARSE_ADDRESS_REPLACE}] 步骤9失败: {e}")
            traceback.print_exc()
            return False

    def run_multithread_pipeline(self, struct_var: str, pkl_dir: Path, 
                                 replace_address: bool = False, 
                                 input_csv_path: Optional[str] = None,
                                 steps_to_run: List[int] = [6, 7, 8, 9]) -> bool:
        """运行多线程分区处理流程"""
        self.steps_to_run = steps_to_run
        self.logger.info(f"开始处理结构体 {struct_var} 的多线程分区，执行步骤: {self.steps_to_run}")
        
        try:
            # 获取对应的dot文件路径
            safe_struct_name = re.sub(r'[^\w\-_.]', '_', struct_var)
            dot_dir = self.base_output_dir / "pattern-dot" / safe_struct_name
            
            # 查找所有pkl文件
            pkl_files = sorted(pkl_dir.glob("*.pkl"))
            if not pkl_files:
                self.logger.error(f"在 {pkl_dir} 中未找到pkl文件")
                return False
            
            self.logger.info(f"找到 {len(pkl_files)} 个pkl分区文件")
            
            # 处理每个pkl文件
            thread_dirs = []
            df_data = read_csv_data(input_csv_path)
            for pkl_file in pkl_files:
                thread_id = pkl_file.stem
                
                dot_file = dot_dir / f"{thread_id}.dot"
                if not dot_file.exists():
                    self.logger.warning(f"未找到对应的dot文件: {dot_file}")
                    continue
                
                if self.process_single_thread_partition(struct_var, thread_id, pkl_file, dot_file, df_data):
                    # 只有成功处理的线程目录才用于步骤9
                    thread_dir = self.base_output_dir / "nested-fields" / struct_var / f"thread_{thread_id}"
                    thread_dirs.append(thread_dir)
            
            # # 步骤9: 地址替换（可选）- 这是一个聚合步骤
            # if replace_address and input_csv_path:
            #     self.step9_parse_address_replace(input_csv_path, thread_dirs)
            
            self.logger.info(f"结构体 {struct_var} 处理完成！")
            self.logger.info(f"成功处理了 {len(thread_dirs)} 个线程分区")
            return True
            
        except Exception as e:
            self.logger.error(f"流程执行失败: {e}")
            traceback.print_exc()
            return False

# 解析步骤参数的辅助函数
def parse_steps(steps_str: str) -> List[int]:
    """解析步骤字符串，支持'6,7,8'或'6-8'格式"""
    steps = set()
    parts = steps_str.split(',')
    for part in parts:
        part = part.strip()
        if '-' in part:
            try:
                start, end = map(int, part.split('-'))
                steps.update(range(start, end + 1))
            except ValueError:
                raise argparse.ArgumentTypeError(f"步骤范围格式错误: {part}")
        else:
            try:
                steps.add(int(part))
            except ValueError:
                raise argparse.ArgumentTypeError(f"步骤编号格式错误: {part}")
    
    valid_steps = {STEP_STRUCT_REGROUP, STEP_PARSE_NESTED_FIELDS, STEP_REPLACE_ADDRESS_MAP, STEP_PARSE_ADDRESS_REPLACE}
    
    # 增加对 step 5 的隐式依赖，如果运行 6, 7, 8 中的任何一个，都需要加载 pkl 文件 (Step 5)
    if any(s in steps for s in [STEP_STRUCT_REGROUP, STEP_PARSE_NESTED_FIELDS, STEP_REPLACE_ADDRESS_MAP]):
        steps.add(STEP_PKL_LOAD)

    # 过滤掉不在预定义范围内的步骤
    final_steps = sorted([s for s in steps if s in valid_steps or s == STEP_PKL_LOAD])

    if not final_steps:
        raise argparse.ArgumentTypeError(f"未指定有效的执行步骤。有效步骤: {sorted(list(valid_steps))}")

    return final_steps

def main():
    parser = argparse.ArgumentParser(description="多线程分区处理流程，支持步骤跳过和断点续传")
    parser.add_argument('struct_var', help='结构体变量名')
    parser.add_argument('pkl_dir', help='pkl分区文件所在目录路径')
    parser.add_argument('--output_dir', '-o', default='./output', help='输出目录（包含已有的前置文件）')
    parser.add_argument('--replace_address', '-r', type=lambda x: x.lower() == 'true', default=True, help='是否替换原始Trace地址 (True/False)')
    parser.add_argument('--input_csv', '-i', default=None, help='输入CSV文件路径（地址替换时需要）')
    parser.add_argument('--steps', '-s', default='6-9', type=parse_steps, 
                        help=f'要执行的步骤，支持逗号分隔(如: 6,8)或范围(如: 6-9)。有效步骤: 6, 7, 8, 9. 默认: 6-9')
    

    args = parser.parse_args()
    # 在实际命令行执行时，应删除以下行
    # args = parser.parse_args(['section_path_id_31.path_id_31', 
    #                           'D:\\graduate\\codeProgram\\HUAWEIProject\\DFG-ReGroupStruct-Tool\\output\\pattern-dot\\section_path_id_31.path_id_31\\pkl-thread',
    #                           '-i', 'D:\\graduate\\benchmark\\HuaWei3\\desensitized_v3_removed.csv',
    #                           '-s', '6-9' # 例如，如果步骤7和8已经完成，可以设置为 '6,9' 或 '6-6,9-9'
    #                           ]) 
    
    # 验证pkl目录
    pkl_dir = Path(args.pkl_dir)
    if not pkl_dir.exists():
        print(f"错误: pkl目录不存在: {pkl_dir}")
        sys.exit(1)
    
    # 创建处理器实例并运行
    processor = MultiThreadPartitionProcessor(args.output_dir)
    success = processor.run_multithread_pipeline(
        struct_var=args.struct_var,
        pkl_dir=pkl_dir,
        replace_address=args.replace_address,
        input_csv_path=args.input_csv,
        steps_to_run=args.steps
    )
    
    if success:
        print("执行成功")
        sys.exit(0)
    else:
        print("执行失败")
        sys.exit(1)

if __name__ == "__main__":
    main()