import json
from typing import Dict, List, Any, Optional
from collections import defaultdict
from output_file import export_to_file,parse_json_file

def parse_nested_fields(field_data: Dict[str, Any], field_name: str) -> Dict[str, Dict[str, int]]:
    """
    解析嵌套字段结构，生成变量表达式和对应的地址映射
    """
    def parse_single_field(field_data: Dict[str, Any], root_name: str) -> Dict[str, int]:
        """
        解析单个字段的所有嵌套变量表达式
        
        Args:
            field_data: 字段数据
            root_name: 根字段名
        
        Returns:
            Dict[str, int]: 表达式到地址的映射
        """
   
        def parse_nested_structure(nested_structure: Dict[str, Any], 
                                 current_path: str, 
                                 base_address: int,
                                 parent_count: int = None) -> Dict[str, int]:
            """
            递归解析嵌套结构
            
            Args:
                nested_structure: 嵌套结构数据
                current_path: 当前路径表达式
                base_address: 基础地址
                parent_count: 父级数组数量
            
            Returns:
                Dict[str, int]: 表达式到地址的映射
            """
            expressions = {}
            
            if 'fields' not in nested_structure:
                return expressions
            
            # 获取结构体大小，用于计算数组元素地址偏移
            struct_size = nested_structure.get('size', 0)
            
            # 如果父级有count，需要为每个数组元素生成表达式
            count_range = range(parent_count) if parent_count else [0]
            
            for array_index in count_range:
                # 计算当前数组元素的基地址
                current_base = base_address + (array_index * struct_size)
                
                # 构建当前数组元素的路径
                if parent_count and parent_count > 1:
                    array_path = f"{current_path}[{array_index}]"
                else:
                    array_path = current_path
                
                # 遍历所有字段
                for field in nested_structure['fields']:
                    field_name = field.get('name', '')
                    field_offset = field.get('offset', 0)
                    field_count = field.get('count')
                    field_size = field.get('size', 0)
                    
                    # 构建字段路径
                    field_path = f"{array_path}.{field_name}"
                    
                    # 计算字段的绝对地址
                    field_address = current_base + field_offset
                    
                    if field_count and field_count > 1:
                        # 如果字段是数组，为每个元素生成表达式
                        element_size = field_size // field_count if field_count > 0 else field_size
                        
                        for i in range(field_count):
                            element_path = f"{field_path}[{i}]"
                            element_address = field_address + (i * element_size)
                            if field['nested_structure'] == None:
                                expressions[element_path] = element_address
                            
                            # 递归处理嵌套结构
                            if field.get('nested_structure'):
                                nested_expressions = parse_nested_structure(
                                    field['nested_structure'],
                                    element_path,
                                    element_address,
                                    1  # 单个元素
                                )
                                expressions.update(nested_expressions)
                    else:
                        # 单个字段
                        if field['nested_structure'] == None:
                            expressions[field_path] = field_address
                        
                        # 递归处理嵌套结构
                        if field.get('nested_structure'):
                            nested_expressions = parse_nested_structure(
                                field['nested_structure'],
                                field_path,
                                field_address,
                                field_count
                            )
                            expressions.update(nested_expressions)
            
            return expressions


        expressions = {}
        
        # 添加根字段本身
        base_address = field_data.get('absolute_address', 0)
        # expressions[root_name] = base_address
        
        # 如果有嵌套结构，递归解析
        if field_data.get('nested_structure'):
            nested_expressions = parse_nested_structure(
                field_data['nested_structure'],
                root_name,
                base_address,
                field_data.get('count')
            )
            expressions.update(nested_expressions)
        
        return expressions
    
    result = {}
    
    result[field_name] = {}
    # 解析单个字段的所有嵌套变量
    field_expressions = parse_single_field(field_data, field_name)
    result[field_name] = field_expressions
    
    return result

def main():
    struct_name = "section_path_id_31"
    nested_fields_old = parse_nested_fields(parse_json_file(f'./output/section_path_id_31_bak/top_32/phase_1/nested-fields/{struct_name}/source_struct.json')[struct_name], struct_name)
    export_to_file(nested_fields_old, f'./output/section_path_id_31_bak/top_32/phase_1/nested-fields/{struct_name}/nested_fields.json')
    nested_fields_new = parse_nested_fields(parse_json_file(f'./output/section_path_id_31_bak/top_32/phase_1/nested-fields/{struct_name}/optim_struct.json')[struct_name], struct_name)
    export_to_file(nested_fields_new, f'./output/section_path_id_31_bak/top_32/phase_1/nested-fields/{struct_name}/nested_fields_new.json')

if __name__ == "__main__":
    main()