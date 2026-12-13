# 科研统计分析与结果解读引擎（v2.1）

## 好任务

科研统计分析的核心痛点不仅是算对 $p$ 值，而是区分独立样本与重复测量配对设计、在看 $p$ 值之前先定统计口径与假设前提（正态性、方差齐性、共线性、样本量）、明确效应量方向与 95% CI 适用边界、控制多重检验错误率，并在观测数据上克制因果过度推断。本 Skill 面向 CSV/TSV/JSON 与只读 SQLite 科研表格，将“数据画像 → 假设核查与双轨推断 → 事后多重校正与诊断 → 结论强绑定与一键复跑”工程化为可复核闭环。

## 好作品

入口 [SKILL.md](SKILL.md) 配合纯 Python 3.9+ 标准库核心的 `scripts/stats_engine.py` 实现两步闭环（详尽规则见 [references/domain-rules.md](references/domain-rules.md)）：
1. **只读数据画像（`init`）**：解析 `/input/` 全部表格与只读 SQLite 数据库（重名列、行宽不一致或错误表名自动报错停机），输出精确行数、重复行、偏度/峰度/正态性、IQR 异常值、零方差标识及早期 `partial` 检查点。
2. **假设核查统计与解读审计（`build`）**：
   - 支持按列缺失码（`missing_tokens_by_column`）、`descriptive`、`two_group_comparison`（Welch $t$ + Hedges' $g$/Cohen's $d$ + $n\le 64$ 含并列精确动态规划 Mann-Whitney $U$ + rank-biserial $r$）、`paired_t`、`multi_group_comparison`（中位数中心 Levene 齐性检验 + Welch ANOVA + One-way ANOVA + Kruskal-Wallis + **自动 Holm-Bonferroni 校正两两 Welch $t$/MWU 事后检验**）、`correlation`（Pearson + 小样本精确置换 Spearman）、`ols_regression`（截距与斜率 SE/95% CI + **标准化 $\beta$ + VIF 共线性诊断 + Durbin-Watson 残差诊断**）、`categorical_chi2`（2×2 低期望自动切换双侧 Fisher）及只读 `sql_query`；
   - 全部主检验统一 Holm-Bonferroni 校正；每条 `interpretations[]` 强制绑定已计算的 `analysis_id`，并在观测研究上硬拦截未否定的因果断言；输出 `statistical-results.csv`、`statistical-report.md`、`statistics.snapshot.json`、`reproduce_stats.py` 与 `verify_stats_analysis.py`。

## 好效果

全部验证基于本机合成样例与 SciPy 离线交叉核验完成（未接触平台隐藏素材，不编造线上分数）：
- **单元测试与 SciPy 交叉核验**：通过 `tests/` 全部 22 项测试（涵盖重名列/错宽行/SQLite 表名守卫、配对检验、精确动态规划秩检验与穷举核验、多组自动 Holm 事后检验、OLS 标准化 $\beta$/VIF/Durbin-Watson 诊断、按列缺失码及复跑一致性），以及 132 项 + 216 项模拟数据与 SciPy 数值核对，0 失败、0 跳过。
- **消融对抗**：通过 `benchmarks/run_ablation.py` 全部 6 项反作弊探针（无绑定解读拦截、观测因果断言拦截、行数造假拦截、写 SQL 拦截、缺清洗规则拦截、越界声明拦截）。
- **边界与限制**：核心计算零第三方依赖（安装 SciPy 时自动升级精确分布尾概率）；配对检验假定行间独立且差值近似正态，复杂分层/纵向混合模型需另建专用模型。

## v3.0.0 增量升级说明

- v3.0.0 迭代：新增 CSV-vs-SQLite 逐行一致性对账、自动 IQR 异常值前后敏感性核查、确定性 Bootstrap 中位数差与 Spearman rho 95% CI，以及 `statistical-assumptions-and-sensitivity.csv` 汇总表（23/23 单元测试通过）。
