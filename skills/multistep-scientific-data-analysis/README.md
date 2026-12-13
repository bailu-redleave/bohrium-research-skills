# Multistep Scientific Data Analysis (`multistep-scientific-data-analysis` v2.2.0)

零硬依赖（纯 Python 3.9+ 标准库含 `sqlite3`）的五段式可复现科研数据分析编排 Skill，覆盖只读多源导入、CSV-vs-SQLite 一致性核对、非静默清洗与派生账本、前提自检统计检验、可编辑矢量可视化与 `{{metric_key}}` 同源数字回填。

## 五段式流水线

1. **Stage 1 只读摄入与画像（`init`）**：支持 CSV/TSV（多编码 + 分号回退）、JSON 数组与 SQLite（`mode=ro` 只读 URI）；计算 SHA-256、全列不截断画像（含偏度、超额峰度、`1.5×IQR` 异常值与重复行索引样本）、自动执行 **CSV-vs-SQLite 一致性核对**，输出 `data-dictionary.starter.csv`、`case-brief.md`、`pipeline-spec.starter.json` 与早期 `partial` 检查点。
2. **Stage 2 非静默清洗与派生（`cleaning_steps`）**：支持 `rename_columns`、`drop_exact_duplicates`、`drop_key_duplicates`、`drop_missing`、`impute_median`、`impute_mean`、`flag_outliers_iqr`（非破坏）、`drop_flagged_outliers`、`filter_range`、`filter_category`、`derive_column`（AST 白名单零 `eval()`）、`standardize_zscore`，逐条写入 `cleaning-ledger.csv`。
3. **Stage 3 前提自检与完整统计（`analyses`）**：
   - `describe`：全量描述统计与分位数；
   - `group_compare`：2 组（Welch $t$ / MWU / Cohen's $d$ / rank-biserial $r$）或 $\ge 3$ 组（ANOVA / Kruskal-Wallis / $\eta^2$ / $\varepsilon^2$ + **自动 Holm 校正两两事后检验**），自动附异常值敏感性 `sensitivity_without_outliers_p`；
   - `correlation`：Pearson $r$ & Spearman $\rho$ + 散点回归 SVG；
   - `corr_matrix`：全变量相关矩阵 CSV、共线性 `|r|>=0.85` 预警与可编辑 SVG 热图；
   - `ols_regression`：多元 OLS（系数 SE / $t$ / $p$ / 95% CI / 标准化 $\beta$ / **VIF 共线性** / Durbin-Watson / **确定性 5 折 CV**）+ 预测-实测 SVG；
   - `chi_square`：列联表 $\chi^2$ + Cramér's $V$ + 最小期望频数 `< 5` 预警；
   - 全局 **Holm-Bonferroni** 多重比较校正（`p_adj_holm`）。
4. **Stage 4 可编辑矢量可视化**：纯标准库生成含 `data-*` 属性的 SVG（柱图保留 `y=0` 基线、散点图、热图）；安装 Matplotlib 时自动补出 `300 DPI` 均值±SD + 箱线图双面板 PNG/PDF（`svg.fonttype='none'`, `pdf.fonttype=42`）。
5. **Stage 5 同源回填与可复现交付**：`{{metric_key}}` / `{{metric_key:.4f}}` 自动从 `metrics-registry.json` 回填至 `analysis-report.md`，输出 `cleaned_data.csv`、`data-dictionary.csv`、`stats-summary.csv`、`pipeline-spec.snapshot.json`、**`reproduce_pipeline.py`**、`validation.json` 与 `result.json`。

## 目录结构

| 路径 | 用途 |
|---|---|
| [SKILL.md](SKILL.md) | Agent 调用剧本（`init -> run` 2 命令闭环） |
| [SUBMISSION.md](SUBMISSION.md) | 提交自述（好任务 / 好作品 / 好效果） |
| [REVIEWER_GUIDE.md](REVIEWER_GUIDE.md) | 5 分钟离线复核手册 |
| [scripts/pipeline_engine.py](scripts/pipeline_engine.py) | 五段式主引擎 |
| [scripts/core_guardrails.py](scripts/core_guardrails.py) | 通用 Harbor 护栏与严格合同校验 |
| [references/stats-and-cleaning-rules.md](references/stats-and-cleaning-rules.md) | 清洗算子、统计口径、占位符命名与边界规范 |
| [assets/pipeline-template.json](assets/pipeline-template.json) | 声明式 `pipeline-spec.json` 模板 |
| [examples/minimal-demo/](examples/minimal-demo/README.md) | 可直接运行的合成 CSV 演示（非正式评测案例） |
| [benchmarks/run_ablation.py](benchmarks/run_ablation.py) | 7 组离线同输入消融基准 |
| [tests/test_workflow.py](tests/test_workflow.py) | 8 项离线回归单测 |

## 快速开始

```bash
python3 -B scripts/pipeline_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/da_work --output /tmp/da_out

python3 -B scripts/pipeline_engine.py run \
  --spec /tmp/da_work/pipeline-spec.starter.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/da_work --output /tmp/da_out
```

## 依赖与许可

- **必需**：Python 3.9+ 标准库（含 `sqlite3`）。
- **可选**：`scipy`（精确 $p$ 值 + Shapiro-Wilk + Levene）、`matplotlib`（`300 DPI` PNG/PDF 双面板图）。
- **许可**：MIT License（见 [LICENSE.txt](LICENSE.txt)）。

## 本版复核

Python 标准库，推荐 NumPy、SciPy、Matplotlib。逐行字符串比较会保留格式差异，需核查原始精度。

构造两张同均值表，行列重排判一致，交换对象观测值判不一致，截断抽样结果为未知。另测只读数据库、回归和异常值敏感性。

运行方法与最新参数以 SKILL.md 末节为准。

## 边界测试

新增带匹配数和文件哈希的左连接。实测缺失复合键、错拼字段、重复右键、常量和微量数据。

~~~bash
python3 -B -m unittest discover -s tests -p test_stress.py -v
~~~
