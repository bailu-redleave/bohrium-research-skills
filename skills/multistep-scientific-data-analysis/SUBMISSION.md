# SUBMISSION — 多步骤科研数据分析编排引擎（`multistep-scientific-data-analysis` v1.0.0）

## 1. 好任务

科研数据分析的真实形态不是孤立算一个数字，而是“导入/SQLite 查询 → 字段核对 → 清洗去重与异常处置 → 统计前提校验与检验 → 可视化 → 报告数字回填”五段串联。基础 Agent 的四大典型失真：① 静默删行/删异常值无账本；② 跳过分布与方差前提直接套 $t$ 检验、忽略多重比较校正；③ 直接对数据库执行不安全操作或忽略重复行/编码问题；④ 报告正文手抄数字与底层计算结果脱节。

## 2. 好作品

- **零依赖五段式引擎**：[scripts/pipeline_engine.py](scripts/pipeline_engine.py) 仅依赖 Python 3.9+ 标准库（内置只读 `sqlite3` `mode=ro` URI、多元 OLS、秩检验、Holm-Bonferroni 校正与可编辑 SVG 绘图）；安装 `scipy.stats` 时自动切换精确 $p$ 值并在 `p_source` 如实标注来源。
- **2 命令闭环**：`init`（SHA-256 原始快照 + 多编码 CSV/TSV/JSON 与 SQLite `sqlite_master` 画像 + 缺失/重复/偏度/IQR 异常计数 + 早期 `partial` 检查点）→ `run`（声明式五段流水线：`cleaning-ledger.csv` + 参数/非参数双报 + 效应量 + 异常值敏感性对比 + Holm-Bonferroni + `chart_*.svg` + `{{metric_key}}` 同源报告回填 + 严格 `output_contract` 封装）。
- **只读 SQL 安全**：硬拦截 `DROP/DELETE/UPDATE/INSERT/ALTER` 等写语句。

## 3. 好效果

离线同输入消融基准 [benchmarks/run_ablation.py](benchmarks/run_ablation.py)（合成数据与合成 SQLite 库，非正式评测案例）量化验证 5 项痛点改进：
- **SQLite 只读查询与写操作拦截**：精确读取只读表并拦截 `DROP TABLE` 注入；
- **非静默清洗账本**：逐条记录 `drop_exact_duplicates`、`impute_median`、`flag_outliers_iqr` 前后行数与受影响数，零静默丢行；
- **异常值敏感性与前提自检双报**：在偏态/含极端值分组上自动推荐非参数检验、同时给出参数+非参数 $p$ 值与剔除异常值敏感性 `sensitivity_without_outliers_p`；
- **Holm-Bonferroni 多重比较校正与多元 OLS 精确度**：OLS 精确恢复已知线性系数（$R^2 = 1.0$），Holm 校正满足单调性与 `p_adj >= p_raw`；
- **同源 `{{metric_key}}` 报告回填与断键拦截**：准确回填计算值并自动预警拼错的 `{{bad_key}}` 占位符。
