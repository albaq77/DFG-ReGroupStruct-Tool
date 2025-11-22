import json
import re
from collections import defaultdict, Counter, OrderedDict
from typing import Dict, List, Tuple, Set
from output_file import export_to_file, parse_json_file

class LoopPatternDetector:
    def __init__(self, min_pattern_length=2, max_cycle_length=100):
        """
        初始化循环模式检测器
        
        Args:
            min_pattern_length: 最小模式长度
            max_cycle_length: 最大循环周期长度
        """
        self.min_pattern_length = min_pattern_length
        self.max_cycle_length = max_cycle_length
        self.path_count = self.path_count = defaultdict(lambda: defaultdict(int))
        
    def extract_index_from_path(self, path: str) -> str:
        """
        从路径中提取索引，例如从 "section_path_id_31.path_id_31[2092].path_id_83" 中提取 "2092"
        """
        match = re.search(r'\[(\d+)\]', path)
        return match.group(1) if match else None
    
    def deduplicate_consecutive_paths(self, paths_with_positions: List[Tuple[int, str]]) -> List[Tuple[int, str]]:
        """
        去除连续重复的路径访问，保留第一次出现的位置
        """
        if not paths_with_positions:
            return []
        
        deduplicated = [paths_with_positions[0]]
        
        for i in range(1, len(paths_with_positions)):
            current_path = paths_with_positions[i][1]
            previous_path = paths_with_positions[i-1][1]
            
            if current_path != previous_path:
                deduplicated.append(paths_with_positions[i])
        
        return deduplicated
    
    def normalize_path(self, path: str) -> str:
        """
        将路径标准化，去掉索引部分
        """
        return re.sub(r'\[\d+\]', '[INDEX]', path)
    
    def group_paths_by_index(self, paths: List[str]) -> Dict[str, List[Tuple[int, str]]]:
        """
        按索引分组路径，返回每个索引对应的路径列表和位置
        """
        index_groups = defaultdict(list)
        
        for i, path in enumerate(paths):
            index = self.extract_index_from_path(path)
            
            if index:
                normalized_path = self.normalize_path(path)
                index_groups[index].append((i, normalized_path))
        
        # 对每个索引组进行连续去重
        for index in index_groups:
            index_groups[index] = self.deduplicate_consecutive_paths(index_groups[index])
        
        return index_groups
    
    def calculate_cycle_distances(self, paths: List[str]) -> List[int]:
        """
        计算路径序列中相同元素间的距离，用于推断周期
        """
        distances = []
        path_positions = defaultdict(list)
        
        for i, path in enumerate(paths):
            path_positions[path].append(i)
        
        for path, positions in path_positions.items():
            if len(positions) >= 2:
                for i in range(1, len(positions)):
                    distance = positions[i] - positions[i-1]
                    distances.append(distance)
        
        return distances
    
    def find_most_likely_cycle_length(self, paths: List[str]) -> int:
        """
        基于距离分析找到最可能的循环周期长度
        """
        distances = self.calculate_cycle_distances(paths)
        if not distances:
            return min(len(paths) , self.max_cycle_length)
        
        distance_counts = Counter(distances)
        filtered_distances = {d: c for d, c in distance_counts.items() 
                             if d <= self.max_cycle_length and d >= self.min_pattern_length}
        
        if not filtered_distances:
            return min(len(paths) , self.max_cycle_length)
        
        most_common_distance = max(filtered_distances.items(), key=lambda x: x[1])[0]
        verified_cycle = self.verify_cycle_length(paths, most_common_distance)
        
        return verified_cycle if verified_cycle else most_common_distance
    
    def verify_cycle_length(self, paths: List[str], candidate_length: int) -> int:
        """
        验证候选周期长度的有效性
        """
        if candidate_length >= len(paths):
            return 0
        
        cycle_matches = 0
        total_comparisons = 0
        
        for i in range(len(paths) - candidate_length):
            if i + candidate_length < len(paths):
                if paths[i] == paths[i + candidate_length]:
                    cycle_matches += 1
                total_comparisons += 1
        
        if total_comparisons > 0 and cycle_matches / total_comparisons > 0.7:
            return candidate_length
        
        return 0
    
    def deduplicate_pattern_preserve_order(self, pattern: List[str]) -> List[str]:
        """
        去重pattern中的重复项，但保持原始顺序
        """
        seen = set()
        result = []
        for item in pattern:
            if item not in seen:
                seen.add(item)
                result.append(item)
        return result
    
    def find_inner_cycle_pattern(self, paths_with_positions: List[Tuple[int, str]]) -> Dict:
        """
        检测最内层循环的周期模式
        """
        if len(paths_with_positions) < self.min_pattern_length:
            return None
        
        paths = [item[1] for item in paths_with_positions]
        positions = [item[0] for item in paths_with_positions]
        
        cycle_length = self.find_most_likely_cycle_length(paths)
        
        if cycle_length <= 1:
            return None
        
        best_pattern = None
        best_score = 0
        
        for start in range(min(cycle_length, len(paths))):
            pattern_candidate = []
            occurrences = []
            
            for i in range(start, len(paths), cycle_length):
                if i + cycle_length <= len(paths):
                    cycle_segment = paths[i:i + cycle_length]
                    if not pattern_candidate:
                        pattern_candidate = cycle_segment
                    
                    similarity = sum(1 for a, b in zip(pattern_candidate, cycle_segment) if a == b)
                    
                    if similarity / len(pattern_candidate) > 0.6:
                        occurrences.append({
                            'start_index': i,
                            'positions': positions[i:i + cycle_length],
                            'cycle_length': cycle_length,
                            'similarity': similarity / len(pattern_candidate)
                        })
            
            if occurrences:
                avg_similarity = sum(occ['similarity'] for occ in occurrences) / len(occurrences)
                score = len(occurrences) * avg_similarity
                
                if score > best_score:
                    best_score = score
                    # 去重pattern但保持顺序
                    deduplicated_pattern = self.deduplicate_pattern_preserve_order(pattern_candidate)
                    best_pattern = {
                        'pattern': deduplicated_pattern,
                        'cycle_length': cycle_length,
                        'occurrences': occurrences,
                        'frequency': len(occurrences),
                        'avg_similarity': avg_similarity,
                        'confidence_score': score
                    }
        
        return best_pattern
    
    def find_repeating_patterns(self, paths_with_positions: List[Tuple[int, str]]) -> List[Dict]:
        """
        在给定的路径序列中找到重复的模式，优先检测最内层循环
        """
        if len(paths_with_positions) < self.min_pattern_length:
            return []
        
        patterns = []
        
        inner_cycle = self.find_inner_cycle_pattern(paths_with_positions)
        if inner_cycle:
            patterns.append(inner_cycle)
        
        if not patterns:
            paths = [item[1] for item in paths_with_positions]
            positions = [item[0] for item in paths_with_positions]
            
            max_pattern_len = min(len(paths) , self.max_cycle_length)
            
            for pattern_len in range(self.min_pattern_length, max_pattern_len + 1):
                pattern_counts = defaultdict(list)
                
                for i in range(len(paths) - pattern_len + 1):
                    pattern = tuple(paths[i:i + pattern_len])
                    pattern_counts[pattern].append((i, positions[i:i + pattern_len]))
                
                for pattern, occurrences in pattern_counts.items():
                    if len(occurrences) >= 2:
                        valid_occurrences = []
                        for start_idx, pos_list in occurrences:
                            valid_occurrences.append({
                                'start_index': start_idx,
                                'positions': pos_list,
                                'pattern_length': pattern_len
                            })
                        
                        if len(valid_occurrences) >= 2:
                            # 去重pattern但保持顺序
                            deduplicated_pattern = self.deduplicate_pattern_preserve_order(list(pattern))
                            patterns.append({
                                'pattern': deduplicated_pattern,
                                'occurrences': valid_occurrences,
                                'frequency': len(valid_occurrences),
                                'cycle_length': pattern_len,
                                'confidence_score': len(valid_occurrences) * pattern_len
                            })
        
        patterns.sort(key=lambda x: x.get('confidence_score', x['frequency']), reverse=True)
        return patterns
    
    def detect_loop_patterns(self, json_data: Dict) -> Dict:
        """
        检测JSON数据中的循环模式  (job -> func -> thread)
        """
        results = {}
        
        for job_id, job_data in json_data.items():
            job_results = {}
            
            for func_id, func_data in job_data.items():
                # 检查func_data是否为字典（新结构）还是列表（旧结构）
                if isinstance(func_data, dict):
                    # 新结构：func_data包含多个线程
                    func_results = {}
                    
                    for thread_id, thread_paths in func_data.items():
                        if not thread_paths:
                            continue
                        
                        index_groups = self.group_paths_by_index(thread_paths)
                        
                        thread_patterns = {}
                        for index, paths_with_positions in index_groups.items():
                            if len(paths_with_positions) < self.min_pattern_length:
                                continue
                            
                            patterns = self.find_repeating_patterns(paths_with_positions)
                            
                            if patterns:
                                thread_patterns[index] = patterns
                        
                        if thread_patterns:
                            func_results[thread_id] = thread_patterns
                    
                    if func_results:
                        job_results[func_id] = func_results
                        
                elif isinstance(func_data, list):
                    # 旧结构：func_data直接是路径列表，保持向后兼容
                    if not func_data:
                        continue
                    
                    index_groups = self.group_paths_by_index(func_data)
                    
                    func_patterns = {}
                    for index, paths_with_positions in index_groups.items():
                        if len(paths_with_positions) < self.min_pattern_length:
                            continue
                        
                        patterns = self.find_repeating_patterns(paths_with_positions)
                        
                        if patterns:
                            func_patterns[index] = patterns
                    
                    if func_patterns:
                        job_results[func_id] = func_patterns
            
            if job_results:
                results[job_id] = job_results
        
        return results
    
    def extract_path_prefix(self, path: str) -> str:
        """
        提取路径中[index]之前的部分
        例如：section_path_id_31.path_id_31[2092].path_id_83 -> section_path_id_31.path_id_31
        """
        match = re.search(r'(.+?)\[(\d+|INDEX)\]', path)
        return match.group(1) if match else path
    
    def analyze_path_prefix_statistics(self, json_data: Dict) -> Dict:
        """
        统计路径前缀的出现次数和比例 
        
        Returns:
            prefix_stats: 路径前缀统计
        """
        prefix_counter = Counter()
        total_paths = 0
        
        for job_id, job_data in json_data.items():
            for func_id, func_data in job_data.items():
                # 检查是否为新结构（三层）
                if isinstance(func_data, dict):
                    # 新结构：遍历每个线程的路径
                    for thread_id, thread_paths in func_data.items():
                        for path in thread_paths:
                            prefix = self.extract_path_prefix(path)
                            if prefix:
                                prefix_counter[prefix] += 1
                                total_paths += 1
                elif isinstance(func_data, list):
                    # 旧结构：直接处理路径列表
                    for path in func_data:
                        prefix = self.extract_path_prefix(path)
                        if prefix:
                            prefix_counter[prefix] += 1
                            total_paths += 1
        
        # 转换为最终格式，包含比例
        prefix_stats = {}
        for prefix, count in prefix_counter.items():
            ratio = count / total_paths if total_paths > 0 else 0
            prefix_stats[prefix] = {
                'occurrences': count,
                'ratio': round(ratio, 4)
            }
        prefix_stats['total_count'] = {
            'occurrences': total_paths,
            'ratio': 1
        }
        
        # 按出现次数降序排序
        prefix_stats = dict(sorted(prefix_stats.items(), 
                                 key=lambda x: x[1]['occurrences'], 
                                 reverse=True))
        
        return prefix_stats

    def analyze_pattern_statistics(self, results: Dict) -> Tuple[Dict, Dict]:
        """
        对检测结果进行统计分析 
        
        Returns:
            (pattern_stats, index_stats): 模式统计和索引统计
        """
        pattern_stats = defaultdict(lambda: defaultdict(lambda: {
            'indices': [],
            'jobs': [],
            'functions': [],
            'threads': [],
            'total_occurrences': 0
        }.copy()))
                
        for job_id, job_data in results.items():
            for func_id, func_data in job_data.items():
                # 检查是否为新结构（有线程层）
                if any(isinstance(v, dict) for v in func_data.values() if isinstance(func_data, dict)):
                    # 新结构：job -> func -> thread -> patterns
                    for thread_id, thread_patterns in func_data.items():
                        if isinstance(thread_patterns, dict):
                            for index, patterns in thread_patterns.items():
                                for pattern_info in patterns:
                                    pattern_key = tuple(pattern_info['pattern'])
                                    
                                    # 收集信息
                                    pattern_stats[thread_id][pattern_key]['indices'].append(index)
                                    
                                    if job_id not in pattern_stats[thread_id][pattern_key]['jobs']:
                                        pattern_stats[thread_id][pattern_key]['jobs'].append(job_id)
                                    
                                    if func_id not in pattern_stats[thread_id][pattern_key]['functions']:
                                        pattern_stats[thread_id][pattern_key]['functions'].append(func_id)
                                    
                                    if thread_id not in pattern_stats[thread_id][pattern_key]['threads']:
                                        pattern_stats[thread_id][pattern_key]['threads'].append(thread_id)
                                    
                                    pattern_stats[thread_id][pattern_key]['total_occurrences'] += pattern_info['frequency']
                else:
                    # 旧结构或混合结构：job -> func -> patterns
                    for index, patterns in func_data.items():
                        for pattern_info in patterns:
                            pattern_key = tuple(pattern_info['pattern'])
                            
                            pattern_stats[thread_id][pattern_key]['indices'].append(index)
                            
                            if job_id not in pattern_stats[thread_id][pattern_key]['jobs']:
                                pattern_stats[thread_id][pattern_key]['jobs'].append(job_id)
                            
                            if func_id not in pattern_stats[thread_id][pattern_key]['functions']:
                                pattern_stats[thread_id][pattern_key]['functions'].append(func_id)
                            
                            pattern_stats[thread_id][pattern_key]['total_occurrences'] += pattern_info['frequency']
        
        # 汇总所有thread的统计，用于计算总的比例
        total_pattern_occurrences = 0
        for thread_stats in pattern_stats.values():
            for stats in thread_stats.values():
                total_pattern_occurrences += stats['total_occurrences']
        
        # 转换为最终格式
        final_pattern_stats = {}
        path_vars = defaultdict(lambda: {'count': 0, 'ratio': 0.0})

        for thread_id, thread_patterns in pattern_stats.items():
            final_pattern_stats[thread_id] = {}
            # 计算该thread的总出现次数
            thread_total = sum(stats['total_occurrences'] for stats in thread_patterns.values())
        
            for pattern_tuple, stats in thread_patterns.items():
                pattern_list = list(pattern_tuple)
                pattern_ratio = stats['total_occurrences'] / total_pattern_occurrences if total_pattern_occurrences > 0 else 0
                thread_ratio = stats['total_occurrences'] / thread_total if thread_total > 0 else 0
                
                if len(pattern_list) > 0:
                    prefix = self.extract_path_prefix(pattern_list[0])
                    if prefix:
                        path_vars[prefix]['count'] += stats['total_occurrences']
                
                final_pattern_stats[thread_id][str(pattern_list)] = {
                    'pattern': pattern_list,
                    'indices': stats['indices'],
                    'jobs': sorted(stats['jobs']),
                    'functions': sorted(stats['functions']),
                    'threads': sorted(stats['threads']) if stats['threads'] else [],
                    'total_occurrences': stats['total_occurrences'],
                    'occurrence_ratio': round(pattern_ratio, 4),
                    'thread_ratio': round(thread_ratio, 4) 
                }
            
            final_pattern_stats[thread_id]["total_count"] = {
                'total_occurrences': thread_total,
                'occurrence_ratio': round(thread_total / total_pattern_occurrences, 4) if total_pattern_occurrences > 0 else 0,
                'pattern_count': len(thread_patterns)
            }
            
            # 按total_occurrences降序排序
            final_pattern_stats[thread_id] = dict(sorted(final_pattern_stats[thread_id].items(), 
                                            key=lambda x: x[1]['total_occurrences'], 
                                            reverse=True))
        # 添加全局统计
        final_pattern_stats["global_summary"] = {
            'total_occurrences': total_pattern_occurrences,
            'occurrence_ratio': 1,
            'thread_count': len(pattern_stats),
            'total_pattern_count': sum(len(tp) for tp in pattern_stats.values())
        }
    
        for prefix, var in path_vars.items():
            ratio = var['count'] / total_pattern_occurrences if total_pattern_occurrences > 0 else 0
            path_vars[prefix]['ratio'] = round(ratio, 4)
            
        return final_pattern_stats, dict(path_vars)

    def run_complete_analysis(self, json_file: str, 
                            pattern_output_file: str = "pattern_statistics.json",
                            path_vars_output_file: str = "path_vars.json",
                            prefix_output_file: str = "path_prefix_statistics.json"):
        """
        运行完整的分析流程
        """
        try:
            # 1. 加载数据
            data = parse_json_file(json_file)
            
            print("正在检测循环模式...")
            
            # 2. 检测循环模式
            results = self.detect_loop_patterns(data)
            export_to_file(results, './output/pattern/loop_result.json')
            
            print("正在进行统计分析...")
            
            # 3. 统计分析
            pattern_stats, path_vars = self.analyze_pattern_statistics(results)
            
            # 4. 路径前缀统计
            prefix_stats = self.analyze_path_prefix_statistics(data)
            total_count = prefix_stats['total_count']['occurrences']
            for prefix, value in prefix_stats.items():
                if prefix in path_vars:
                    var_count = path_vars[prefix]['count']
                    ratio = var_count / total_count if total_count > 0 else 0
                    prefix_stats[prefix]['pattern_count'] = var_count
                    prefix_stats[prefix]['pattern_ratio'] = round(ratio, 4)
                else:
                    prefix_stats[prefix]['pattern_count'] = 0
                    prefix_stats[prefix]['pattern_ratio'] = 0
            
            # 5. 保存结果
            export_to_file(pattern_stats, pattern_output_file)
            export_to_file(path_vars, path_vars_output_file)
            export_to_file(prefix_stats, prefix_output_file)
            
            print(f"模式统计结果已保存到: {pattern_output_file}")
            print(f"索引统计结果已保存到: {path_vars_output_file}")
            print(f"路径前缀统计结果已保存到: {prefix_output_file}")
            return results, pattern_stats, path_vars, prefix_stats
            
        except FileNotFoundError:
            print(f"错误: 找不到文件 {json_file}")
            return None, None, None, None
        except json.JSONDecodeError:
            print(f"错误: {json_file} 不是有效的JSON文件")
            return None, None, None, None
        except Exception as e:
            print(f"错误: {str(e)}")
            return None, None, None, None

if __name__ == "__main__":
    detector = LoopPatternDetector(min_pattern_length=2, max_cycle_length=200)
    
    # 运行完整分析
    results, pattern_stats, index_stats, prefix_stats = detector.run_complete_analysis(
        json_file="./output/trace-output/struct_array_list.json",
        pattern_output_file="./output/pattern/pattern_statistics.json",
        path_vars_output_file="./output/pattern/path_vars.json",
        prefix_output_file="./output/pattern/path_prefix_statistics.json"
    )