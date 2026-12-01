# CHANGELOG

## v6 (npe 2.1.0) — 2026-12-01
融合升级（以 v5 `npe.py` Draft→Build 引擎为底座，修复关键缺陷并融合双层防伪与本体增强）：
- **修复 PDF 提取缺陷**：修复无 `pdftotext` 时 `--layout` 崩溃及死代码未定义 `err` Bug；支持 PyMuPDF `--layout`（`sort=True`）、加密 PDF 检测、静默优先 `pymupdf` 避免弃用告警，以及 `pdf_info` 的 PyMuPDF 元数据回退；含表 PDF 默认自动生成 `<sid>L` 列对齐变体（`--no-layout` 可关）。
- **增强扫描/乱码页与多格式输入**：新增逐页乱码字体检测（`R02_garbled_pages`）、`--render-suspect` / `--render-pages` PNG 渲染、`.csv`/`.tsv`/`.docx`（纯标准库 XML）输入支持，以及 `case.json` 内嵌**中文**长文本自动识别。
- **全面双语（中英文）与高危 QC 补齐**：将 `Q06/Q08/Q09/Q10/Q11` 与数字词扩展至中文科研文本；将 `Q14_calc` 从 `eval()` 升级为安全 AST 算术求值（阻断 `9**9**9` 拒绝服务）；新增 `Q02_negated_predicate`、`Q03_unresolved_anaphora`（裸代词主体）、`Q10_nonsignificance_as_equivalence`（非显著≠等效）、`R05_directional_conflict`（极性/反义谓词方向冲突）及表单元格数字合并防伪守卫。
- **强化合同与防伪核验**：`build` 与 `check` 均新增 `--harness-contract`（完整保留声明顶层字段与精确 `case_id` 类型/值）与 `--verification-targets`（`Q15` 核验目标全覆盖与原句防篡改）；`validate()` 修复 Python `bool==int` 缺陷并补全 JSON Schema 关键字（`allOf`/`not`/`uniqueItems`/`multipleOf`/数值上下界/重复键/NaN 拦截）；`check` 升级为直接复核 `result.json` 自身引文、拦截残留检查点、核验磁盘原件 SHA-256 及可选 `--reextract` 原件重提防伪；支持四图 `nanopublications[]` 嵌套对象自动合同映射。
- **W3C 本体与导出增强**：修正 `relations.json` 中 `interacts_with`（`RO_0002434`）与 `binds_to`（`RO_0002436`）映射，补齐 `RO_0002410`/`RO_0002211`/`SIO_000300`/`SIO_001403` 与 `ECO_0000302`/`ECO_0000305`；TriG 与 JSON-LD 新增 `oa:TextQuoteSelector`、`eco:`、`cito:`、`skos:closeMatch` 及 TriG 语法自检；同步导出 `claims.csv` 与 `audit-report.md`。

## v5 (npe 2.0.0) — 2026-12-01
重新设计（相对 #127505，73 分版本）：
- 单一 CLI `scripts/npe.py`（index / find / build / check），Agent 写语义 draft，脚本做确定性定位、QC、置信度、状态、导出与合同映射。
- 新增真实 arXiv 论文基准（arXiv:1809.06532、arXiv:1706.03762）与 20 条真实断言示例、12 题题集及最小调用示例。

## v4 (#127505, 73.00) 及更早
引文逐页精确匹配、原件哈希、数值边界检查、PyMuPDF 备用提取、早期 checkpoint。
