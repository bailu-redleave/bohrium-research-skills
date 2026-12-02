# Evidence-Grounded Methods & Experiments Writer (`methods-experiment-writer`)

> Challenge: 写作09｜方法与实验章节写作 (`product-arena-05-64faa4a2`) | Version: `2.0.0` | License: MIT

## 1. 解决的核心问题（写得全 · 写得准 · 做得着 · 说得住）

本 Skill 面向科研论文、技术报告与实验记录的**方法与实验章节写作、补写、改写与核验**，围绕四大核心要求工作：

1. **写得全：** 覆盖方法步骤、实验设置、参数与来源、数据集与划分、对照实验、可复现性与限制条件六大要素（按研究类型适配，不强套模板）。
2. **写得准：** 从代码默认值、静态配置、CLI 启动脚本、运行日志与数据清单中抽取有效条件，核对数值、科学计数法、千分位小数、复合单位与比较符号方向，杜绝为段落顺畅而编造数值。
3. **做得着：** 给出可执行的步骤序列（输入 -> 操作 -> 输出 -> 判断/终止条件）、入口命令、环境依赖、随机种子、重复次数与划分算术核对。
4. **说得住：** 对材料缺失、未报告项、空文件/编码/截断异常与来源冲突显式标注 `[作者确认：…]` / `[Author confirmation: …]`，并将限制条件落到具体的失效场景与适用边界。

## 2. 系统架构与方法创新（抽取 -> 对齐 -> 同步 -> 核验闭环）

- **`scripts/evidence_audit.py init` / `extract`：**
  - **多源结构化预扫描：** 自动解析 JSON（含 JSON Pointer）、YAML、TOML/INI/CFG、Python AST（`argparse` 默认值、`manual_seed`、顶层函数/类）、Shell/PowerShell 启动脚本（`--key value` 与 Hydra 覆盖）、训练/实验日志（含 > 2 MiB 大日志的头尾双窗口扫描）、环境清单（`requirements.txt` / `environment.yml` / `Dockerfile`）、数据集文件（CSV/TSV/JSONL 行数统计与 `train+val+test` 算术校验）、DOCX 段落与 PDF 页摘要（静默兼容 PyMuPDF / `pypdf` / `pdfplumber` / `pdftotext`）。
  - **覆盖链与冲突识别：** 按 `code_default < static_config < cli_override < runtime_log` 自动梳理参数优先级，生成 `/app/work/source_digest.json` 与 `/app/work/extraction_brief.md`，同时早保存非覆盖式 `result.json`（闭合约自动分流至 `run_metadata.json`）。
- **`scripts/evidence_audit.py sync` / `audit --sync`：**
  - **单一事实源（SSOT）自动同步：** 从 `evidence_ledger.json` 确定性生成 `parameter_table.csv`、`evidence_map.md` 与 `author_queries.md`，消除台账与侧文件的手工抄录误差。
- **`scripts/evidence_audit.py audit`：**
  - **多维保真与合同审计：** 支持 `--harness-contract`、JSON Pointer 存在性校验（`source_pointer_not_found`）、行级引文定位核验、正文与 `.docx` 段落/表格的千分位及 LaTeX 科学计数法（`$3 \times 10^{-4}$`）归一化、复合单位检查（`mg/mL`, `μg/mL`, `GB` 等）、比较符方向检查（`quantity_bound_mismatch`）、行级作用域检查（`number_scope_mismatch`）、未披露冲突警告（`conflict_undisclosed_in_prose`）与结构标签降噪。

## 3. 依赖与安装

- **运行环境：** Python 3.8+，仅使用标准库，零第三方强制依赖，全程离线运行。
- **可选 PDF 加速：** 安装 `pymupdf`、`pypdf`、`pdfplumber` 或 Poppler `pdftotext` 可增强 `source_digest.json` 的 PDF 页摘要抽取。
- **安装方式：** 将本目录完整放入 Agent 的 Skill 目录（Bohrium 平台默认 `/skills/weekly-skill`）。所有脚本路径均应相对于 `SKILL.md` 所在目录解析。

## 4. 完整调用流程与命令接口

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"

# 1. 初始化并生成多源预扫描摘要（extraction_brief.md + source_digest.json）
python3 "$SKILL_DIR/scripts/evidence_audit.py" init \
  --case /input/case.json \
  --input-root /input \
  --work-dir /app/work \
  --output-dir /app/output

# (可选) 若输入文件更新，单独刷新预扫描结果
python3 "$SKILL_DIR/scripts/evidence_audit.py" extract \
  --input-root /input \
  --work-dir /app/work

# 2. 阅读 /app/work/extraction_brief.md 与原始材料，构建 evidence_ledger.json、
#    填写 coverage_matrix.md，撰写主成稿并更新 result.json。

# 3. 从账本同步侧文件并执行全量审计
python3 "$SKILL_DIR/scripts/evidence_audit.py" audit --sync --harness-contract \
  --case /input/case.json \
  --input-root /input \
  --output-dir /app/output \
  --chapter /app/output/<actual-main-artifact> \
  --report /app/output/audit_report.json
```

也可单独运行侧文件同步（支持 `--sync-result-provenance` 在不破坏闭合约的前提下回填 `sources`/`uncertainty`）：

```bash
python3 "$SKILL_DIR/scripts/evidence_audit.py" sync \
  --output-dir /app/output \
  --case /input/case.json \
  --sync-result-provenance
```

## 5. 输入输出与异常处理规范

- **输入：** `case.json`（可选；本地无合同时 `init` 自动生成 `local-case` 骨架）、`task.md` 及科研附件目录（`--input-root`）。
- **主输出：** 按任务要求生成的可编辑稿件（`.md` / `.tex` / `.docx` 等；Office 交付需附真实渲染的 PDF/PNG 预览或明确说明缺失渲染器）。
- **结构化交付与追溯侧文件：** `result.json`（保留 `case_id` 与全部 `output_contract` 字段）、`run_metadata.json`（闭合约时存放补充溯源字段）、`evidence_ledger.json`、`coverage_matrix.md`、`parameter_table.csv`、`evidence_map.md`、`author_queries.md`、`change_records.json`（改稿场景）、`audit_report.json`。
- **异常分类处置：**
  - `not_reported` / `missing_material` -> 写入 `missing` 账本项与 `author_queries.md`，正文加 `[作者确认：…]`。
  - `conflict` -> 保留双方来源与定位，标明对结论/复现的影响；正文未披露将触发 `conflict_undisclosed_in_prose`。
  - `unreadable` / `empty_file` / `truncated_head_tail_scan` -> 记录于 `source_digest.json["file_exceptions"]` 与 `extraction_brief.md`。
  - `not_applicable` -> 仅在 `coverage_matrix.md` 与账本中附研究特定理由后标记。

## 6. 适用边界与限制

- **适用场景：** 从代码/配置/日志/数据说明/论文草稿重构或补写方法与实验章节、核对正文参数与来源、整理可复现步骤与局限性。
- **不适用场景（Closest Non-Trigger）：** 仅做纯语法/语态润色且不涉及任何事实或来源核对；独立文献综述；实际运行新的科学实验。
- **审计边界：** 机械审计能够核对合同完整性、JSON Pointer、精确引文、数值/单位/比较符一致性和覆盖行状态，但**不能替代人工对科学合理性、无文本层扫描版 PDF 或真实实验执行情况的复核**。

## 7. 配套资源与离线自检

- `assets/evidence_ledger.schema.json`：证据账本 JSON Schema
- `assets/coverage_matrix.md`：六类覆盖要素矩阵模板
- `assets/parameter_table.csv`：参数表模板
- `assets/author_queries_template.md`：作者确认与冲突追问清单模板
- `assets/reproducibility_checklist.md`：按研究类型分流的可复现性自检清单
- `references/evidence-rules.md` / `task-quality-gates.md` / `minimal-example.md` / `failure-modes-and-playbook.md`

运行离线全量回归测试（合成夹具，零网络调用，不产生 `.pyc`）：

```bash
python3 -B -m unittest discover -s tests -v
```
