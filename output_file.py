import os
import json
import logging

logging.basicConfig(level=logging.INFO, format='%(levelname)s - %(message)s')

def mkdir_outpath(output_path):
    # 获取目录路径
    directory = os.path.dirname(output_path)
    
    # 检查目录是否存在，如果不存在则创建它
    if directory and not os.path.exists(directory):
        os.makedirs(directory)

def export_to_file(bb_vars, output_path):
    """将基本块变量信息写入指定文件"""
    try:
        mkdir_outpath(output_path)
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(bb_vars, f, indent=2, ensure_ascii=False)
            logging.info(f"成功写入JSON文件：{output_path}")
            
    except IOError as e:
        logging.error(f"文件写入失败：{str(e)}")
    except Exception as e:
        logging.error(f"发生意外错误：{str(e)}")

def parse_json_file(file_path):
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return json.load(f)
            
    except IOError as e:
        logging.error(f"Error: {str(e)}")
    except Exception as e:
        logging.error(f"发生意外错误：{str(e)}") 
