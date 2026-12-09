# Reviewer Guide（5 分钟离线复核手册）

本手册用于快速核验 `multistep-scientific-data-analysis` **v2.0.0** 的纯离线自包含性、只读 SQLite 安全防护、非静默清洗账本、统计完整性、可编辑图表与同源数字回填能力。

## 1. CLI 冒烟与只读目录防呆（~10 秒）

```bash
python3 scripts/pipeline_engine.py --help
python3 scripts/pipeline_engine.py init --help
python3 scripts/pipeline_engine.py run --help
```

- 全部返回 `exit 0`（兼容 Python 3.9–3.14，`argparse` 无裸 `%`）；入口首行设 `sys.dont_write_bytecode = True`，不加 `-B` 也不写入 `__pycache__` / `.pyc`。

## 2. 全量离线回归单元测试（~15 秒）

```bash
python3 -B -m unittest discover -s tests -v
```

覆盖 8 组测试：
1. `test_cli_help_and_zero_pycache`：全子命令 `--help` 与零 `.pyc` 校验；
2. `test_sqlite_readonly_blocks_mutating_sql_and_runs_audit`：验证 SQLite `mode=ro` 只读查询、`sql_queries` 审计表落盘以及 `DROP/DELETE/UPDATE` 硬拦截；
3. `test_csv_sqlite_parity_and_full_14col_brief`：验证 14 列宽表在 `case-brief.md` 完整展示不截断，以及 CSV-vs-SQLite 行数/均值一致性核对；
4. `test_multigroup_posthoc_sensitivity_and_charts`：验证 3 组 ANOVA/Kruskal-Wallis、自动两两事后 Holm 校正、异常值非破坏标记与敏感性 $p$ 值及可编辑 SVG 组图；
5. `test_ols_se_vif_cv5_and_derive_column`：验证 AST 安全 `derive_column`、多元 OLS 系数 SE/$t$/$p$/95% CI、共线性 `VIF >= 10` 预警、5 折 CV 及预测-实测 SVG 散点图；
6. `test_corr_matrix_chi_square_and_format_backfill`：验证 `corr_matrix` 热图 + CSV、`chi_square` + Cramér's $V$、`{{key:.4f}}` 安全格式化回填与未解析占位符预警；
7. `test_minimal_demo_and_reproduce_pipeline_py`：运行 `examples/minimal-demo/` 合成样例并实际通过子进程复跑生成的 `reproduce_pipeline.py`；
8. `test_ablation_passes`：校验 `7/7 PASS` 离线同输入消融基准。

## 3. 同输入离线消融基准（~5 秒，合成样本，非正式评测案例）

```bash
python3 -B benchmarks/run_ablation.py
```

## 4. 最小合成示例体验（~10 秒）

见 [examples/minimal-demo/README.md](examples/minimal-demo/README.md)（内含 `sample-case.json` 与 `sample-data.csv`，明示为合成演示样本）。

## 5. 安全与边界核查

- **只读数据库**：所有 `sqlite3.connect` 强制 `file:...?mode=ro` URI + 正则拦截 `DROP/DELETE/UPDATE/INSERT/ALTER/REPLACE/TRUNCATE/ATTACH/DETACH/CREATE/VACUUM/PRAGMA =`。
- **零 `eval()`**：`derive_column` 采用 AST 节点白名单且幂次硬限 `|p| <= 50`。
- **可选依赖诚实降级**：缺 `scipy` 时在 `p_source` 标明 `stdlib_normal_approx` / `stdlib_approx`；缺 `matplotlib` 时仅输出纯标准库可编辑 SVG，不伪造 PNG/PDF。
