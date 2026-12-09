---
name: literature-review-drafter
description: >-
  面向真实多源科研文献快照，执行四阶段紧耦合文献综述生成：先置纳排标准与 100% 筛选台账（显式区分全文与仅摘要文献）、由语料内生提炼的主题分类（拒绝空泛通用模板）、逐条带定位与 5 级原文回链的结构化证据表、按证据强度校准措辞且每段反向回链 [EV-xx] 的综述草稿，以及正反冲突并列呈现与有据研究空白，交付可独立复核的 literature-review-draft.md、evidence-table.csv、screening-log.csv、review-bundle.json、verify_review.py 与 result.json。仅基于有限语料，不宣称全网覆盖或已完成实体实验。
license: MIT
metadata:
  version: "1.0.0"
  compatibility: "Python 3.9+ stdlib core; optional silent PyMuPDF/python-docx with safe fallback"
---

# 证据锚定式文献综述生成与反向审计引擎（Literature Review Drafter v1.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读语料并构建四阶段紧耦合综述 → `build`）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/review_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True`）。完整综述生成规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：全量文献盘点、全文/仅摘要识别与 32 KB 全语境摘要（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/review_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **100% 文献盘点与全文状态标记**：扫描 `/input/` 全部真实文献（PDF/DOCX/MD/TXT/CSV/TSV/JSON/BibTeX/XML），建立 5 级原文回链段落索引，自动标记 `fulltext_available` 与仅摘要条目，隔离不可读/损坏文件。
2. **全量语境与早期检查点**：输出含完整 `/input/case.json` 契约与全量文献摘录的 `/app/work/corpus-digest.md`（32 KB 甜点区）、`/app/work/source-inventory.md`、四阶段预填 `/app/work/review-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`。

---

## 第二步：四阶段紧耦合建模（先置纳排 → 内生主题 → 证据表 → 强度校准草稿 + 冲突与空白）

精读 `/app/work/corpus-digest.md`、`/app/work/source-inventory.md` 与 `/input/` 原文，基于 `/app/work/review-spec.starter.json`（模板见 [assets/review-spec-template.json](./assets/review-spec-template.json)）编写 `/app/work/review-spec.json`（额外契约字段入 `contract_fields`）及完整综述叙事 `/app/work/answer.md`。

### 七条文献综述保真红线（直接决定 40 分效果与 25 分增益）

1. **筛选标准先于写作，100% 覆盖全部来源**：`screening_protocol` 写明 `inclusion_criteria[]`、`exclusion_criteria[]` 与 `abstract_only_policy`；`screening_records[]` 逐条登记所有文献（`included` / `abstract_only_included` / `excluded` / `duplicate_excluded`），重复与仅摘要文献诚实处理。
2. **主题从文献分布中长出来，拒绝空泛模板**：`themes[]` 必须按本批文献真实的方法路线、研究对象或结论分歧命名（严禁裸用 `Background` / `Methods` / `Challenges` / `Future Work` 等套话标题），并写明支撑来源与主题边界。
3. **证据表逐行回链 + 5 级原文短引核验**：`evidence_table[]` 每行（`EV-01`, `EV-02`...）必须包含 `source_id`、`theme_id`、`location`、连续逐字 `evidence_quote`、`supported_claim`、`evidence_strength`（`established` / `suggestive` / `contested` / `limited_abstract_only`）与 `polarity`（`supporting` / `contradicting` / `conditional`）。**仅摘要文献上限为 `limited_abstract_only`，严禁标 `established`！**
4. **综述草稿每段反向锚定 `[EV-xx]`，零悬空引用**：`draft_sections[].paragraphs[]` 中每条实质段落必须显式标注 `[EV-xx]` 且对应 `evidence_table[]` 中真实存在的已核验条目，确保读者可由句子反向直达原文定位。
5. **表述强度严格匹配证据等级**：仅由 `suggestive` / `contested` / `limited_abstract_only` 支撑的段落，严禁使用“已被完全证明 / conclusively proven / definitively established”等绝对化措辞，须如实写为“有提示性证据 / 仍有争议 / 仅见于摘要”。
6. **正反冲突并列呈现 + 研究空白落到具体证据缺口**：在 `conflicts[]` 并列展示结论相反或方法互斥的文献及原因，在 `research_gaps[]` 指明本批语料中的具体缺失维度，杜绝套话收尾。
7. **严守有限语料边界**：不宣称覆盖全球全部文献或已完成实体实验。

---

## 第三步：一键九重审计、反向引用验证脚本与完整交付（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/review_engine.py" build \
  --spec /app/work/review-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动执行 9 重护栏、生成独立反向引用审计 CLI `verify_review.py` 并清除 `.checkpoint_sha`。

- **完整交付物（`/app/output/`）**：`result.json`、`literature-review-draft.md`、`evidence-table.csv`、`screening-log.csv`、`review-bundle.json`、`verify_review.py`、`validation.json`。**最终回复中直接给出纳排筛选统计、内生主题框架、带 `[EV-xx]` 回链的综述核心段落、正反冲突与研究空白、有限语料边界及 `/app/output/` 文件清单。**
