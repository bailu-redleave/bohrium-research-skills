---
name: research-frontier-trend-analyzer
description: >-
  针对固定多源科研文献集合执行可独立复核的研究前沿与趋势分析：从真实输入文献抽取年份、发表口径（published/online_first/preprint）与主题证据，确定性复算时间切片占比与增速、追踪主题出现/合并/分裂/衰退及术语漂移、按非纯被引口径跨阶段遴选代表作（覆盖方法首创与长尾工作）、给出带检索范围与排除依据的研究空白及冲突证据双锚回链，严格拦截“全球穷尽/全球首次/已完成实验”越界声明并交付结构化表格与 result.json。不适用于单篇翻译、论文润色或无文献依据的开放预测。
license: MIT
metadata:
  version: "3.0.0"
  compatibility: "Python 3.9+ stdlib core; optional silent PyMuPDF/python-docx with safe fallback"
---

# 研究前沿与趋势分析引擎（Research Frontier & Trend Analyzer v3.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读材料与前沿建模 → `build`）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/frontier_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True`）。完整口径与判定规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：一键盘点真实多源文献与确定性基线时间分布（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/frontier_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **真实多源文献抽取**：扫描 `/input/`（最深 4 层）CSV/TSV/JSON/BibTeX/MD/TXT/XML/DOCX/PDF，提取全部文献记录与段落索引（`/app/work/material-index.json`）。
2. **基线年度切片与全量多源摘要**：直接按实际输入记录统计年度分布、缺失年份数及发表口径（`published` / `online_first` / `preprint`），写出完整任务契约与全量多源正文的 `/app/work/corpus-digest.md`、`/app/work/case-brief.md`、预填 `/app/work/frontier-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`。

---

## 第二步：四支柱前沿建模与原文回链

精读 `/app/work/corpus-digest.md`、`/app/work/case-brief.md` 与 `/input/` 原文材料（以实际输入文件与具体领域问题为唯一真源），基于 `/app/work/frontier-spec.starter.json`（样例见 [assets/frontier-spec-template.json](./assets/frontier-spec-template.json)）编写 `/app/work/frontier-spec.json`（`case.json` 额外契约字段入 `contract_fields`）及直答全部具体研究问题、前瞻检索协议与有界约束的 `/app/work/answer.md`。

### 六条前沿分析保真红线（直接决定 40 分实际效果与 25 分增益）

1. **四类可核对产物齐全**：必须完整交付 **时间趋势（`temporal_trends`）**、**主题演化（`topic_evolution`）**、**各阶段代表性工作（`representative_works`）** 与 **研究空白（`research_gaps`）**，绝不只罗列一份“热点清单”。
2. **时间趋势由真实统计支撑并写清日期口径**：`time_slices[]` 的 `count`、`share` 与 `growth_rate` 必须与实际输入记录一一对应；明确标注 `date_basis`（`published` / `online_first` / `preprint` / `mixed`），区分小样本离散波动与真实拐点。
3. **主题演化必须交代时间节点、动因与术语漂移**：为每条主题标注规范状态（`emerging` / `growing` / `merging` / `splitting` / `plateau` / `declining`）、阶段与转换事件，显式合并同义新词或拆解同名异义，绝不把术语换皮当新主题。
4. **代表作严禁仅按总被引排序**：覆盖早/中/近期各阶段并写明 `selection_criterion`（如 `methodological_pioneer`、`benchmark_milestone`、`clinical_translation`、`contradictory_evidence`），避免遗漏长尾中的方法首创工作。
5. **研究空白必须附检索范围与排除依据**：`research_gaps[]` 须标明 `gap_type`（`recurring_unresolved` / `scale_or_target_failure` / `unresolved_conflict` / `methodological_bottleneck` / `corpus_coverage_gap`）与具体 `exclusion_or_scope_evidence`，**绝不把“当前语料未检出”等同于“全球无人研究”**。
6. **严禁越界宣称全球完备性或已完成实验**：所有结论严格限定在当前输入语料与研究问题边界内，**绝不宣称全球穷尽、全球首次或已完成实体实验**；冲突文献须在 `conflicts[]` 并列双方定位与逐字原话。

---

## 第三步：一键执行 10 项确定性审计与多表交付（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/frontier_engine.py" build \
  --spec /app/work/frontier-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动复算时间片占比与增速、拦截仅按被引选代表作、拦截缺排除证据的空泛研究空白、拦截全球穷尽越界声明、校验 5 级原话对齐与 `output_contract` 并清除 `.checkpoint_sha`。

- **完整交付物（`/app/output/`）**：`result.json`、`frontier-trend-report.md`、`frontier-audit-checklist.md`、`temporal-slices.csv`、`topic-evolution.csv`、`representative-works.csv`、`research-gaps.csv`、`evidence-matrix.csv`、`recompute_trends.py`、`validation.json`。**最终回复中直接给出清晰的时间趋势表、主题演化与术语归一、各阶段代表作、带排除依据的研究空白、前瞻协议约束边界及 `/app/output/` 清单。**

---

## 异常处理原则

- **年份缺失 / 扫描件 PDF / 记录稀少**：在 `uncertainties` 显式列出缺失项并按实况标 `partial` 或 `insufficient_evidence`，绝不凭空补造发表年份或文献记录。
- **证据互相冲突**：并在 `conflicts[]` 保留双方精确位置与原话，归入 `unresolved_conflict` 研究空白，不强行选边。
