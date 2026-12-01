# nanopublication-evidence（v6 / npe 2.1.0）

把科研论文拆成**可独立判真的原子断言**，每条绑定**最小原文证据与精确定位**（PDF 物理页、段号、行号、字符偏移、章节、图/表），记录**可追溯来源元数据**（标题、作者、年份、DOI/arXiv、版本、文件 sha256，逐字段注明依据），执行**可复现的双语质量检查与原件防伪核验**，并导出**机器可读结果**：合同对齐的 `result.json`、完整 `result.full.json`、`claims.jsonl`、`claims.csv`、`audit-report.md`，以及 W3C Nanopublication 的 **TriG / JSON-LD**（Head / assertion / provenance / pubinfo + `oa:TextQuoteSelector` / `eco:` / `cito:` / `skos:closeMatch`）。

核心设计：**Agent 只做语义判断，脚本做所有可确定的事**。Agent 写一份精简的 `draft.json`（断言、主体-谓词-对象、限定条件、引文）；`scripts/npe.py build` 负责在原文中定位每条引文、校验数字与单元格边界、安全 AST 重算 `calc`、补全定位与 ID、计算置信依据与运行状态、检测数值/方向冲突/重复/过宽/裸代词/情态/关系类型/主体混淆，并映射到任务的 `output_contract`（含四图 `nanopublications[]` 嵌套对象与 `--harness-contract`）。

## 安装

- Python 3.8+，仅标准库；无需 pip。
- PDF 提取：优先 Poppler `pdftotext`/`pdfinfo`，缺失时自动无缝回退 `PyMuPDF`（含 `--layout` 表格列对齐、`pdf_info` 元数据及 `--render-suspect` PNG 渲染）或 `pypdf`。
- 可选 OCR：`pdftoppm` + `tesseract`（`index --ocr`）。可选 `rdflib`（测试中用于解析 TriG）。
- 整个目录复制到 Skill 加载位置即可（平台常为 `/skills/weekly-skill`）。无网络依赖、无个人路径。

## 使用

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
NPE="python3 $SKILL_DIR/scripts/npe.py"
$NPE index --case /input/case.json --input /input --work /app/work [--render-suspect] [--ocr]
$NPE find "phrase to locate" --work /app/work
# 写 /app/work/draft.json（index 已生成骨架；见 assets/draft-template.json、SKILL.md）
$NPE build --harness-contract --case /input/case.json --work /app/work --out /app/output/result.json
$NPE check --harness-contract --reextract --case /input/case.json --result /app/output/result.json --work /app/work
```

本地无平台目录时：`--work ./npe_work`，`--out ./npe_work/result.json`（默认即如此）。完整示例：`examples/minimal-invocation/`。

## 输入 / 输出

| 输入 | 说明 |
|---|---|
| PDF / DOCX / TXT / MD / CSV / TSV / HTML / XML / TEX | `--input` 文件或目录（递归；跳过 task.md/README.md）；含表格 PDF 默认自动生成 `<sid>L` 列对齐变体 |
| case.json | 可选；`case_id`、任务说明、`output_contract`；其中内嵌的英文或中文长文本字段自动成为可追溯来源 |
| draft.json | Agent 的语义产出 |

| 输出 | 说明 |
|---|---|
| `result.json` | 按 output_contract 对齐（`--harness-contract` 保留全部声明字段与精确 `case_id`；支持扁平及四图对象合同） |
| `result.full.json`（work 目录） | 完整规范化结果：sources、claims（evidence 定位、qc、confidence、content_hash、np_uri、provenance）、not_reported、conflicts、uncertainties、run_status、qc_summary |
| `nanopubs.trig` / `nanopubs.jsonld` / `claims.jsonl` / `claims.csv` / `audit-report.md` | 多形态机器可读与人工复核导出（默认与 result.json 同目录，可用 `--export-dir` 隔离） |
| `qc_report.json`（work 目录） | 本次 build 的状态、计数、错误、最近句修复提示 |

字段定义：`references/field-dictionary.md`；规则：`references/extraction-rules.md`；QC 判据：`references/qc-rules.md`；受控词表：`references/relations.json`；RDF 映射：`references/nanopub-export.md`。

## 方法要点（与常见做法的区别）

1. **证据可机检**：引文在原文中做规范化精确匹配（NFKC、空白/引号/破折号统一、行末断词），拒绝改写、省略号拼接和切断数字/单词边界的伪匹配（`5.5 mg` ≠ `15.5 mg`）；跨页引文自动识别。
2. **数字闭环**：断言中的每个数字必须出现在自身证据中（支持 `10 803 231`、`10,803,231`、`fifteen`）；派生值必须给 `calc`，脚本重算。
3. **定位到行**：页（PDF 物理页）→ 段号 → 行号 → 字符偏移 → 章节标题 → 图/表标签（识别 `Fig. 1.`、`TABLE I`、`表 2`），表格可用 `-layout` 版本的行文本引证。
4. **来源逐字段有依据**：元数据嗅探只从文件本身取（PDF 信息、首页 DOI/arXiv 标记），区分论文 DOI 与数据/软件 DOI；Agent 确认后写入 `agent_basis`；缺失项进入 uncertainties，绝不凭记忆补。
5. **确定性 QC + 规则化置信度**：30+ 条规则（`qc-rules.md`）；置信度只取 high/medium/low，并附可复核的 `confidence_basis`，不编造概率。
6. **状态诚实**：success / partial / undeterminable / refused 由规则得出；未报告、无法判断、冲突分别成表；`manual_takeover` 列出需人工接管的位置。
7. **Nanopublication 语义安全**：否定/推测/带条件的断言不输出裸三元组，只输出带极性/情态/限定的 reified claim 节点；每条有稳定 `np_uri` 与内容哈希（去重、跨运行比对）。
8. **合同自适应**：JSON Schema / 字段列表 / 字段说明三种合同形态；同义字段自动映射、类型与枚举强制转换、`field_map` / `contract_overrides` 兜底，并做 Schema 校验。

## 自查与测试

```bash
python3 -B -m unittest discover -s tests -v     # 22 项离线测试（合成文本与合成 PDF；无 pdftotext 时 PDF 测试显示 skipped，不算通过）
bash benchmark/reproduce.sh                       # 需联网：真实论文自测与对照（结果见 benchmark/EVAL.md）
```

## 适用范围与限制

- 适用：英文/中文科研论文的断言抽取、断言核验、证据绑定、来源登记、nanopub 导出；问答/翻译/结构化中需要回到原文定位的部分。
- 不适用：无原文的知识问答、文献检索、需要图像理解才能读取的图内数值（只能标 indirect 并注明估读）。
- 启发式检查（复合断言、主体混淆、关系类型、情态）以 warning 提示，不能替代人工语义复核。
- 双栏 PDF 的阅读顺序依赖 pdftotext；表格单元格对齐需 `--layout` 并人工确认行列。
- 未签名的 nanopub 使用 `http://purl.org/nanopub/temp/` 临时命名空间；正式发布需用 nanopub 工具签名并生成 trusty URI。

## 维护

- 版本：npe 2.0.0（Skill v5），词表 2.0。变更记录见 `CHANGELOG.md`。
- 修改规则/词表/脚本后：跑单元测试 + `benchmark/reproduce.sh`，确认 `examples/` 与 `benchmark/` 输出仍为 0 error，再更新 CHANGELOG。
- 新增谓词：在 `references/relations.json` 增加 `{id, category, definition, iri, close_match, flags}`；`flags` 可用 `causal`、`associational`、`needs_comparator`、`value_required`、`needs_note`，QC 会自动启用相应检查。
- 许可证：MIT（`LICENSE.txt`）。示例中的论文文本引文仅用于说明，版权归原作者；PDF 未随包分发。
