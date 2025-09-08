import json
import logging
from typing import Dict, List, Any, Optional
from collections import defaultdict
import copy
from parse_address import normalize_address_to_int
from output_file import export_to_file,parse_json_file
import argparse

class StaticTableParser:
    def __init__(self, json_data: Dict[str, Any]):
        """
        初始化静态表解析器
        :param json_data: 完整的JSON数据，包含all_section和所有类型定义
        """
        self.json_data = json_data
        self.high_type_definitions = {
            key: value for key, value in json_data.items() 
            if key != 'all_section' and isinstance(value, dict)
        }
        self.type_definitions = {}
        self.resolved_cache = {}  # 缓存已解析的类型
        self._build_type_definitions()
        self.path_size = defaultdict(int)
    
    def _build_type_definitions(self):
        """构建类型定义映射，排除all_section"""
        for index in range(2):
            for key, value in self.json_data.items():
                if key != 'all_section' and isinstance(value, dict):
                    existing_size = 0
                    if key in self.type_definitions:
                        existing_size = self.type_definitions[key].get('size', 0)
                    
                    current_size = value.get('size', 0)
                    
                    if existing_size > 0 and current_size > 0:
                        final_size = min(existing_size, current_size)
                    elif existing_size > 0 and current_size == 0:
                        final_size = existing_size
                    elif existing_size == 0 and current_size > 0:
                        final_size = current_size
                    else:
                        final_size = 0
                    if key in self.high_type_definitions:
                        final_size = self.high_type_definitions[key].get('size')
                    
                    value_copy = value.copy()
                    value_copy['size'] = final_size
                    self.type_definitions[key] = value_copy
                    
                    if 'fields' in value:
                        for field in value['fields']:
                            field_type = field.get('type')
                            if not field_type:
                                continue
                            size = field.get('size', 0)
                            ref_size = 0
                            if field_type in self.type_definitions:
                                ref_size = self.type_definitions[field_type].get('size', 0)
                            # 修正：需要检查field_type是否存在且获取其size值
                            if size == 0:
                                size = ref_size
                            else:
                                # 处理count
                                if 'count' in field and field.get('count', 0) != 0:
                                    size = size // field['count']
                                    if ref_size != 0:
                                        size = min(size, ref_size)
                            # 更新引用类型
                            if field_type in self.type_definitions:
                                self.type_definitions[field_type]['size'] = size
                            else:
                                self.type_definitions[field_type] = {'size': size}
                            if field_type in self.high_type_definitions:
                                self.type_definitions[field_type]['size'] = self.high_type_definitions[field_type].get('size')

    def resolve_path_field_size(self, field):
        path_str = '.'.join(field['path'])
        self.path_size[path_str] = field['size']
    
    def resolve_complete_structure(self) -> Dict[str, Any]:
        """
        解析all_section中所有字段的完整结构
        :return: 字典，键为字段名，值为完整的嵌套结构信息
        """
        result = {}
        
        if 'all_section' not in self.json_data:
            return result
        
        all_section = self.json_data['all_section']
        if 'fields' not in all_section:
            return result
        
        print(f"开始解析 all_section，共有 {len(all_section['fields'])} 个字段...")
        
        for i, field in enumerate(all_section['fields']):
            field_name = field.get('name')
            if field_name:
                result[field_name] = self._resolve_field_complete_info(field, field.get('offset', 0))
        
        return result
    
    def _resolve_field_complete_info(self, field: Dict[str, Any], base_address: int = 0, path: List[str] = None) -> Dict[str, Any]:
        """
        递归解析字段的完整信息
        :param field: 字段定义
        :param base_address: 基础地址
        :param path: 当前解析路径
        :return: 完整的字段信息
        """
        if path is None:
            path = []
        
        field_info = {
            'name': field.get('name'),
            'type': field.get('type'),
            'offset': field.get('offset', 0),
            'absolute_address': base_address,
            'size': field.get('size', 0),
            'path': path + [field.get('name', 'unknown')],
            'level': len(path),
            'value': normalize_address_to_int(field.get('value', 0)),
            'count': field.get('count'),
            'nested_structure': None,
            # 'var_type': False
        }
        # 如果存在value 地址值，地址以 value 为准
        if 'value' in field :
            field_info['absolute_address'] = normalize_address_to_int(field['value'])

        field_type = field.get('type')

        if field_type and field_type in self.type_definitions:
            # 递归解析嵌套类型
            type_def = self.type_definitions[field_type]
            # 修复 size 属性为 0 的情况
            if field_info['size'] == 0 and type_def.get('size', 0) != 0:
                field_info['size'] = type_def.get('size')
            if type_def.get('name', None) == None:
                self.resolve_path_field_size(field_info)
                return field_info

            field_info['nested_structure'] = self._resolve_type_definition(
                type_def, 
                field_info['absolute_address'], 
                field_info['path']
            )
            
        return field_info
    
    def _resolve_type_definition(self, type_def: Dict[str, Any], base_address: int, path: List[str]) -> Dict[str, Any]:
        """
        解析类型定义的完整结构
        """
        resolved_type = {
            'type_name': type_def.get('name'),
            'size': type_def.get('size', 0),
            'base_address': base_address,
            'path': path,
            'fields': []
        }
        
        # 处理fields
        if 'fields' in type_def and isinstance(type_def['fields'], list):
            for field in type_def['fields']:
                field_address = base_address + field.get('offset', 0)
                resolved_field = self._resolve_field_complete_info(field, field_address, path)
                resolved_type['fields'].append(resolved_field)
        
        return resolved_type
    
    def export_to_json_data(self) -> Dict[str, Any]:
        """
        导出解析结果为JSON格式
        :param output_file: 输出文件路径，如果为None则返回JSON字符串
        :return: JSON字符串
        """
        resolved_structure = self.resolve_complete_structure()
        
        return resolved_structure

def main():
    try:
        parser = argparse.ArgumentParser(description="Generate DFG from variable access sequence")
        parser.add_argument('input_path', type=str, help='Path to the input file containing variable access sequence')
        args = parser.parse_args()
        # 获取输入文件路径
        file_path = args.input_path
        # file_path = "D:\\graduate\\benchmark\\HuaWei3\\encrypted.json"
        with open(file_path, 'r', encoding='utf-8') as f:
            section_json = json.load(f)
        
        # 创建解析器
        parser = StaticTableParser(section_json)
        
        # 解析并导出结果
        json_result = parser.export_to_json_data()
        export_to_file(json_result, './output/resolved_static_table.json')
        export_to_file(parser.path_size, './output/path_size.json')
    except Exception as e:
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()