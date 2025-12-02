import pickle
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Union


class PKLJSONConverter:
    """PKL和JSON文件互转工具"""
    
    def __init__(self, base_output_dir: str = "./output"):
        """
        初始化转换器
        
        Args:
            base_output_dir: 输出文件的基础目录
        """
        self.base_output_dir = Path(base_output_dir)
        self.base_output_dir.mkdir(parents=True, exist_ok=True)
    
    def read_pkl(self, pkl_path: str) -> Any:
        """
        读取PKL文件
        
        Args:
            pkl_path: PKL文件路径
            
        Returns:
            PKL文件中的数据
        """
        with open(pkl_path, 'rb') as f:
            data = pickle.load(f)
        return data
    
    def write_pkl(self, data: Any, output_path: str):
        """
        写入PKL文件
        
        Args:
            data: 要写入的数据
            output_path: 输出文件路径
        """
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, 'wb') as f:
            pickle.dump(data, f)
        print(f"✓ 已保存PKL文件: {output_path}")
    
    def write_json(self, data: Any, output_path: str):
        """
        写入JSON文件
        
        Args:
            data: 要写入的数据
            output_path: 输出文件路径
        """
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        print(f"✓ 已保存JSON文件: {output_path}")
    
    def pkl_to_json(self, pkl_path: str, json_path: str = None):
        """
        将PKL文件转换为JSON文件
        
        Args:
            pkl_path: 输入的PKL文件路径
            json_path: 输出的JSON文件路径(可选,默认同名)
        """
        data = self.read_pkl(pkl_path)
        
        if json_path is None:
            json_path = str(Path(pkl_path).with_suffix('.json'))
        
        self.write_json(data, json_path)
        return data
    
    def json_to_pkl(self, json_path: str, pkl_path: str = None):
        """
        将JSON文件转换为PKL文件
        
        Args:
            json_path: 输入的JSON文件路径
            pkl_path: 输出的PKL文件路径(可选,默认同名)
        """
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        if pkl_path is None:
            pkl_path = str(Path(json_path).with_suffix('.pkl'))
        
        self.write_pkl(data, pkl_path)
        return data
    
    def extract_dict_from_array(self, data: Any) -> List[Dict]:
        """
        从数组结构中提取字典数据
        支持格式: [[{dict1}, {}], [{dict2}, {}], ...]
        
        Args:
            data: 输入数据
            
        Returns:
            提取出的字典列表
        """
        dicts = []
        
        if isinstance(data, list):
            for item in data:
                if isinstance(item, list) and len(item) > 0:
                    # 提取列表中的第一个元素(字典)
                    first_elem = item[0]
                    if isinstance(first_elem, dict) and len(first_elem) > 0:
                        dicts.append(first_elem)
                elif isinstance(item, dict) and len(item) > 0:
                    # 如果直接是字典
                    dicts.append(item)
        elif isinstance(data, dict):
            # 如果直接是字典
            dicts.append(data)
        
        return dicts
    
    def split_pkl_by_top_level(self, pkl_path: str, output_dir: str = None):
        """
        拆分PKL文件的顶层数组,每个元素保存为单独的PKL和JSON文件
        支持格式: [({dict1}, {}), ({dict2}, {}), ...] 或 [[{dict1}, {}], [{dict2}, {}], ...]
        
        Args:
            pkl_path: 输入的PKL文件路径
            output_dir: 输出目录(可选)
            
        Returns:
            拆分后的文件数量
        """
        if output_dir is None:
            pkl_filename = Path(pkl_path).stem
            output_dir = str(self.base_output_dir / f"split_{pkl_filename}")
        
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        
        # 读取PKL文件
        print(f"\n正在读取PKL文件: {pkl_path}")
        data = self.read_pkl(pkl_path)
        
        # 先保存原始数据的JSON版本用于查看
        original_json_path = output_path / "original_full_data.json"
        self.write_json(data, str(original_json_path))
        print(f"原始数据已保存到: {original_json_path}")
        
        # 检查数据类型
        if not isinstance(data, list):
            print("❌ 数据不是数组类型!")
            return 0
        
        print(f"\n✓ 检测到顶层数组,包含 {len(data)} 个元素,开始拆分...\n")
        
        count = 0
        # 遍历顶层数组的每个元素
        for idx, item in enumerate(data):
            dict_data = None
            item_type = type(item).__name__
            
            print(f"  第 {idx} 个元素: 类型={item_type}", end="")
            
            # 处理元组或列表: ({dict}, {}) 或 [{dict}, {}]
            if isinstance(item, (tuple, list)) and len(item) > 0:
                print(f", 长度={len(item)}")
                # 取第一个元素(应该是字典)
                first_elem = item[0]
                
                # 如果第一个元素还是列表或元组,继续深入
                while isinstance(first_elem, (list, tuple)) and len(first_elem) > 0:
                    print(f"    -> 继续深入, 当前类型={type(first_elem).__name__}")
                    first_elem = first_elem[0]
                
                if isinstance(first_elem, dict) and len(first_elem) > 0:
                    dict_data = first_elem
                    print(f"    ✓ 找到字典, 包含 {len(dict_data)} 个键")
                else:
                    print(f"    ✗ 第一个元素不是有效字典, 类型={type(first_elem).__name__}")
            
            # 处理直接是字典的情况
            elif isinstance(item, dict) and len(item) > 0:
                dict_data = item
                print(f", 包含 {len(dict_data)} 个键")
            else:
                print(f" -> 跳过")
            
            # 如果找到了字典,保存它
            if dict_data is not None:
                # 生成文件名
                pkl_filename = f"{idx}.pkl"
                json_filename = f"{idx}.json"
                
                pkl_file_path = output_path / pkl_filename
                json_file_path = output_path / json_filename
                
                # 保存为PKL (只保存字典部分)
                self.write_pkl(dict_data, str(pkl_file_path))
                
                # 保存为JSON
                self.write_json(dict_data, str(json_file_path))
                
                count += 1
        
        print(f"\n{'='*60}")
        print(f"拆分完成! 共生成 {count} 对 PKL/JSON 文件")
        print(f"输出目录: {output_path}")
        print(f"{'='*60}\n")
        
        return count
    
    def batch_convert_folder(self, folder_path: str, output_dir: str = None, 
                            to_format: str = 'json'):
        """
        批量转换文件夹中的所有PKL或JSON文件
        
        Args:
            folder_path: 输入文件夹路径
            output_dir: 输出文件夹路径(可选)
            to_format: 目标格式 ('json' 或 'pkl')
        """
        folder = Path(folder_path)
        if output_dir is None:
            output_dir = folder / f"converted_to_{to_format}"
        
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        
        # 根据目标格式选择源文件扩展名
        source_ext = '.pkl' if to_format == 'json' else '.json'
        
        files = list(folder.glob(f"*{source_ext}"))
        
        if not files:
            print(f"❌ 在 {folder_path} 中未找到任何 {source_ext} 文件")
            return
        
        print(f"\n找到 {len(files)} 个 {source_ext} 文件,开始批量转换...\n")
        
        for file_path in files:
            print(f"正在转换: {file_path.name}")
            output_file = output_path / file_path.name.replace(source_ext, 
                                                               f'.{to_format}')
            
            try:
                if to_format == 'json':
                    self.pkl_to_json(str(file_path), str(output_file))
                else:
                    self.json_to_pkl(str(file_path), str(output_file))
            except Exception as e:
                print(f"  ❌ 转换失败: {e}")
        
        print(f"\n批量转换完成! 输出目录: {output_path}\n")
    
    def process_nested_dict(self, dict_data: Dict, output_dir: str, prefix: str = "nested"):
        """
        处理嵌套字典,如果字典的值还是字典则递归拆分
        
        Args:
            dict_data: 字典数据
            output_dir: 输出目录
            prefix: 文件名前缀
        """
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        
        has_nested = False
        
        for key, value in dict_data.items():
            if isinstance(value, dict) and len(value) > 0:
                has_nested = True
                nested_dir = output_path / f"{prefix}_{key}"
                nested_dir.mkdir(parents=True, exist_ok=True)
                
                # 保存这个嵌套字典
                nested_pkl = nested_dir / f"{key}.pkl"
                nested_json = nested_dir / f"{key}.json"
                
                self.write_pkl(value, str(nested_pkl))
                self.write_json(value, str(nested_json))
                
                # 递归处理
                self.process_nested_dict(value, str(nested_dir), prefix=f"level")
        
        return has_nested


# 使用示例
if __name__ == "__main__":
    # 创建转换器实例
    converter = PKLJSONConverter(base_output_dir="./output")
    
    # === 示例1: 拆分包含数组结构的PKL文件 ===
    print("="*60)
    print("示例1: 拆分PKL文件(从数组中提取字典)")
    print("="*60)
    
    # 如果你有实际的PKL文件路径,替换这里
    pkl_path = "D:\\graduate\\codeProgram\\HUAWEIProject\\DFG-ReGroupStruct-Tool\\output\\pattern-dot\\section_path_id_31.path_id_31\\pkl-mutli-thread\\0.pkl"
    
    if os.path.exists(pkl_path):
        converter.split_pkl_by_top_level(pkl_path, output_dir="./output/split_result")
    else:
        print(f"文件不存在: {pkl_path}")
        print("请修改 pkl_path 变量为你的实际文件路径\n")
    
    # 批量转换刚才拆分出的PKL文件
    split_folder = "./output/test_split"
    if os.path.exists(split_folder):
        converter.batch_convert_folder(split_folder, to_format='json')
    
    # # === 其他使用方式 ===
    # print("\n" + "="*60)
    # print("其他使用方式:")
    # print("="*60)
    # print("""
    # # 单个PKL转JSON
    # converter.pkl_to_json("input.pkl", "output.json")
    
    # # 单个JSON转PKL
    # converter.json_to_pkl("input.json", "output.pkl")
    
    # # 处理你的实际文件
    # converter.split_pkl_by_top_level(
    #     "path/to/your.pkl", 
    #     output_dir="./output/my_split"
    # )
    
    # # 批量转换整个文件夹
    # converter.batch_convert_folder(
    #     "folder_path", 
    #     to_format='json'  # 或 'pkl'
    # )
    # """)