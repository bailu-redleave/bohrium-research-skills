---
name: systematic-literature-review
description: >-
  围绕固定科研问题与多源文献材料执行可复核的系统性文献综述闭环：研究问题结构化拆解（PICO/SPIDER/PCC）、可执行布尔检索式语法校验与本地语料干跑召回验证、条款化与版本化纳排标准（IC/EC 优先级与变更留痕）、题录与全文两轮筛选及 PRISMA 2020 计数守恒重算、双人筛选分歧与 Cohen kappa 一致性核算、分维度质量/偏倚评价及敏感性权重说明、5 级原文短引回链与单位/主语漂移拦截、冲突证据矩阵与有界研究空白报告。不适用于单篇全文精读翻译、论文语言润色或替代在线联网文献数据库抓取。
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib core; optional PyMuPDF for PDF text extraction with safe fallback"
---

# 系统性文献综述与 PRISMA 可复核引擎（Systematic Literature Review v2.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 语义筛选与建模 → `build`）**，控制在 **8–14 步**内完成交付；stdout 仅输出 25–40 行摘要，完整内容读 `/app/work/`。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/review_engine.py` 仅依赖 Python 3.9+ 标准库（纯离线、首行 `sys.dont_write_bytecode = True` 兼容只读 `/skills/weekly-skill`）；PDF 自动静默调用可选 `pymupdf`，DOCX/BibTeX/RIS/JATS XML/CSV/TSV/JSON/MD 全部零依赖原生解析。详细口径与量表选择见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：一键索引、自动去重与早期检查点（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/review_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

非默认路径材料可重复传 `--material /input/<file>`。该命令自动完成：
1. **实际文件与多格式语料解析**：扫描 `/input/`（最深 4 层）所有文本、表格、Markdown 记录表/分节记录、BibTeX、RIS、JATS XML、DOCX 与 PDF，计算 SHA-256 并建立段落级索引 `material-index.json`（绝不凭过期领域标签猜测学科或补造记录）。
2. **精确与近似去重预检**：按规范化 DOI、PMID、arXiv ID、规范化标题及标题词集 Jaccard/序列相似度自动标记 `duplicate_of` 与重复原因。
3. **一次读全的语料摘要与精简脚手架**：自动区分本地已供全文与未获全文，输出 `/app/work/case-brief.md`、含全部记录完整标题/摘要/正文片段的 **`/app/work/corpus-digest.md`**（1 次读取掌握全语料，避免逐文件空耗步数）、紧凑 `/app/work/review-spec.starter.json`（支持 `decision`/`stage`/`clauses`/`reason` 简写）及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`（配 `.checkpoint_sha`）。

---

## 第二步：语义拆解、两轮筛选与证据建模

先通读 `/app/work/case-brief.md` 与 `/app/work/corpus-digest.md`（仅对需核对细节的全文再精准查阅原文件），基于 `/app/work/review-spec.starter.json`（样例见 [assets/review-spec-template.json](./assets/review-spec-template.json)）写出 `/app/work/review-spec.json` 与综述正文 `/app/work/answer.md`。

### 六条系统综述保真红线（直接决定 40 分实际效果与 25 分增益）

1. **按学科选对拆解框架与可执行布尔检索式**：临床/干预用 `PICO`，定性/混合用 `SPIDER`，范围综述用 `PCC`，工程/方法对比可加 `S`（Study/Benchmark）。每条 `search_strategy.queries[]` 必须写出**真实可解析的布尔式**（含 `AND`/`OR`/`NOT`、括号、短语 `"..."`、截词 `*`、字段限定如 `ti:`/`ab:`/`yr:`），注明数据库、时间范围、语言限制与每段意图；**严禁**伪造未执行的在线数据库总命中数（本地干跑命中须标明仅针对所给本地语料）。
2. **条款化与版本化纳排标准，禁止中途悄悄放宽**：每条 `IC*` / `EC*` 必须写明 `id`、`domain`、`priority`（数字越小越优先）与可判定规则。若筛选中确需调整条款，必须写入 `eligibility_criteria.amendments[]`（含原因、阶段与受影响 `record_id`）。**每条被排除记录必须绑定具体 `clause_ids` 与可读理由**，且纳入记录不得同时命中任何 `EC*`。
3. **严格两轮筛选与 PRISMA 2020 计数守恒**：保留题录/摘要（T/A）与全文（FT）两轮独立判定；本地无全文的记录在 FT 阶段诚实记为 `not_retrieved`（原因 `NO_FT`），不凭摘要冒充全文已审。双通道独立复核时填写 `ta_r1_decision` / `ta_r2_decision` 与 `ft_r1_decision` / `ft_r2_decision`，分歧项必填 `arbitration_note`。`build` 将重算守恒等式：`identified - dup - other = screened = ex_ta + sought`、`sought = not_retrieved + assessed_ft = not_retrieved + ex_ft + included`。
4. **分维度质量/偏倚评价（拒绝一句“质量较高”）**：为所有**纳入研究**选用适配量表（如 RoB-2 / ROBINS-I / NOS / JBI / 通用实证质量量表），逐维度给出标准等级（`low | some_concerns | moderate | high | critical | unclear | not_applicable`）、依据短引文与定位，并必填 `impact_on_synthesis`（说明低质量/高偏倚研究如何限制结论强度）。
5. **证据回链 + 冲突证据矩阵不抹平分歧**：`evidence_matrix[]` 与 `claims[]` 的每条关键事实均须附 `source_id`、`location`（精确 `paragraph_id` 或 `file`）与原文短引文，保持数字有效数字、单位与主语/分母一致。研究间结论相反或效应量/条件异质时，必须显式记入 `conflict_matrix[]`（列明 A/B 两方来源与方法学/样本解释），绝不强行折中。
6. **严守有界范围，不越界夸大**：明确区分“材料事实 / 合理推断 / 无法确定”，并在有限本地语料或前瞻方案场景中显式声明：**不主张全球文献完备性、不主张绝对原创性、不冒充已完成在线检索下载或未开展的实验**。

---

## 第三步：一键构建、PRISMA 重算与 9 项审计（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/review_engine.py" build \
  --spec /app/work/review-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，异常写入 `warnings` 与 `validation.json`；严格拦截可加 `--strict`）。自动执行：
- **布尔检索式语法校验 + 本地语料干跑召回率**：纯 Python 递归下降解析器（零 `eval()`），校验括号/引号/算符，并实测每条检索式对已纳入研究的本地召回率与漏检 ID。
- **PRISMA 2020 守恒重算 + Mermaid 流程图 + 双人 Cohen's $\kappa$**：核对 `prisma_reported` 与逐条重算结果，杜绝计数对不上。
- **9 项确定性审计**：语料覆盖率、条款可追溯与逻辑自洽、双人分歧仲裁、检索式语法与召回、质量评价完整性与空话拦截、5 级无损原文短引对齐（错位时提示 `suggested_paragraph_id`）、保数字换单位漂移拦截、有界范围越界声明检测、`output_contract` 严格校验并清除 `.checkpoint_sha`。
- **完整交付物（`/app/output/`）**：`result.json`、`systematic-review-report.md`、`prisma-flow.json`、`screening-log.csv`、`evidence-matrix.csv`、`quality-appraisal.csv`、`conflict-matrix.csv`、`validation.json`。

若 `validation.json` 出现 `warnings`（如 `missed_included_ids`、`suggested_paragraph_id`、PRISMA 计数差或单位漂移），修正 `review-spec.json` 后重跑 `build` 一次即可。**最终回复直接给出：问题拆解、可执行检索式、纳排标准、PRISMA 计数表、纳入证据与质量摘要、冲突证据、研究空白/有界声明及 `/app/output/` 清单。**

---

## 异常处理原则

- **零文献记录 / 纯前瞻方案案例**：设 `review_mode: "prospective_protocol"`，完整交付问题拆解、可执行检索式、版本化 IC/EC、拟用质量量表、数据提取模板与空 PRISMA 脚手架，绝不编造虚构文献；按任务要求如实标注 `answered`（方案完成）或 `partial`。
- **全文缺失 / 仅题录摘要 / 文件损坏**：仅题录案例中 `ft_decision: "not_retrieved"`（`NO_FT`），基于摘要提取时显式标注局限；损坏/空文件记入 `uncertainties.runtime_blocked` 并继续处理其余可读文件。
- **缺 PyMuPDF / 术语歧义 / 证据冲突**：纯标准库仍可完成除 PDF 外的全流程；术语多义写入 `concept_blocks` 同义词表与 `human_confirmation_needed`；相互矛盾的证据原样写入 `conflict_matrix`。
