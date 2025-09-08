import output_file as of
import os

def create_address_map():
    struct_name = "section_path_id_3"
    new_section = of.parse_json_file(f"./output/nested-fields/{struct_name}/nested_fields_new.json")
    section = of.parse_json_file(f"./output/nested-fields/{struct_name}/nested_fields.json")
    with open(f"./output/nested-fields/{struct_name}/nested_fields_address_map.txt", "w", encoding="utf-8") as f:
        for section_name, section_value in section.items():
            new_map = new_section.get(section_name, {})
            for var_name, addr in section_value.items():
                ori_addr = addr
                opt_addr = new_map.get(var_name, None)
                if opt_addr and ori_addr != opt_addr:
                     f.write(f"{ori_addr:<25} {opt_addr:<25}\n")

if __name__ == "__main__":
    create_address_map()