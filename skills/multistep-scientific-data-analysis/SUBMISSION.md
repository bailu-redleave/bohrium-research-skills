# 科研多步骤数据分析编排引擎（v3.1.1）

## 好任务

真实科研数据分析往往串联多表/SQLite 导入对账、非静默清洗与派生、假设核查与多重校正、出版级出图以及正文数字同源回填五个阶段。任何一步口径失真或单步边缘异常导致整条流水线崩溃（例如列名大小写微差、重复标记列、空分组、联表失配、SQLite 跨库对账缺失、正文手抄数字与统计表脱节），都会让下游图表与分析报告整体失效。本 Skill 将 5 阶段编排、非阻断单步容错、确定性统计诊断、矢量/300-DPI 联图与同源回填打包为一条开箱即用、可独立复跑验真的流水线。

## 好作品

入口 [SKILL.md](SKILL.md) 配合纯 Python 3.9+ 标准库核心的 `scripts/pipeline_engine.py` 与 `scripts/core_guardrails.py` 实现 2 命令闭环（详尽规则见 [references/stats-and-cleaning-rules.md](references/stats-and-cleaning-rules.md)）：
1. **阶段 1 只读快照、对账与 4 步开箱骨架（`init`）**：计算 `/input/` SHA-256、只读 URI 核验 CSV/TSV/JSON/SQLite 全部可读表并执行 `row_multiset_match` 逐行哈希对账，输出全列不截断的 `case-brief.md`、`data-dictionary.starter.csv`、已预填核验只读 `SQL1..3` + 智能 `flag_outliers_iqr` + 完整 4 步 `analyses[]`（多表场景自动附带次表 `source_file` 分析）的 `pipeline-spec.starter.json`、精确占位符模板 `report-template.starter.md` 与早期 `partial` 检查点。
2. **阶段 2–5 非阻断声明式执行与单源回填（`run`）**：
   - **安全硬拦截 + 非安全单步软降级**：写操作 SQL 与目录越界路径严格报错拦截；列名微差自动模糊匹配，空分组/未知步骤/联表右键重复/缺失模板等非安全边缘情况改为单步 `status: "partial_warning"` 软跳过并记录诊断告警（`--strict` 模式仍可严格拦停），确保整条流水线稳定交付；
   - **双轨统计与残差诊断**：2 组报 Welch $t$ + 精确动态规划 Mann-Whitney $U$（$n\le 64$ 含并列精确计数）；$\ge 3$ 组报 Welch/One-way ANOVA + Kruskal-Wallis + Holm 两两事后检验；自动落盘 `sensitivity-summary.csv`（全样本 vs 去 IQR 异常值稳健性对比）；相关性报 Pearson + 精确小样本 Spearman + 最多 16 列全标注热图；OLS 报 SE/95% CI/标准化 $\beta$/VIF/Durbin-Watson/Breusch-Pagan 异方差检验/残差 Shapiro 正态性/5 折 CV；2×2 低期望列联表自动切换双侧 Fisher；全部主检验统一 Holm-Bonferroni 校正；
   - **出版级拼图与单源回填**：所有图型同步输出 `svg.fonttype='none'` 可编辑 SVG + 300-DPI PNG/PDF 及合成总览图 `summary_figure.png`；正文通过 `{{metric_key}}` 从 `metrics-registry.json` 同源回填，并输出 `stage-checkpoints.json`、`replay-inputs.json` 与一键字节级复跑校验脚本 `reproduce_pipeline.py`。

## 好效果

全部验证基于本机合成表、多表 UCI/SQLite 盲测夹具与对抗探针离线完成（未接触平台隐藏素材，不编造线上分数）：
- **全量回归与容错单测**：通过 `tests/` 全部 34 项单元测试（涵盖多源同均值换序/错配对账、精确 DP 秩检验与 184,756 次穷举交叉核验、4 步开箱 `starter` 零未解析占位符跑通、辅助表顺序无关异常值隔离、联表防覆盖与 `one_to_one` 冲突跳过、Breusch-Pagan 异方差诊断、列名模糊匹配与单步 `partial_warning` 非阻断容错、写 SQL 与路径越界硬拦截、`output_contract.required_files` 防残留校验、Py3.9 兼容 `reproduce_pipeline.py` 字节级复跑一致），0 失败、0 跳过。
- **消融对抗**：通过 `benchmarks/run_ablation.py` 全部 7 项离线消融验证（SQL 写操作拦截、CSV-vs-SQLite 差异检出、非静默清洗账本与安全派生、IQR 异常值敏感性、3 组 ANOVA+Holm 事后检验、OLS VIF+5 折 CV、相关热图+卡方及单源格式化回填）。
- **边界与限制**：核心统计、Breusch-Pagan 与 SVG 输出零第三方依赖；Shapiro-Wilk 正态性需 SciPy，300-DPI PNG/PDF 与 `summary_figure.png` 需 Matplotlib/Pillow，缺失时自动降级纯标准库并如实披露。
