# 科研统计分析与结果解读引擎（v3.1.0）

## 好任务

科研统计分析的核心痛点不仅是算对 $p$ 值，而是区分独立样本与重复测量配对设计、在看 $p$ 值之前先核查统计前提（正态性、方差齐性、回归残差正态性与异方差、共线性、样本量与异常值敏感性）、明确效应量方向与 95% CI 适用边界、控制多重检验错误率，并清晰区分「统计显著（$p<0.05$）」与「科学实际意义」，在观测数据上克制因果过度推断。本 Skill 面向 CSV/TSV/JSON 与只读 SQLite 科研表格，将“跨库对账画像 → 假设核查与双轨推断 → 异方差/敏感性/事后多重校正 → 轻量诊断图与结论强绑定复跑”工程化为可独立复核闭环。

## 好作品

入口 [SKILL.md](SKILL.md) 配合纯 Python 3.9+ 标准库核心的 `scripts/stats_engine.py` 与 `scripts/core_guardrails.py` 实现两步闭环（详尽规则见 [references/domain-rules.md](references/domain-rules.md)）：
1. **只读数据画像与 CSV-vs-SQLite 对账（`init`）**：解析 `/input/` 全部表格与只读 SQLite 数据库（自动执行共享列逐行 multiset 哈希对账，兼容 SQLite 附加主键列），输出精确行数、重复行、偏度/峰度/正态性、IQR 异常值、零方差标识、覆盖多表与 OLS 的预填 `stats-spec.starter.json` 及早期 `partial` 检查点。
2. **假设核查统计、残差异方差、诊断图与实践意义对照（`build`）**：
   - 支持按列缺失码（`missing_tokens_by_column`）、`descriptive`、`two_group_comparison`（Welch $t$ + Hedges' $g$/Cohen's $d$ + $n\le 64$ 含并列精确动态规划 Mann-Whitney $U$ + rank-biserial $r$ + 确定性 Bootstrap 中位数差 95% CI）、`paired_t`、`multi_group_comparison`（中位数中心 Levene + Welch/One-way ANOVA + Kruskal-Wallis + Holm 校正两两 Welch $t$/MWU 事后检验）、`correlation`（Pearson + 小样本精确置换 Spearman + Bootstrap $\rho$ 95% CI）、`ols_regression`（截距与斜率 SE/95% CI + 标准化 $\beta$ + VIF + Durbin-Watson + **残差 Shapiro-Wilk/Jarque-Bera 正态性 + Koenker Breusch-Pagan 异方差检验**）、`categorical_chi2`（2×2 低期望自动切换双侧 Fisher）及只读 `sql_query`；
   - 自动计算 IQR 异常值去除前后敏感性并落盘 `statistical-assumptions-and-sensitivity.csv`（按契约同步输出 `assumptions-and-sensitivity.csv`）；全部主检验统一 Holm-Bonferroni 校正，并生成结构化「统计显著 vs 科学实际意义」对照表与轻量纯标准库可编辑矢量诊断图（`diag_*.svg`）；每条 `interpretations[]` 强制绑定已计算的 `analysis_id`，拦截观测数据未否定因果断言；交付 `reproduce_stats.py` 与双接口 `verify_stats_analysis.py`（兼容位置参数与 `--output-dir`/`--input-dir`）。

## 好效果

全部验证基于本机合成样例、UCI/SQLite 盲测夹具与 SciPy 离线交叉核验完成（未接触平台隐藏素材，不编造线上分数）：
- **全量回归与新增诊断单测**：通过 `tests/` 全部 28 项测试（涵盖重名列/错宽行/SQLite 表名守卫、配对检验、精确动态规划秩检验与穷举核验、多组自动 Holm 事后检验、OLS 标准化 $\beta$/VIF/Durbin-Watson/Shapiro-Wilk/Breusch-Pagan 异方差检验、共享列 CSV-vs-SQLite 逐行哈希对账、IQR 敏感性与 Bootstrap 95% CI、秩检验效应量匹配与统计显著 vs 实际意义分级、按真实纳入样本绘制的轻量矢量诊断图、纯标准库无 SciPy 降级、`output_contract.required_files` 防残留校验、`verify_stats_analysis.py --output-dir` 验真及 `reproduce_stats.py` 一致复跑），0 失败、0 跳过。
- **消融对抗**：通过 `benchmarks/run_ablation.py` 全部 6 项反作弊探针（无绑定解读拦截、观测因果断言拦截、行数造假拦截、写 SQL 拦截、缺清洗规则拦截、越界声明拦截）。
- **边界与限制**：核心计算、Koenker Breusch-Pagan、Jarque-Bera 与矢量诊断图零第三方依赖（安装 SciPy 时自动升级精确分布尾概率与 Shapiro-Wilk）；复杂分层/纵向混合模型需另建专用模型。
