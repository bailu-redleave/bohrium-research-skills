# SUBMISSION — 多步骤科研数据分析编排引擎（`multistep-scientific-data-analysis` v2.0.0）

## 1. 好任务

科研数据分析很少是单步脚本，而是“多源只读导入 → 核对字典与库表一致性 → 非静默清洗与特征派生 → 前提自检统计检验 → 可视化出图 → 同源报告回填”的耦合链条。基础 Agent 常见五大缺陷：
1. **静默改数据**：丢弃重复行、缺测或异常值却不记录前后行数与分布变化；
2. **忽视多源一致性与只读安全**：同时存在 CSV 快照与 SQLite 数据库时不核对行数/均值差异，或未加只读保护误改数据库；
3. **统计不完整 / 缺校正**：$\ge 3$ 组 ANOVA 只报总 $p$ 值不做两两事后检验、OLS 只报 $R^2$ 缺系数 SE/VIF/5 折交叉验证、多假设检验不做多重比较校正、异常值不做敏感性对比；
4. **图表与正文脱节**：手抄数字进 Markdown 报告导致正文、表格与图元口径漂移；
5. **不可复跑**：缺少声明式快照、`data-dictionary.csv`、`stats-summary.csv` 与独立复现脚本。

## 2. 好作品

- **100% 纯 Python 3.9+ 标准库底座**（[scripts/pipeline_engine.py](scripts/pipeline_engine.py) + [scripts/core_guardrails.py](scripts/core_guardrails.py)，首行 `sys.dont_write_bytecode = True`）：
  - **Stage 1 只读摄入与跨源核对**：CSV/TSV 自动编码与分号分隔回退、SQLite `file:...?mode=ro` 只读 URI 与写语句硬拦截（`DROP/DELETE/UPDATE/INSERT/ALTER/PRAGMA =`）、**全列不截断画像**、重复行索引样本、**CSV-vs-SQLite 一致性核对**与多条 `sql_queries` 审计；
  - **Stage 2 非静默清洗与派生账本**：支持 `rename_columns`、`drop_exact_duplicates`、`drop_key_duplicates`、`drop_missing`、`impute_median/mean`、`flag_outliers_iqr`（非破坏标记）、`drop_flagged_outliers`、`filter_range`、`filter_category`、AST 白名单 `derive_column`（零 `eval()`）与 `standardize_zscore`，逐条写入 `cleaning-ledger.csv`；
  - **Stage 3 前提自检与完整统计套件**：Shapiro-Wilk / Levene 前提检测（装有 SciPy 时精确计算）、Welch $t$ / Mann-Whitney $U$（Cohen's $d$ / rank-biserial $r$）、ANOVA / Kruskal-Wallis（$\eta^2$ / $\varepsilon^2$ + **自动 Holm 校正两两事后检验**）、`correlation`、`corr_matrix`（共线性 `|r|>=0.85` 预警）、**多元 OLS（SE / $t$ / $p$ / 95% CI / 标准化 $\beta$ / VIF / Durbin-Watson / 确定性 5 折 CV）**、`chi_square`（Cramér's $V$ + 期望频数 `<5` 预警）、异常值敏感性复算与全局 Holm-Bonferroni 校正；
  - **Stage 4 可编辑矢量可视化**：纯标准库输出组间均数±SD SVG（保留 `y=0` 基线与 `data-*` 溯源属性）、散点+拟合线 SVG、OLS 预测-实测 SVG、相关性热图 SVG；安装 Matplotlib 时同步渲染 `300 DPI` 均值±SD + 箱线图双面板 PNG/PDF（`svg.fonttype='none'`, `pdf.fonttype=42`）；
  - **Stage 5 同源数字回填与可复现交付**：`report-template.md` 支持 `{{metric_key}}` 与安全格式串 `{{metric_key:.4f}}` 自动从 `metrics-registry.json` 回填，拦截未解析占位符；同步导出 `cleaned_data.csv`、`data-dictionary.csv`、`cleaning-ledger.csv`、`stats-summary.csv`、`analysis-report.md`、`pipeline-spec.snapshot.json`、**`reproduce_pipeline.py`**、`validation.json` 与 `result.json`。
- **2 命令极简闭环**：`init` → `run`（默认非阻断 `rc=0`，严格门禁加 `--strict`），8–14 步内交付。

## 3. 好效果

离线同输入消融基准 [benchmarks/run_ablation.py](benchmarks/run_ablation.py)（全合成表格与临时 SQLite 库，非正式评测案例）实跑 **7/7 PASS**：

| 消融项 | 模拟基础 Agent 典型缺陷 | 加载本 Skill 引擎实测结果 |
|---|---|---|
| `A1_sqlite_readonly_and_parity` | 误执行写 SQL 或漏检 CSV/SQLite 差异 | 硬拦截 `DROP TABLE`，精确捕获 CSV vs SQLite 行数与均值偏差 |
| `A2_non_silent_ledger_and_derive` | 静默删重复行/缺测，或手算派生列 | `cleaning-ledger.csv` 逐步记录前后行数，AST 安全派生 `ratio = a / b` |
| `A3_outlier_sensitivity_check` | 武断删异常值或忽略其对结论影响 | 非破坏 `flag_outliers_iqr` 同时报告主 $p$ 与剔除异常值敏感性 $p$ |
| `A4_anova_posthoc_and_holm` | 3 组只报总 $p$、未做多重比较校正 | 自动输出 3 对两两事后 `p_welch_holm`/`p_mwu_holm` 与全局 `p_adj_holm` |
| `A5_ols_se_vif_and_5fold_cv` | OLS 只报训练集 $R^2$ 忽视共线性/过拟合 | 输出 SE/$t$/$p$/95% CI、检出高 `VIF >= 10` 并计算确定性 5 折 `cv5_r2` |
| `A6_corr_matrix_heatmap_and_chi2` | 缺少多变量相关矩阵与分类列联检验 | 导出 `correlation-matrix_*.csv`、SVG 热图与 $\chi^2$/Cramér's $V$ |
| `A7_single_source_format_backfill` | 手抄数字漂移或漏填占位符 | `{{A1.r2:.4f}}` 精确格式化回填，自动捕获未解析键 `{{missing_key}}` |

配套 [tests/test_workflow.py](tests/test_workflow.py) 提供 **8 项离线回归单测**（含 [examples/minimal-demo/](examples/minimal-demo/README.md) 合成样例与 `reproduce_pipeline.py` 实际子进程复跑）。
