import argparse
import logging
from collections import defaultdict, OrderedDict
import pandas as pd
import os
from output_file import export_to_file
import numpy as np


def load_address_mapping(map_file_path):
    """
    加载地址映射文件，构建高效的字典映射
    
    Parameters:
    map_file_path (str): map.txt文件路径
    
    Returns:
    dict: 地址映射字典 {old_address: new_address}
    """
    print(f"开始加载映射文件: {map_file_path}")
    
    address_map = {}
    
    try:
        with open(map_file_path, 'r', encoding='utf-8') as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                
                # 按空格分割，取第一个和第二个地址
                parts = line.split()
                if len(parts) >= 2:
                    old_addr = parts[0].strip()
                    new_addr = parts[1].strip()
                    address_map[old_addr] = new_addr
                
                # # 每100万行打印一次进度
                # if line_num % 1000000 == 0:
                #     print(f"已处理 {line_num:,} 行映射")
    
    except FileNotFoundError:
        print(f"映射文件未找到: {map_file_path}")
        return {}
    except Exception as e:
        print(f"读取映射文件时出错: {e}")
        return {}
    
    return address_map

def read_data_file(file_path):
    """
    读取xlsx或csv文件
    
    Parameters:
    file_path (str): 文件路径
    
    Returns:
    pandas.DataFrame: 读取的数据
    """
    try:
        # 获取文件扩展名
        file_extension = os.path.splitext(file_path)[1].lower()
        
        if file_extension.startswith('.xls'):
            # 读取Excel文件
            df = pd.read_excel(file_path)
            return df
            
        elif file_extension == '.csv':
            # 先读取一小部分数据来检查文件大小和结构
            try:
                # 尝试读取前几行来确定文件结构
                sample_df = pd.read_csv(file_path, nrows=5, encoding='utf-8')
            except UnicodeDecodeError:
                sample_df = pd.read_csv(file_path, nrows=5, encoding='gbk')
            # 检查文件大小
            file_size = os.path.getsize(file_path) / (1024 * 1024)  # MB
            
            # 根据文件大小决定是否分块读取
            if file_size > 100:  # 大于100MB时分块读取
                chunk_list = []
                chunk_size = 1000000  # 每次读取100万行
                
                try:
                    reader = pd.read_csv(file_path, 
                                       usecols=['address'], 
                                       encoding='utf-8',
                                       chunksize=chunk_size)
                except UnicodeDecodeError:
                    reader = pd.read_csv(file_path, 
                                       usecols=['address'], 
                                       encoding='gbk',
                                       chunksize=chunk_size)
                # 处理每个chunk
                for i, chunk in enumerate(reader):
                    chunk_list.append(chunk)
                
                # 合并所有chunks
                df = pd.concat(chunk_list, ignore_index=True)
                
            else:
                # 文件不大，直接读取
                try:
                    df = pd.read_csv(file_path, 
                                   usecols=['address'], 
                                   encoding='utf-8')
                except UnicodeDecodeError:
                    df = pd.read_csv(file_path,
                                   usecols=['address'], 
                                   encoding='gbk')
            df.to_csv(os.path.join(os.path.dirname(file_path), f'output_chunk_pid.csv'), index=False)
            return df
            
        else:
            raise ValueError(f"不支持的文件格式: {file_extension}")
    
    except FileNotFoundError:
        print(f"文件未找到: {file_path}")
        return None
    except Exception as e:
        print(f"读取文件时出错: {e}")
        return None

def replace_addresses_efficiently(df, address_map, address_column='address', batch_size=1000000):
    """
    高效地替换DataFrame中的地址
    
    Parameters:
    df (pandas.DataFrame): 包含地址的DataFrame
    address_map (dict): 地址映射字典
    address_column (str): 地址列名，默认为'address'
    batch_size (int): 批处理大小，默认100万行
    
    Returns:
    pandas.DataFrame: 替换后的DataFrame
    """
    
    if address_column not in df.columns:
        print(f"错误: 列 '{address_column}' 不存在于DataFrame中")
        return df
    
    # 如果映射字典为空，直接返回原DataFrame
    if not address_map:
        print("警告: 地址映射为空，返回原数据")
        return df
    
    # 统计替换前的情况
    original_addresses = set(df[address_column].astype(str))
    mappable_addresses = original_addresses.intersection(set(address_map.keys()))
    print(f"可替换的地址数量: {len(mappable_addresses):,} / {len(original_addresses):,}")
    
    # 使用pandas的map方法进行高效替换
    # 先将地址列转为字符串类型确保一致性
    df_copy = df.copy()
    df_copy[address_column] = df_copy[address_column].astype(str)
    
    # 使用map方法，未找到映射的保持原值
    df_copy[address_column] = df_copy[address_column].map(address_map).fillna(df_copy[address_column])
    
    # 验证替换结果
    replaced_count = sum(df[address_column].astype(str) != df_copy[address_column])
    
    return df_copy

def replace_addresses_chunked(df, address_map, address_column='address', chunk_size=1000000):
    """
    分块处理大数据的地址替换（内存友好版本）
    
    Parameters:
    df (pandas.DataFrame): 包含地址的DataFrame
    address_map (dict): 地址映射字典
    address_column (str): 地址列名
    chunk_size (int): 每个块的大小
    
    Returns:
    pandas.DataFrame: 替换后的DataFrame
    """
    print(f"使用分块处理，块大小: {chunk_size:,}")
    
    processed_chunks = []
    total_rows = len(df)
    
    for i in range(0, total_rows, chunk_size):
        end_idx = min(i + chunk_size, total_rows)
        chunk = df.iloc[i:end_idx].copy()
        
        print(f"处理块 {i//chunk_size + 1}/{(total_rows-1)//chunk_size + 1}: "
              f"行 {i:,} 到 {end_idx-1:,}")
        
        # 替换当前块的地址
        chunk[address_column] = chunk[address_column].astype(str)
        chunk[address_column] = chunk[address_column].map(address_map).fillna(chunk[address_column])
        
        processed_chunks.append(chunk)
    
    # 合并所有处理过的块
    result_df = pd.concat(processed_chunks, ignore_index=True)

    return result_df

def process_address_replacement(df_data, map_file_path, output_file_path, 
                              address_column='address', use_chunked=False):
    """
    完整的地址替换流程
    
    Parameters:
    df_data (pandas.DataFrame): 输入的DataFrame
    map_file_path (str): 地址映射文件路径
    output_file_path (str): 输出文件路径
    address_column (str): 地址列名
    use_chunked (bool): 是否使用分块处理（适用于内存不足的情况）
    
    Returns:
    pandas.DataFrame: 处理后的DataFrame
    """
    
    
    address_map = load_address_mapping(map_file_path)
    if not address_map:
        return None
    

    if address_column in df_data.columns:
        unique_addresses = df_data[address_column].nunique()
    
    # 3. 进行地址替换
    if use_chunked:
        # 使用分块处理（节省内存）
        result_df = replace_addresses_chunked(df_data, address_map, address_column)
    else:
        # 使用向量化处理（更快但需要更多内存）
        result_df = replace_addresses_efficiently(df_data, address_map, address_column)

    try:
        
        # 确保输出目录存在
        output_dir = os.path.dirname(output_file_path)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir)
        # 保存到CSV
        result_df.to_csv(output_file_path, index=False, encoding='utf-8')
        
        # 验证文件是否成功保存
        if os.path.exists(output_file_path):
            file_size = os.path.getsize(output_file_path) / (1024 * 1024)  # MB
        else:
            print("✗ CSV文件保存失败!")
            
    except Exception as e:
        print(f"保存CSV文件时出错: {e}")
        return None
    
    return result_df

def main():
    logging.basicConfig(level=logging.INFO, format='%(levelname)s - %(message)s')
    
    try:
        parser = argparse.ArgumentParser(description="variable address replace")
        parser.add_argument('--input_path', type=str, help='Path to the input file containing variable access sequence')
        args = parser.parse_args()

        # 获取输入文件路径
        input_file_path = args.input_path
        struct_name = "section_path_id_3"
        input_file_path = "D:\\graduate\\benchmark\\HuaWei3\\desensitized_v3_removed.csv"
        map_file_path = f"./output/nested-fields/{struct_name}/nested_fields_address_map.txt"
        input_dir = os.path.dirname(input_file_path)
        base_name = os.path.splitext(os.path.basename(input_file_path))[0]
        output_file_path = f"./output/nested-fields/{struct_name}/{struct_name}_address_replaced.csv"

        logging.info("开始解析输入文件")
        df_data = read_data_file(input_file_path)
        
        
        if df_data is not None:
            logging.info("开始地址替换处理")
            
            # 检查内存使用情况，决定是否使用分块处理
            data_size_mb = df_data.memory_usage(deep=True).sum() / (1024 * 1024)
            print(f"数据内存占用: {data_size_mb:.2f} MB")
            
            use_chunked = data_size_mb > 500  # 大于500MB使用分块处理
            
            result_df = process_address_replacement(
                df_data, 
                map_file_path, 
                output_file_path,
                address_column='address',
                use_chunked=use_chunked
            )
            
            if result_df is not None:
                logging.info(f"✓ 地址替换处理完成! 结果已保存到: {output_file_path}")
            else:
                logging.error("地址替换处理失败")
        else:
            logging.error("输入文件读取失败")
        
    except Exception as e:
        logging.error(f"处理失败: {str(e)}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()