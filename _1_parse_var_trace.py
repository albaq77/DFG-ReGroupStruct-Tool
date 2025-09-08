import argparse
import logging
from collections import defaultdict, OrderedDict
import pandas as pd
import os
import ast
from output_file import export_to_file
from parse_address import parse_source_layout_by_address

def string_to_array_converter(path_string):
    """
    将字符串格式的路径转换为数组
    支持多种字符串格式
    """
    if pd.isna(path_string) or path_string == "":
        return []
    
    if isinstance(path_string, list):
        return path_string
    
    if isinstance(path_string, str):
        try:
            # 方法1: 使用 ast.literal_eval (最安全)
            return ast.literal_eval(path_string)
        except (ValueError, SyntaxError):
            try:
                # 方法2: 使用 json.loads
                return json.loads(path_string)
            except (json.JSONDecodeError, ValueError):
                # 方法3: 如果是简单的字符串表示，尝试手动解析
                try:
                    # 处理类似 "[[...], [...]]" 的格式
                    return eval(path_string)  # 注意：eval 有安全风险，仅在受信任的数据上使用
                except:
                    logging.info(f"无法解析路径: {path_string}")
                    return []
    
    return []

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
            print(f"成功读取Excel文件: {file_path}")
            return df
            
        elif file_extension == '.csv':
            # 先读取一小部分数据来检查文件大小和结构
            try:
                # 尝试读取前几行来确定文件结构
                sample_df = pd.read_csv(file_path, nrows=5, encoding='utf-8')
            except UnicodeDecodeError:
                sample_df = pd.read_csv(file_path, nrows=5, encoding='gbk')
            
            print(f"文件列名: {list(sample_df.columns)}")
            
            # 检查文件大小
            file_size = os.path.getsize(file_path) / (1024 * 1024)  # MB
            print(f"文件大小: {file_size:.2f} MB")

            converters = {
                'path': string_to_array_converter,
                'access_length': int,
                'data_size': int,
                'pid': int
            }
            
            # 根据文件大小决定是否分块读取
            if file_size > 100:  # 大于100MB时分块读取
                print("文件较大，使用分块读取...")
                chunk_list = []
                chunk_size = 1000000  # 每次读取100万行
                
                try:
                    reader = pd.read_csv(file_path, 
                                       usecols=['address', 'access_length', 'job_name', 'op_type', 'data_size', 'id', 'type', 'func_name', 'path', 'pid'], 
                                       converters=converters,
                                       encoding='utf-8',
                                       chunksize=chunk_size)
                except UnicodeDecodeError:
                    reader = pd.read_csv(file_path, 
                                       usecols=['address', 'access_length', 'job_name', 'op_type', 'data_size', 'id', 'type', 'func_name', 'path', 'pid'], 
                                       converters=converters,
                                       encoding='gbk',
                                       chunksize=chunk_size)
                
                # 处理每个chunk
                for i, chunk in enumerate(reader):
                    print(f"处理第 {i+1} 个数据块，大小: {len(chunk)}")
                    chunk_list.append(chunk)
                    
                    # 可选：保存每个chunk到单独文件
                    # output_dir = os.path.dirname(file_path)
                    # chunk_output_path = os.path.join(output_dir, f'output_chunk_{i}.csv')
                    # chunk_list.to_csv(chunk_output_path, index=False)
                    # print(f"数据块 {i} 已保存到: {chunk_output_path}")
                
                # 合并所有chunks
                df = pd.concat(chunk_list, ignore_index=True)
                print(f"成功合并 {len(chunk_list)} 个数据块")
                
            else:
                # 文件不大，直接读取
                try:
                    df = pd.read_csv(file_path, 
                                   usecols=['address', 'access_length', 'job_name', 'op_type', 'data_size', 'id', 'type', 'func_name', 'path', 'pid'], 
                                   converters=converters,
                                   encoding='utf-8')
                except UnicodeDecodeError:
                    df = pd.read_csv(file_path,
                                   usecols=['address', 'access_length', 'job_name', 'op_type', 'data_size', 'id', 'type', 'func_name', 'path', 'pid'], 
                                   converters=converters,
                                   encoding='gbk')
            
            print(f"成功读取CSV文件: {file_path}")
            print(f"数据形状: {df.shape}")
            return df
            
        else:
            raise ValueError(f"不支持的文件格式: {file_extension}")
    
    except FileNotFoundError:
        print(f"文件未找到: {file_path}")
        return None
    except Exception as e:
        print(f"读取文件时出错: {e}")
        return None

def parse_variables(var_seq):
    """
    解析变量序列
    """
    vars_list = defaultdict(list)
    array_list = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    struct_array_list = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    all_array_list = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    vars_dict = {}
    
    for index, line in var_seq.iterrows():
        if line['type'] != 'Reserve':
            job_name = line['job_name']
            variable = {
                'name': parse_path_data(line['path']),
                'size': line["data_size"],
                'address': line["address"],
                'type': line['type'],
                'id': line["id"],
                'func_name': line['func_name'],
                'pid': line['pid']
            }

            if line['type'] in ['Struct', 'Var']:
                vars_list[job_name].append(variable["name"])
            elif line['type'] == 'Struct Array':
                all_array_list[job_name][line['func_name']][line['pid']].append(variable["name"])
                struct_array_list[job_name][line['func_name']][line['pid']].append(variable["name"])
            else:
                array_list[job_name][line['func_name']][line['pid']].append(variable["name"])
                all_array_list[job_name][line['func_name']][line['pid']].append(variable["name"])
            if variable["name"] not in vars_dict:
                vars_dict[variable["name"]] = variable
    
    return vars_list, vars_dict, array_list, struct_array_list, all_array_list

def parse_path_data(data_array):
    """
    解析路径数据为字段表达式
    
    Args:
        data_array: 嵌套数组，格式如 [['all_section', 'section_path_id_31'], ['section_path_id_31', 'path_id_31', 1616], ...]
    
    Returns:
        str: 解析后的表达式，如 'section_path_id_31.path_id_31[1616].path_id_31.path_id_394.path_id_298'
    """
    if not data_array:
        return ""
    
    # 从第一个元素获取起始section
    if len(data_array[0]) >= 2:
        current_path = data_array[0][1]  # 获取section名称
    else:
        return ""
    
    # 处理后续的路径元素
    for i in range(1, len(data_array)):
        item = data_array[i]
        
        if len(item) == 2:
            # 格式: ['path_id_32', 'path_id_237']
            # 直接添加目标path
            current_path += "." + item[1]
            
        elif len(item) == 3:
            # 格式: ['section_path_id_31', 'path_id_31', 1616]
            # 添加带索引的path
            current_path += "." + item[1] + "[" + str(item[2]) + "]"
    
    return current_path

def gen_var_graph(vars_list, window_size=10):
    """
    生成变量图的边权重
    """
    edge_weights = defaultdict(int)
    weight_window = OrderedDict()
    
    for curr_var in vars_list:  # 修复：从0开始
        if curr_var not in weight_window:
            # 与窗口中的所有变量建立边
            for last_var in list(weight_window.keys()):
                edge = frozenset([last_var, curr_var])
                edge_weights[edge] += 1

            # 减少窗口中所有变量的权重
            for var in list(weight_window.keys()):
                weight_window[var] -= 1
                if weight_window[var] <= 0:
                    del weight_window[var]
            
            # 添加当前变量到窗口
            weight_window[curr_var] = window_size

    return edge_weights

def generate_dot(vars_dict, edge_weights):
    """
    生成DOT格式的图
    """
    dot = ["strict digraph {"]
    nodes_num = {}
    number = 0

    # 创建节点集合
    nodes = set()
    for edge in edge_weights:
        nodes.update(edge)
    # 添加节点定义
    for node in sorted(nodes):
        number += 1
        nodes_num[node] = number
        # 修复DOT语法
        dot.append(f'  {nodes_num[node]} [label="{vars_dict[node]["name"]}", size={vars_dict[node]["size"]}, color=blue, shape=record];')

    # 添加边定义（按权重降序排列）
    for edge, weight in sorted(edge_weights.items(), key=lambda x: -x[1]):
        src, dest = list(edge)  # 从frozenset中获取元素
        src_num = nodes_num[src]
        dest_num = nodes_num[dest]
        dot.append(f'  {src_num} -> {dest_num} [label="weight={weight}", weight={weight}];')

    dot.append("}")
    return '\n'.join(dot)

def main():
    logging.basicConfig(level=logging.INFO, format='%(levelname)s - %(message)s')
    try:
        parser = argparse.ArgumentParser(description="Generate DFG from variable access sequence")
        parser.add_argument('input_path', type=str, help='Path to the input file containing variable access sequence')
        parser.add_argument('--window_size','-w', type=int, default=10, help='Arrange the window size')
        args = parser.parse_args()

        # 获取输入文件路径
        input_file_path = args.input_path
        # input_file_path = "D:\\graduate\\benchmark\\HuaWei3\\desensitized_v3_pid.csv"
        input_dir = os.path.dirname(input_file_path) 

        logging.info("开始解析输入文件")
        df_data = read_data_file(input_file_path)
        
        if df_data is None:
            logging.error("无法读取输入文件")
            return
    
        logging.info("开始解析变量")
        # 解析变量序列
        vars_list, vars_dict, array_list, struct_array_list, all_array_list = parse_variables(df_data)

        export_to_file(vars_list, "./output/trace-output/all_vars_list.json")
        export_to_file(vars_dict, "./output/trace-output/all_vars_dict.json")
        export_to_file(array_list, "./output/trace-output/array_list.json")
        export_to_file(struct_array_list, "./output/trace-output/struct_array_list.json")
        export_to_file(all_array_list, "./output/trace-output/all_array_list.json")

        if not vars_list:
            logging.warning("未找到有效的变量数据")
            return
        
        # source_layout = parse_source_layout_by_address(vars_dict)

        # export_to_file(source_layout, "./all_source_address_layout.json")

        # logging.info("开始生成DOT文件")
        # for job_name, vars in vars_list.items(): 
        #     if not vars:  # 跳过空的变量列表
        #         continue
                
        #     logging.info(f"处理作业: {job_name}, 变量数量: {len(vars)}")
            
        #     # 构建变量访问图
        #     edge_weights = gen_var_graph(vars, args.window_size)
     
        #     # 生成 DOT 文件
        #     dot_output = generate_dot(vars_dict, edge_weights)
 
        #     # 输出 DOT 文件
        #     dot_file_path = os.path.join(input_dir, f'{job_name}_variable_access_graph.dot')
        #     with open(dot_file_path, 'w', encoding='utf-8') as dot_file:
        #         dot_file.write(dot_output)
             
        #     logging.info(f"变量访问图已生成到: {dot_file_path}")
        #     logging.info(f"统计信息：")
        #     logging.info(f"• 处理 {len(vars)} 个变量")
        #     logging.info(f"• 生成 {len(edge_weights)} 条依赖边")
        
        # logging.info(f"总共处理了 {len(df_data)} 行数据")
        
    except Exception as e:
        logging.error(f"处理失败: {str(e)}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()