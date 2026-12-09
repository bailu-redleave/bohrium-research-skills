---
name: numerical-method-verifier
description: >-
  围绕论文数值方法的参数、代码、指标验算与差异归因场景，构建可独立复核的端到端数值验证闭环：捕获真实运行环境快照（Python/OS/CPU/科学计算库版本与随机种子），静态盘点论文材料、数据表与候选脚本的默认参数/CLI，真实隔离执行包内候选数值方法并做重复运行确定性检验，区分参数来源（paper_specified / code_inferred / user_chosen），基于事前容差（abs_tol / rel_tol）自动复算绝对与相对偏差，对超差项做结构化归因并严格拦截“把合成试验冒充原作者代码/物理实验/全量PMLB复现”的越界声明，输出分级复现结论、完整验算表与 result.json。不适用于论文语言润色或无代码/无数值指标的纯概念问答。
license: MIT
metadata:
  version: "3.0.0"
  compatibility: "Python 3.9+ stdlib core; runs candidate numerical scripts with installed scientific Python stack"
---

# 论文数值方法运行、容差验算与差异归因引擎（Numerical Method Verifier v3.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **3 条核心命令（`init` → `run` 实跑候选脚本 → `build` 审计交付）**，控制在 **8–14 步**内完成交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/repro_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True` 兼容只读 `/skills/weekly-skill`），通过隔离进程实际执行输入包内候选数值方法并落盘不可篡改运行回执。完整分级判定与差异归因规则见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：捕获环境快照并一键盘点论文、数据与候选代码（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/repro_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **真实环境快照**：输出 `/app/work/env-snapshot.json`（Python、OS、CPU 核数、`PYTHONHASHSEED` 及 `numpy`/`scipy`/`pandas`/`sklearn`/`torch` 等实测版本）。
2. **代码 AST 对比 + 数据 + 论文全量盘点**：扫描 `/input/` 全部文件并计算 SHA-256，对候选 `.py` 脚本自动抽取导入库、默认常量、CLI 参数与随机种子，有 2+ 份候选脚本时输出逐行差异 `/app/work/candidate-code-diff.md`；提取论文参数/容差线索至 `/app/work/case-brief.md`，输出预填草稿与早期 `partial` 检查点 `/app/output/result.json`。

---

## 第二步：真实运行包内全部候选数值方法并检验确定性

精读 `/app/work/case-brief.md` 与候选脚本源码后，**务必实际执行包内全部候选数值方法**（例如两份候选方法脚本均须运行并生成回执，绝不凭静态阅读估算数值结果）：

```bash
python3 "$SKILL_ROOT/scripts/repro_engine.py" run \
  --script /input/<candidate_a.py> --label method_a --repeats 2 --work /app/work
python3 "$SKILL_ROOT/scripts/repro_engine.py" run \
  --script /input/<candidate_b.py> --label method_b --repeats 2 --work /app/work
```

如需传参或指定工作目录，附加 `--args "..."`、`--cwd <dir>`、`--seed <int>` 或改用 `--cmd "..."`。每条 `run` 自动记录退出码、耗时、stdout/stderr 尾部、产出文件 SHA-256、自动解析指标与**多次重复运行最大波动（`max_repeat_delta`）**至 `/app/work/runs/run_<label>.json`，以区分随机波动与方法/公式性差异。

---

## 第三步：参数对齐、容差验算、差异归因与交付（1 条命令）

基于 `/app/work/repro-spec.starter.json`（格式见 [assets/repro-spec-template.json](./assets/repro-spec-template.json)）与 `/app/work/corpus-digest.md` 编写 `/app/work/repro-spec.json`（若 `case.json` 含额外契约字段可写入 `contract_fields`）及直答全部任务要求的 `/app/work/answer.md`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/repro_engine.py" build \
  --spec /app/work/repro-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

### 六条数值验算保真红线（直接决定 40 分实际效果与 25 分增益）

1. **必须实际运行包内候选方法并绑定真实回执**：`executed_methods[]` 中每项 `run_id` 必须对应 `/app/work/runs/run_<label>.json`，严禁伪造运行输出。
2. **严守合成试验与缺失来源边界（最高优先级防越界）**：组织方提供的合成试验或候选脚本**不是原作者原始代码、物理实验或全量 PMLB 复现**；缺失的原始仓库、原始数据集或硬件条件必须明确保留在 `missing_original_artifacts[]` 与 `scope_boundaries` 中，**严禁宣称完全复现原作者实验或全量基准**。
3. **三类参数来源显式区分**：`parameter_alignment[]` 中每项超参/数值配置必须标注 `source_type` 为 `paper_specified`（论文明确给出）、`code_inferred`（从代码默认值推断）或 `user_chosen`（自行设定），正文、附录与代码冲突处设 `conflict: true` 并附原文短引。
4. **事前容差精确复算**：`metric_comparisons[]` 必须填写事前容差（`abs_tol` 和/或 `rel_tol`），引擎自动复算 `abs_error`、`rel_error` 与 `within_tolerance` 并校验口径一致性。
5. **超差项必须给出可核验归因**：所有 `within_tolerance = false` 指标必须在 `discrepancy_attributions[]` 归入规范类别（`environment` / `data_or_synthetic_scope` / `parameter_mismatch` / `implementation_or_formula` / `stochastic_seed` / `paper_underspecification` / `missing_original_artifact`）并给出现场证据。
6. **诚实分级复现结论**：`reproducibility_verdict` 仅限 `reproducible` / `partially_reproducible` / `not_reproducible` / `insufficient_evidence`；存在超差指标、合成试验边界或缺失原始数据时，**不得给无限定 `reproducible`**。

- **完整交付物（`/app/output/`）**：`result.json`、`reproducibility-report.md`、`metric-comparison.csv`、`parameter-alignment.csv`、`discrepancy-attribution.csv`、`env-snapshot.json`、`run-receipts.json`、`reproduce_all.py`、`validation.json`。**最终回复中直接给出清晰的环境快照、两份候选方法实跑结果与重复性、参数来源对照、事前容差偏差表、差异归因、合成试验与缺失来源边界及 `/app/output/` 交付清单。**

---

## 异常处理原则

- **脚本报错 / 缺依赖 / 超时**：保留真实非零退出码与 `stderr_tail` 于 `run_<label>.json`，在 `uncertainties.runtime_blocked` 说明阻塞点与可人工接管位置，按实况标 `partially_reproducible` / `not_reproducible` / `insufficient_evidence`，绝不伪造正常数值。
- **论文未公布关键参数或原始数据**：登记入 `missing_original_artifacts[]` 与 `parameter_alignment[]`，严禁凭猜测补全后宣称完全复现。
