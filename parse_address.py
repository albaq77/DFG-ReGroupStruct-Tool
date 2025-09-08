from output_file import export_to_file, parse_json_file
import logging
from typing import Dict, Any
from pathlib import Path

def parse_source_layout_by_address(variables_data: Dict[str, Dict[str, Any]], 
                                 mem_line_size: int = 64) -> Dict[str, Dict[str, Any]]:
    """
    根据地址解析源代码内存布局
    
    Args:
        variables_data: 字典格式的变量信息，包含name, size, address, id等字段
        mem_line_size: 内存行大小，默认64字节
        
    Returns:
        Dict: 内存布局信息，按内存行组织
    """
    if not variables_data:
        logging.warning("输入的变量数据为空")
        return {}
    
    all_variables = []
    
    # 处理输入的变量数据
    for var_id, var_info in variables_data.items():
        try:
            var_name = var_info.get('name', f'var_{var_id}')
            var_size = var_info.get('size', 0)
            var_address = var_info.get('address')
            
            if var_address is None:
                logging.warning(f"变量 {var_name} 缺少地址信息，跳过")
                continue
            
            # 统一处理地址格式为数字
            address_int = normalize_address_to_int(var_address)
            
            var_entry = {
                'name': var_name,
                'size': var_size,
                'address': address_int,
                'is_array': True if var_name.startswith("Array") else False,
            }
            
            all_variables.append(var_entry)
            
        except Exception as e:
            logging.error(f"处理变量 {var_id} 时出错: {e}")
            continue
    
    if not all_variables:
        logging.warning("没有有效的变量数据")
        return {}
    
    # 按地址排序
    all_variables.sort(key=lambda x: x['address'])
    
    # 基于实际地址分配到memory lines
    source_struct_layout = {}
    
    for var in all_variables:
        try:
            var_address_int = var['address']
            memory_line_index = var_address_int // mem_line_size
            memory_line_key = f"memoryLine_{memory_line_index}"
            
            # 初始化内存行
            if memory_line_key not in source_struct_layout:
                line_start = memory_line_index * mem_line_size
                line_end = line_start + mem_line_size - 1
                source_struct_layout[memory_line_key] = {
                    'address_range': f"{line_start}-{line_end}",
                    'line_start': line_start,
                    'line_end': line_end,
                    'variables': {},
                    'total_size': 0
                }
            
            # 添加变量信息
            var_info_dict = {
                'size': var['size'],
                'address': var['address'],
                'is_array': var['is_array'],
                'offset_in_line': var_address_int % mem_line_size
            }
            
            source_struct_layout[memory_line_key]['variables'][var['name']] = var_info_dict
            source_struct_layout[memory_line_key]['total_size'] += var['size']
            
        except Exception as e:
            logging.error(f"处理变量 {var['name']} 时出错: {e}")
            continue
    
    logging.info(f"成功处理 {len(all_variables)} 个变量，生成 {len(source_struct_layout)} 个内存行")
    return source_struct_layout


def normalize_address_to_int(address: Any) -> int:
    """
    统一地址格式为整数
    
    Args:
        address: 地址值，可以是int、str（十进制或十六进制）
        
    Returns:
        int: 地址的整数值
    """
    if isinstance(address, int):
        return address
    elif isinstance(address, str):
        # 移除可能的空格
        address = address.strip()
        
        # 处理十六进制格式
        if address.startswith('0x') or address.startswith('0X'):
            try:
                return int(address, 16)
            except ValueError:
                raise ValueError(f"无效的十六进制地址格式: {address}")
        else:
            # 尝试作为十进制数字处理
            try:
                return int(address)
            except ValueError:
                # 如果十进制失败，尝试作为十六进制处理
                try:
                    return int(address, 16)
                except ValueError:
                    raise ValueError(f"无效的地址格式: {address}")
    else:
        raise ValueError(f"不支持的地址类型: {type(address)}")


def analyze_memory_layout(layout: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """
    分析内存布局统计信息
    
    Args:
        layout: 内存布局信息
        
    Returns:
        Dict: 统计信息
    """
    stats = {
        'total_memory_lines': len(layout),
        'total_variables': 0,
        'total_memory_used': 0,
        'memory_lines': [],
        'fragmentation_info': {}
    }
    
    for line_key, line_info in layout.items():
        var_count = len(line_info['variables'])
        line_size = line_info['total_size']
        
        stats['total_variables'] += var_count
        stats['total_memory_used'] += line_size
        
        line_stats = {
            'line_key': line_key,
            'address_range': line_info['address_range'],
            'variable_count': var_count,
            'used_size': line_size,
            'utilization': line_size / 64 * 100  # 假设64字节为一行
        }
        
        stats['memory_lines'].append(line_stats)
    
    # 计算平均利用率
    if stats['memory_lines']:
        avg_utilization = sum(line['utilization'] for line in stats['memory_lines']) / len(stats['memory_lines'])
        stats['average_utilization'] = avg_utilization
    
    return stats


def main():
    """处理完整的变量数据"""
    logging.basicConfig(
        level=logging.INFO, 
        format='%(asctime)s - %(levelname)s - %(message)s',
    )
    
    try:
        # 使用Path进行更好的路径处理
        base_path = Path('/mnt/hgfs/graduate/codeProgram/HUAWEIProject/DFG-NewGraph-Changer-main/BBDyAnalysis/PrintToDfg/')
        input_file = base_path / "vars_dict.json"
        output_file = base_path / "source_address_layout.json"
        stats_file = base_path / "memory_layout_stats.json"
        
        # 检查输入文件是否存在
        if not input_file.exists():
            raise FileNotFoundError(f"输入文件不存在: {input_file}")
        
        logging.info(f"开始处理文件: {input_file}")
        
        # 读取变量数据
        variables_data = parse_json_file(str(input_file))
        
        if not variables_data:
            raise ValueError("读取的变量数据为空")
        
        # 解析内存布局
        layout = parse_source_layout_by_address(variables_data, mem_line_size=64)
        
        if not layout:
            raise ValueError("生成的内存布局为空")
        
        # 导出布局信息
        export_to_file(layout, str(output_file))
        logging.info(f"内存布局已导出到: {output_file}")
        
        # 分析统计信息
        stats = analyze_memory_layout(layout)
        export_to_file(stats, str(stats_file))
        logging.info(f"统计信息已导出到: {stats_file}")
        
        # 打印摘要信息
        print(f"\n{'='*50}")
        print(f"处理完成!")
        print(f"{'='*50}")
        print(f"处理的变量数量: {len(variables_data)}")
        print(f"生成的内存行数: {len(layout)}")
        print(f"总内存使用量: {stats['total_memory_used']} 字节")
        print(f"平均内存利用率: {stats.get('average_utilization', 0):.2f}%")
        print(f"{'='*50}")
        
    except FileNotFoundError as e:
        logging.error(f"文件不存在: {e}")
    except ValueError as e:
        logging.error(f"数据错误: {e}")
    except Exception as e:
        logging.error(f"处理失败: {e}")
        raise


if __name__ == "__main__":  # 修复了这里的语法错误
    main()