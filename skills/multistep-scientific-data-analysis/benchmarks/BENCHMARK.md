# Offline Ablation Benchmark（合成对照基准说明）

运行 [run_ablation.py](./run_ablation.py) 对 **5 组多步数据分析痛点** 做同输入实测（合成样本与合成 SQLite 库，非正式案例）：
1. **A1** — 只读 SQLite 查询 + `DROP TABLE` 写语句硬拦截
2. **A2** — 非静默清洗账本（精确追踪去重、缺失插补与异常值标记）
3. **A3** — 偏态/异常值组间比较前提自检 + 非参数推荐 + 剔除异常值敏感性复算
4. **A4** — 纯标准库多元 OLS 精确恢复与 Holm-Bonferroni 多重比较校正
5. **A5** — `{{metric_key}}` 同源报告回填与断键占位符拦截
