---
name: deep-research-synthesizer
description: >-
  面向复杂多步科研问题执行可独立复核的深度研究与多源文献证据综合：把原问题拆解为带无环依赖关系（DAG）的可独立检索子问题树，制定含顺序/并行阶段、去重与停止条件的检索规划，记录可复跑的多步工具调用日志，输出逐句回链至原文段落与逐字短引的证据综合矩阵，对相互冲突的研究结论双锚并列并剖析分歧成因，给出带检索边界与排除证据的研究空白，严格拦截“全球穷尽/全球首次/已完成实验”越界声明并交付 result.json。不适用于单篇全文翻译、语言润色或无文献依据的自由问答。
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib core; optional silent PyMuPDF/python-docx with safe fallback"
---

# 深度研究与文献证据综合引擎（Deep Research Synthesizer v2.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 拆解规划与证据综合建模 → `build`）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/synthesis_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True`）。完整拆解与综合规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：一键盘点多源真实文献并建立段落级索引（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/synthesis_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **全文段落建索引**：递归扫描 `/input/` 真实科研材料（CSV/TSV/JSON/BibTeX/MD/TXT/XML/DOCX/PDF），记录 SHA-256 与带稳定 `paragraph_id`、`section`、`page` 的全文段落至 `/app/work/material-index.json`（扫描件 PDF 无文本层自动显式告警）。
2. **全量语境摘要与早期检查点**：输出完整任务契约与多源正文的 `/app/work/corpus-digest.md`、`/app/work/case-brief.md`、六要素预填模板 `/app/work/synthesis-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`。

---

## 第二步：六要素深度研究建模（问题拆解 → 检索规划 → 步骤日志 → 证据综合 → 冲突 → 空白）

精读 `/app/work/corpus-digest.md`、`/app/work/case-brief.md` 与 `/input/` 全部实际文献（严格以实际文件与具体研究问题为事实依据），基于 `/app/work/synthesis-spec.starter.json`（样例见 [assets/synthesis-spec-template.json](./assets/synthesis-spec-template.json)）编写 `/app/work/synthesis-spec.json`（额外契约字段入 `contract_fields`）及直答全部子问题与协议约束的 `/app/work/answer.md`。

### 六条深度研究综合保真红线（直接决定 40 分实际效果与 25 分增益）

1. **无环依赖的子问题拆解树（DAG）**：在 `sub_questions[]` 拆出覆盖研究对象、机制/方法、比较关系、时间范围与证据要求的原子子问题，并在 `depends_on[]` 显式声明前置依赖（引擎自动做 Kahn 拓扑无环校验），**绝不止于改写原句关键词**。
2. **带去重与停止条件的检索规划**：在 `search_protocol` 明确前置顺序阶段与可并行阶段、纳排规则、跨子问题去重规则（`dedup_rule`）及停止条件（`stopping_rule`）。
3. **可复跑的多步执行留痕**：在 `step_trace[]` 记录每步对应子问题、工具/动作、输入、输出、状态与重试/降级策略，确保每条结论的产生路径可追溯复跑。
4. **100% 子问题覆盖与 5 级原话回链**：`synthesis_conclusions[]` 必须覆盖全部 `sub_questions[]`，每条结论标注规范证据强度（`high` / `moderate` / `low` / `insufficient`）并附真实 `source_id`、`location`、`paragraph_id` 与原文逐字 `quote`。
5. **冲突证据必须双锚并列且剖析分歧原因**：遇到相反研究结论时，严禁私自择优或用“尚存争议”一笔带过，必须在 `conflicts[]` 并列 `side_a` 与 `side_b` 的位置与原话，并说明方法学/样本/条件分歧成因（`divergence_reason`）。
6. **有边界的研究空白与严禁越界声明**：`research_gaps[]` 每项须附 `exclusion_or_scope_evidence`；严格限定在当前多源语料边界内，**绝不宣称全球穷尽、全球首次或已完成实验**。

---

## 第三步：一键执行 10 项确定性审计与多表交付（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/synthesis_engine.py" build \
  --spec /app/work/synthesis-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动校验 DAG 无环、检索规划完备、步骤日志、100% 子问题覆盖、5 级原话对齐、证据强度、冲突双锚、空白排除证据、全球穷尽越界拦截及严格 `output_contract` 并清除 `.checkpoint_sha`。

- **完整交付物（`/app/output/`）**：`result.json`、`synthesis-report.md`、`evidence-matrix.csv`、`subquestions-dag.csv`、`step-trace.csv`、`validation.json`。**最终回复中直接给出子问题 DAG 拆解、前瞻检索规划、逐条带定位证据综合结论、双锚冲突分析、有界研究空白及 `/app/output/` 文件清单。**

---

## 异常处理原则

- **检索为空 / 某子问题无直接证据 / PDF 无文本层**：对应结论诚实标 `evidence_strength: "insufficient"`，在 `step_trace` 记录失败/降级动作，在 `uncertainties` 标明人工接管位置，绝不补造文献或引文。
