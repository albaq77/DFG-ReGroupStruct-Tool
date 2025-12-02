import os
import re

def rename_partition_files(folder_path):
    """
    遍历文件夹并重命名 partition_X.dot.pkl_Y.pkl 格式的文件为 X.pkl
    
    参数:
        folder_path: 要处理的文件夹路径
    """
    # 确保文件夹路径存在
    if not os.path.exists(folder_path):
        print(f"错误: 文件夹 '{folder_path}' 不存在")
        return
    
    # 正则表达式匹配文件名格式: partition_数字.dot.pkl_数字.pkl
    pattern = re.compile(r'^partition_(\d+)\.dot\.pkl_\d+\.pkl$')
    
    # 记录重命名的文件
    renamed_count = 0
    
    # 遍历文件夹中的所有文件
    for filename in os.listdir(folder_path):
        match = pattern.match(filename)
        
        if match:
            # 提取第一个数字部分
            number = match.group(1)
            
            # 构建新文件名
            new_filename = f"{number}.pkl"
            
            # 完整的文件路径
            old_path = os.path.join(folder_path, filename)
            new_path = os.path.join(folder_path, new_filename)
            
            # 检查新文件名是否已存在
            if os.path.exists(new_path):
                print(f"警告: '{new_filename}' 已存在,跳过 '{filename}'")
                continue
            
            # 重命名文件
            try:
                os.rename(old_path, new_path)
                print(f"已重命名: '{filename}' -> '{new_filename}'")
                renamed_count += 1
            except Exception as e:
                print(f"错误: 无法重命名 '{filename}': {e}")
    
    print(f"\n完成! 共重命名 {renamed_count} 个文件")

# 使用示例
if __name__ == "__main__":
    # 替换为你的文件夹路径
    folder_path = "D:\\graduate\\codeProgram\\HUAWEIProject\\DFG-ReGroupStruct-Tool\\output\\pattern-dot\\section_path_id_31.path_id_31\\pkl-thread"
    
    rename_partition_files(folder_path)