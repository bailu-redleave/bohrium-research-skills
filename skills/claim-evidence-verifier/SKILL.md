---
name: claim-evidence-verifier
description: >-
  针对真实科研文献与待核验论断（/input/claims-to-verify.json）完成端到端文献证据溯源与事实核验：将复杂复合论断拆解为事实/比较/因果/范围子判断，结合全文上下文定位精确到章节、段落、页码与原文短引的最小充分证据，严格执行四级支持度判定（supported / partially_supported / contradicted / insufficient_evidence），拦截把主题相关误判为支持、把无证据外推误判为实验反驳、比较方向/否定词/统计显著性/单位漂移及多源冲突漏报，交付可独立复核的证据卡片、核验报告与结构化 result.json。不适用于论文润色、开放式文献综述或无文献依据的自由问答。
license: MIT
metadata:
  version: "1.0.0"
  compatibility: "Python 3.9+ stdlib core; optional silent PyMuPDF/python-docx with safe fallback"
---

# 科研论断的文献证据核验引擎（Claim Evidence Verifier v1.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读原文与证据建模 → `build` → 修复警告）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/verify_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True` 兼容只读 `/skills/weekly-skill`；PDF/DOCX 解析静默导入可选库，无文本层扫描件自动显式告警）。完整四级判定定义与边界案例见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：一键盘点待核验论断与文献全文索引（1 条命令）

先并行读取 `/input/task.md`、`/input/case.json` 与 `/input/claims-to-verify.json`（若存在），再运行：

```bash
python3 "$SKILL_ROOT/scripts/verify_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **读取真实待核验论断**：优先解析 `/input/claims-to-verify.json`（兼容数组或 `{claims/items/questions}`），**严格将其视为待审计问题而非既定事实**，绝不盲信论断或领域标签。
2. **全文分段建索引与候选段落预检**：扫描 `/input/`（最深 4 层）Markdown/TXT/JSON/CSV/TSV/JATS XML/DOCX/PDF，切分带稳定 `paragraph_id`、`section`、`page` 的全文段落，输出 `/app/work/material-index.json`；为每条论断自动标记复合句、否定词、比较方向、统计显著性、因果词、范围词与数值，并按跨章节多样性预排 Top-5 候选证据段落至 `/app/work/case-brief.md`。
3. **预填草稿与早期检查点**：输出含全部原 `claim_id` 的 `/app/work/verify-spec.starter.json`、`/app/work/contract-summary.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`（配 `.checkpoint_sha`）。

---

## 第二步：全文语境核验与证据卡片建模

**务必阅读 `/app/work/case-brief.md` 及 `/input/` 原文献完整上下文（含摘要、结果、表格、图注、讨论与局限性，严禁只看候选片段或摘要断章取义）**，基于 `/app/work/verify-spec.starter.json`（格式见 [assets/verify-spec-template.json](./assets/verify-spec-template.json)）编写 `/app/work/verify-spec.json`。

### 六条文献核验红线（直接决定 40 分实际效果与 25 分增益）

1. **严格区分四级支持度（`verdict` 仅限以下 4 值）**：
   - `supported`：完整上下文明确蕴含论断全部要素（事实、数值/单位、比较方向、否定/显著性、适用条件），且无未化解来源冲突。
   - `partially_supported`：复合论断中仅部分子判断成立；或成立但范围/样本/条件明显窄于论断；或统计显著性/幅度弱于论断；或存在多源冲突需限定性结论。
   - `contradicted`：原文明确报告了**相反事实、相反比较方向、冲突数值或直接否定该效应的实证结果**。
   - `insufficient_evidence`：原文未提及、未检测、仅**主题相关**但未蕴含该论断、缺少对照/分母/条件，或仅依赖未核实的转引/扫描缺页。
2. **无证据外推 ≠ 实验反驳（核心防错）**：若原文从未测试某人群/物种/长期结局，或论断超出了论文范围（unsupported extrapolation），应判 `insufficient_evidence`（整体未测）或 `partially_supported`（部分支持+部分外推），**严禁误判为 `contradicted`**。
3. **复合论断必须拆得开、汇得准**：遇到包含多个独立命题（事实 `fact` / 比较 `comparison` / 因果 `causal` / 范围 `scope`）的论断，拆入 `sub_claims[]` 逐条定位核验；父级结论必须满足汇总逻辑（任一子项 `contradicted` 不可判 `supported`；支持与证据不足混合时判 `partially_supported`；全为 `insufficient_evidence` 则父级必为 `insufficient_evidence`）。
4. **完整保留比较符、否定词、显著性与条件**：核对原文是否写着 `not significant` / `p > 0.05` / `no difference` / 反向高低 / 不同单位量级（如 `mg/L` vs `µg/L`）或仅限体外/小鼠条件；**主题相关不等于蕴含支持**。
5. **多源冲突与引用核验双锚并列**：不同文献或摘要与正文/图表存在冲突时，必须在 `conflicting_sources[]` 同时记录 `source_a` 与 `source_b` 的**精确位置与逐字原话**，给出限定性结论（`partially_supported` 或 `contradicted`，绝不给裸 `supported`）；发现转引（secondary citation）时标记 `secondary_citation: true` 并在 `citation_check_note` 说明。
6. **逐句最小充分原话溯源**：所有 `quote` 必须是原文连续片段并填精确 `source_id`、`paragraph_id` 与 `location`（章节+页码/表格行），禁止改写拼接原话。

---

## 第三步：一键执行 10 项确定性审计与多格式交付（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/verify_engine.py" build \
  --spec /app/work/verify-spec.json \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。若发现任何 `[WARN]`（如原话未对齐、外推误判反驳、否定/方向反转、父子汇总矛盾、漏审论断），按提示修正 `/app/work/verify-spec.json` 并重跑 `build` 一次即可清零。

- **10 项确定性审计**：100% 论断覆盖（零遗漏零重复）、四级标签校验、复合子项汇总一致性、5 级无损原话对齐（未命中时给出 `suggested_paragraph_id`）、无证据外推误判 `contradicted` 拦截、否定/显著性/比较方向反转拦截、数值单位量级漂移拦截、多源冲突双位置原话校验、转引孤证拦截、`output_contract` 严格校验并清除 `.checkpoint_sha`。
- **完整交付物（`/app/output/`）**：`result.json`、`verification-report.md`（可扫读证据卡片）、`evidence-cards.csv`、`subclaims-audit.csv`、`conflicts-and-limits.md`、`validation.json`。

---

## 异常处理原则

- **非核验请求**：若任务不含待核验论断或属于纯写作/润色，说明适用边界并诚实回报。
- **扫描件 PDF / 原文缺失 / 定位失败**：在 `uncertainties.runtime_blocked` 或 `uncertainties.source_gap` 明确列出不可读文件与受影响 `claim_id`，对应论断诚实判 `insufficient_evidence`，**严禁补造原话或数据**。
- **单条论断部分有证据、部分缺失**：拆分为子判断分别给 `supported` 与 `insufficient_evidence`，父级定为 `partially_supported`，写清可人工接管核查的位置。
