# 科研多步骤数据分析编排引擎（v2.4）

## 好任务

真实科研数据分析往往涵盖多表/SQLite 导入对账、非静默清洗与派生、假设核查与多重校正、出版级出图以及正文数字同源回填五个串联阶段。任何一步口径失真（例如多源表行数均值相同但样本配对错位、联表重复右键导致行爆炸、异常值静默删除、正文手抄数字与统计表脱节）都会令下游图表与结论整体失效。本 Skill 将 5 阶段编排、检查点审计、确定性统计、矢量/位图双轨出图与同源回填打包为一条可复跑、可独立验真的流水线。

## 好作品

入口 [SKILL.md](SKILL.md) 配合纯 Python 3.9+ 标准库核心的 `scripts/pipeline_engine.py` 实现两步闭环（详尽规则见 [references/stats-and-cleaning-rules.md](references/stats-and-cleaning-rules.md)）：
1. **阶段 1 只读快照与一致性核对（`init`）**：计算 `/input/` SHA-256、只读 URI 体检 CSV/TSV/JSON/SQLite 全表并执行 `row_multiset_match` 逐行哈希对账，输出全列不截断的 `case-brief.md`（附 5 阶段分析蓝图）、`data-dictionary.starter.csv`、`pipeline-spec.starter.json`、`report-template.starter.md` 与早期 `partial` 检查点。
2. **阶段 2–5 声明式执行与检查点落盘（`run`）**：
   - **非静默清洗与联表守卫**：`left_join` 默认校验 `many_to_one` 拦截重复右键与未授权失配，`drop_key_duplicates` 保留残缺键，`derive_column` 采用 AST 白名单安全表达式，`flag_outliers_iqr` 非破坏标列并输出 `cleaning-ledger.csv`；
   - **参数/非参数双报与多重校正**：2 组报 Welch $t$ + 精确动态规划 Mann-Whitney $U$（$n\le 64$ 含并列精确计数）；$\ge 3$ 组报 Welch/One-way ANOVA + Kruskal-Wallis + Holm 两两事后检验；自动计算去异常值敏感性 `sensitivity_without_outliers_p`；相关性报 Pearson + 精确小样本 Spearman + 共线性热图；OLS 报 SE/95% CI/标准化 $\beta$/VIF/Durbin-Watson/5 折 CV；2×2 低期望列联表自动切换双侧 Fisher；全部主检验统一 Holm-Bonferroni 校正；
   - **全图型出版导出与单源回填**：组图、散点、热图与 OLS 预测图均同步输出 `svg.fonttype='none'` 可编辑 SVG + 300-DPI PNG/PDF 及总览审核图 `/app/work/pipeline_charts_overview.png`；正文通过 `{{metric_key}}` 从 `metrics-registry.json` 同源回填，并输出 `stage-checkpoints.json`、`replay-inputs.json` 与一键复跑脚本 `reproduce_pipeline.py`。

## 好效果

全部验证基于本机合成表、SQLite 快照与对抗夹具离线完成（未接触平台隐藏素材，不编造线上分数）：
- **全量单测**：通过 `tests/` 全部 25 项测试（覆盖多源同均值换序/错配对账、精确 DP 秩检验与 184,756 次穷举交叉核验、联表重复右键/缺失键守卫、常量组/稀疏列联表/平移回归、5 阶段检查点、`report-template.starter.md`、散点/热图/OLS 300-DPI PNG+PDF 渲染与非空 `answer_markdown` 回退），0 失败、0 跳过。
- **消融对抗**：通过 `benchmarks/run_ablation.py` 全部 7 项反作弊探针（SQL 写操作拦截、未解析回填占位符拦截、危险派生表达式拦截、重复分析 ID 拦截、复跑字节级一致校验）。
- **边界与限制**：核心统计与 SVG 输出零第三方依赖；300-DPI PNG/PDF 预览需 Matplotlib（可选 Pillow 拼合总览图），缺失时自动降级纯标准库 SVG 并如实披露。

## v3.0.0 增量升级说明

- v3.0.0 迭代：自动预填只读 SQLite 校验查询并回写入 `metrics-registry.json`、输出 `sensitivity-summary.csv` 与报告异常值敏感性表、升级 16 列全标注热图/散点 95% CI 带/箱线个体点叠加及多图拼版 `summary_figure.png`（26/26 单元测试通过）。
