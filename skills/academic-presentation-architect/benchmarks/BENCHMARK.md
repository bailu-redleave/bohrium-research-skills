# Offline Ablation Benchmark（合成对照基准说明）

运行 [run_ablation.py](./run_ablation.py) 对 **5 组学术汇报高发缺陷** 做同输入实测（合成样本，非正式评测案例）：
1. **A1** — 纯标准库 OOXML 母版/版式/起始稿解析（无 `python-pptx` 依赖）
2. **A2** — 主体页数与目标时长 `±12%` 偏离拦截
3. **A3** — 高密度“文字墙”与讲稿复读（Jaccard `> 0.72`）检测
4. **A4** — 5 级页级证据映射（含 JATS 空格兼容）与缺失图表引用检测
5. **A5** — Q&A 覆盖预警与 `additionalProperties: false` 契约收敛
