---
name: citation-integrity
description: >-
  面向真实学术稿件与多源文献库的零依赖参考文献与引用管理引擎（挂得对 · 编得顺 · 收得净 · 对得上）：全景审计正文/表注/脚注/DOCX 与 BibTeX/RIS/EndNote/CNKI/NBIB/CSL-JSON，支持零转义 === 决策块协议（apply-decisions：分句级 after 插引、删改、逐条 judge 核验并同步产出内联修订痕迹稿/changes.json/citation_map.json，强拦截 metadata_only 冒充 supported），保守团簇去重（无传递桥接、双语/预印本判据）、GB/T 7714-2015 / APA 7（20/21+ 作者与冠词忽略 a/b 排序）/ IEEE / Vancouver 转换与原子双向重编号（含非连续区间重拆与原生 XML 保样式 DOCX），以及 assemble --answers 一键装配严格合规 result.json。不用于无引文要求的普通润色或综述。
license: MIT
metadata:
  version: "4.0.0"
  compatibility: "Python 3.9+ stdlib only (optional PyMuPDF/pypdf/pdftotext for PDF)"
---

# Citation Integrity v4.0：挂得对 · 编得顺 · 收得净 · 对得上

> **预算护栏（64 请求 / 900 秒 / 16,384 tokens）**：以实际稿件、文献库、原始论文与任务约束为唯一依据，绝不编造元数据或擅改作者结论。统一调用 `python3 "$SKILL_DIR/scripts/citation_manager.py"`（零外部依赖，禁用字节码）。

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
```

判定细则、体例矩阵与交付门禁见 [references/methods.md](references/methods.md)、[references/style-guide-matrix.md](references/style-guide-matrix.md) 与 [references/task-quality-gates.md](references/task-quality-gates.md)。

---

## 第一步：读契约 + 一次性全景审计与原文证据召回

读 `/input/case.json`、`/input/task.md`（锁定动作子集、目标体例与 `output_contract`），复制原件至 `/app/work`，运行 `audit` 与（有本地原文或需核验 DOI 时）`evidence`：

```bash
python3 "$SKILL_DIR/scripts/citation_manager.py" audit \
  --manuscript /app/work/manuscript.md --library /app/work/refs.bib \
  --output /app/work/audit_before.json --force
python3 "$SKILL_DIR/scripts/citation_manager.py" evidence \
  --manuscript /app/work/manuscript.md --library /app/work/refs.bib \
  --sources /input/papers --output /app/work/evidence_brief.json --force
```

- `--library` 可重复，自动识别 BibTeX（含 `@string`/`#`）、RIS、EndNote、CNKI、NBIB、CSL-JSON、CSV/TSV 及稿件自带文末列表；`--manuscript` 支持 MD/TXT/HTML/LaTeX/DOCX（自动识别 `[1]`、`<sup>[1]</sup>`、`\parencites`、`[@key]` 与著者—出版年）。
- 仅在任务要求且网络可达时对 `evidence` 加 `--online`（Crossref/arXiv/OpenAlex 三通道，离线优雅降级为 `unresolved`）；离线自动交叉核验本地原文首页年份/DOI/第一作者（`local_mismatch`）与数值差异。
- **论断核验硬规则**：`claim_support`（`supported|partially_supported|unsupported|indeterminate|not_applicable`）配 `evidence_level`（`fulltext|provided_material|abstract|metadata_only|not_checked`）——**仅凭题名/元数据或未读原文绝不得标 `supported`**（引擎在 `apply-decisions` 与终审 `audit` 双重硬拦截）。

---

## 第二步：可解释去重 + 零转义 `===` 决策块精准改稿与逐条裁定

1. **保守去重（收得净）**：`automatic_clusters` 仅含团簇两两无冲突同 DOI/arXiv/PMID 或同题同年同首作者（杜绝传递桥接）；中英双语（`--prefer-lang zh|en`）与预印本/正式版核实后通过 `--merge dup=kept` 合并，会议版 vs 期刊版默认保持独立，字段冲突保留至 `conflicts`/`uncertainties`：
   ```bash
   python3 "$SKILL_DIR/scripts/citation_manager.py" dedup \
     --library /app/work/refs.bib --merge r0005=r0002 --prefer-lang zh \
     --output-library /app/output/references_clean.bib --format bibtex \
     --report /app/output/dedup_report.json --force
   ```
2. **零转义 `===` 决策块（挂得对 + 对得上）**：将分句级插引（`=== cite`，用 `after:` 精准落于所支持分句而非段末堆引）、删错引（`=== uncite`）、换错引（`=== replace`）与逐条论断裁定（`=== judge`）写入 `/app/work/decisions.txt`，一键生成改后稿、内联修订痕迹稿、`changes.json` 与 `citation_map.json`：
   ```bash
   python3 "$SKILL_DIR/scripts/citation_manager.py" apply-decisions \
     --manuscript /app/work/manuscript.md --decisions /app/work/decisions.txt \
     --output /app/work/manuscript_edited.md --tracked-diff /app/output/manuscript_tracked.md \
     --changes /app/output/changes.json --citation-map /app/output/citation_map.json --force
   ```
   找不到确切来源的句子绝不用主题相近文献凑数，诚实写入 `uncertainties`。

---

## 第三步：格式转换、原子双向重编号、终审与一键装配交付

按任务需要运行 `format-refs` / `convert-style`（支持 `gbt7714`、`gbt7714-ay`、`apa7` [20/21+ 作者与忽略起始冠词 `a/an/the` 的 `a/b` 排序]、`ieee`、`vancouver`、`bibtex`/`ris`/`csl-json`，绝不编造缺失字段）与 `renumber`（原子同步正文/表注/脚注/文末列表、非连续区间自动重拆如 `[2-3,5]`、原生 XML 保样式 DOCX 加 `--bare-superscript`、TeX 键合并用 `--key-merge`）：

```bash
python3 "$SKILL_DIR/scripts/citation_manager.py" renumber \
  --manuscript /app/work/manuscript_edited.md --output /app/output/manuscript.md \
  --mapping /app/output/number_map.json --uncited error --force
python3 "$SKILL_DIR/scripts/citation_manager.py" audit \
  --manuscript /app/output/manuscript.md --library /app/output/references_clean.bib \
  --citation-map /app/output/citation_map.json --output /app/output/audit_final.json --force
python3 "$SKILL_DIR/scripts/citation_manager.py" assemble \
  --case /input/case.json --output-root /app/output \
  --manuscript /app/output/manuscript.md --library /app/output/references_clean.bib \
  --citation-map /app/output/citation_map.json --changes /app/output/changes.json \
  --dedup-report /app/output/dedup_report.json --answers /app/work/answers.txt \
  --report /app/output/contract_check.json --force
```

`assemble` 自动填充 `case_id`、`status`（映射原枚举）、`sources`/`citation_map`/`changes`/`dedup_report`/`artifacts` 并合并零转义 `--answers`，立即执行 `contract-check --harness-contract` 并报告任何 `unfilled_fields`。

---

## 异常处理与示例

- **三类异常分开标注**：材料缺失（缺全文/字段）、无法判断/冲突（DOI 异题、预印本与正式版差异）、工具限制（离线未联网、扫描件需 OCR、DOCX 含动态 Zotero/EndNote 域阻断以免损坏域代码）。
- **合成演示与回归**：`examples/` 提供合成双语演练样例（非正式案例）；运行 `python3 -B -m unittest discover -s tests -v` 全量回归验证。
