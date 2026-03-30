import pandas as pd
import os
import logging
import ast

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

def parse_path_to_root(path_data):
    """从路径数组中提取根变量名 (例如 section_path_id_31)"""
    try:
        if isinstance(path_data, str):
            path_data = ast.literal_eval(path_data)
        if path_data and len(path_data) > 0 and len(path_data[0]) >= 2:
            return path_data[0][1]
    except:
        return None
    return None

def extract_and_split(input_file, target_vars, top_n_list, output_dir):
    """
    input_file: 原始CSV路径
    target_vars: 想要筛选的变量列表, 如 ['section_path_id_31']
    top_n_list: 前N个线程的配置, 如 [32, 40, 48]
    """
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    # --- 第一步：统计频率 (内存友好型) ---
    logging.info("正在统计线程访问频率...")
    # 只读取必要的列来节省内存
    stats_df = pd.read_csv(input_file, usecols=['path', 'pid'], engine='c')
    stats_df['root_var'] = stats_df['path'].apply(parse_path_to_root)
    
    # 存储每个变量的 Top PID 列表
    var_top_pids_map = {}
    for var in target_vars:
        var_data = stats_df[stats_df['root_var'] == var]
        if var_data.empty:
            logging.warning(f"变量 {var} 在数据中未找到")
            continue
        
        # 计算该变量下各线程访问次数
        pid_rank = var_data['pid'].value_counts().sort_values(ascending=False)
        var_top_pids_map[var] = pid_rank
        logging.info(f"变量 {var} 总共有 {len(pid_rank)} 个活跃线程")

    del stats_df # 释放中间大对象

    # --- 第二步：根据统计结果进行数据抽取 ---
    logging.info("开始读取完整数据并生成切片文件...")
    # 读取完整列
    full_df = pd.read_csv(input_file)
    full_df['root_var'] = full_df['path'].apply(parse_path_to_root)

    for var in target_vars:
        if var not in var_top_pids_map: continue
        
        for n in top_n_list:

            target_dir = os.path.join(output_dir, var, f"top_{n}")
            if not os.path.exists(target_dir):
                os.makedirs(target_dir)
            # 获取前 N 个 PID
            target_pids = var_top_pids_map[var].head(n).index.tolist()
            
            # 筛选出属于这前 N 个线程的数据
            extracted_df = full_df[(full_df['root_var'] == var) & (full_df['pid'].isin(target_pids))]
            
            if extracted_df.empty:
                continue

            extracted_df = extracted_df.drop(columns=['root_var'])
            total_dir = os.path.join(target_dir, "a_total")
            if not os.path.exists(total_dir):
                os.makedirs(total_dir)
            

            # 保存 1: 全量 Top N 数据
            base_name = f"{var}_top{n}"
            extracted_df.to_csv(os.path.join(total_dir, f"{base_name}_total.csv"), index=False)
            
            # # 保存 2-5: 均分为四份 (按原始访问顺序)
            # total_len = len(extracted_df)
            # chunk_size = total_len // 4
            
            # for i in range(4):
            #     start = i * chunk_size
            #     # 最后一份包含所有余项
            #     end = (i + 1) * chunk_size if i < 3 else total_len
                
            #     chunk_df = extracted_df.iloc[start:end]
            #     chunk_filename = f"{base_name}_phase_{i+1}.csv"
            #     phase_dir = os.path.join(target_dir, f"phase_{i+1}")
            #     if not os.path.exists(phase_dir):
            #         os.makedirs(phase_dir)
            
            #     chunk_df.to_csv(os.path.join(phase_dir, chunk_filename), index=False)
                
            logging.info(f"完成导出: {var} 在 Top {n} 模式下的 5 个文件")

if __name__ == "__main__":
    # 配置参数
    INPUT_CSV = "D:\\graduate\\benchmark\\HuaWei3\\desensitized_v3_pid.csv"  # 替换为你的文件名
    # INPUT_CSV = "D:\\graduate\\benchmark\\HuaWei3\\output_chunk_9.csv"
    TARGET_VARIABLES = ["section_path_id_31"]
    TOP_N_CONFIG = [32, 40, 48]
    OUTPUT_PATH = "./output/extracted_results"

    extract_and_split(INPUT_CSV, TARGET_VARIABLES, TOP_N_CONFIG, OUTPUT_PATH)