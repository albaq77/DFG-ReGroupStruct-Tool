1. 步骤1：执行 _0_extarct_phase.py 按照 phase 将 topn 线程的数据均分为 n 组

   ```bash
   python _0_extarct_phase.py
   ```

2. 步骤2：执行 _main_phase.py 按照每个phase绘制数据流图，并利用重排算法得到数据布局，关闭 --cleanup 可以得到每一个字段对应的 address

   > 如果 output 目录没有 static_table.json 文件，请从根目录手动复制进去

   ```
   python _main_phase.py
   ```

3. 步骤3：执行 parse_pkl.py 转换 pkl 为 json 格式

4. 步骤4：替换算法得到的分组，改名为 partitions.json, 替换步骤 2 输出目录下对应的 partitions.json

5. 步骤5：再次执行_main_phase.py --step 5，按照大工给的算法结果生成新的 layout 布局