# Offline Same-Input Ablation Benchmark (`multistep-scientific-data-analysis` v2.0.0)

> **声明**：全部输入为脚本实时生成的**合成 CSV 与临时 SQLite 表**，仅用于离线核验本 Skill 的确定性工程能力，**不冒充平台正式隐藏案例或正式得分**。

## 运行命令

```bash
python3 -B benchmarks/run_ablation.py
```

## 7 组同输入对照项

1. **`A1_sqlite_readonly_and_parity`**：硬拦截 `DROP TABLE` 写 SQL，并精准检出 CSV 快照与 SQLite 表的行数/均值差异。
2. **`A2_non_silent_ledger_and_derive`**：非静默清洗账本逐步记录去重/删缺测前后行数，AST 安全 `derive_column` 处理除零为缺失而不崩溃。
3. **`A3_outlier_sensitivity_check`**：非破坏性 `flag_outliers_iqr` 标记异常值，自动输出剔除异常值敏感性 `sensitivity_without_outliers_p`。
4. **`A4_anova_posthoc_and_holm`**：3 组 ANOVA/Kruskal-Wallis 自动输出全部两两事后检验（Holm 校正 `p_welch_holm` / `p_mwu_holm`）与全局 Holm-Bonferroni 校正。
5. **`A5_ols_se_vif_and_5fold_cv`**：多元 OLS 精确计算 SE/$t$/$p$/95% CI、检出高共线性 `VIF >= 10` 并完成确定性 5 折交叉验证（`cv5_r2`）。
6. **`A6_corr_matrix_heatmap_and_chi2`**：全变量相关矩阵 CSV + 可编辑 SVG 热图 + 共线性预警，以及分类列联表 $\chi^2$ 与 Cramér's $V$。
7. **`A7_single_source_format_backfill`**：验证 `{{metric_key:.4f}}` 安全格式化回填并准确拦截未解析占位符 `{{does_not_exist}}`。
