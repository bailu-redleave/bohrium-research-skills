# SUBMISSION — `cross-lingual-retriever` (`v1.0.0`)

## 好任务（Problem Worth Solving）

跨语言科研检索中，基础 Agent 往往直接整句机翻查询词导致学科术语错配与非英语原始文献漏检；更常见的是混淆“同一作品的不同语言/形态视图”（如葡萄牙语/英语原文、出版社全译本、仅英文摘要与完全重复件），将多份视图重复计为多篇独立研究，丢失 `source/DOI/version/body_language/attribution` 溯源，或对离线有限语料虚报“实时检索覆盖”“覆盖未见语种”“发现外部新研究”。

## 好作品（Architecture & Usage）

`cross-lingual-retriever` 提供零外部依赖 Python 3.9+ 跨语言文献检索与作品-视图归并引擎（`scripts/cross_lingual_engine.py`，含可选静默 PyMuPDF 及标准库 DOCX 解析）：

1. **`init`**：全量盘点 `/input/` 多语种语料，计算 SHA-256 并自动识别字节级完全重复件（`sha256_duplicate_of`），提取 DOI、正文语种线索（葡/英/中/日/德/双语）与版本角色提示（`original_body` / `publisher_full_translation` / `english_abstract_only` / `exact_duplicate`），生成 32 KB `corpus-digest.md`、`corpus-inventory.csv`、预填 `cross-lingual-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性门禁——受控术语表与回译核验（`terminology_glossary[]`）、双向逐语种查询式留痕（`multilingual_queries[]`）、100% 视图归档与 `source/DOI/version_role/body_language/original_language/attribution` 保真、基于 SHA-256 与 DOI 的严格作品级去重归并（严禁重复件或译本虚增独立研究数）、仅摘要视图与出版社译本认识论边界、误译与假阳性复核（`mistranslation_audit[]`）、5 级无损原文短引锚定、子句级否定感知防夸大门禁（拦截未否定的实时在线覆盖/未见语种/语料外新研究宣称）、不可读文件隔离及独立核验脚本 `verify_cross_lingual.py`。

## 好效果（Verification & Ablation Evidence）

通过端到端单元测试（`tests/test_workflow.py`，含 3 作品/6 视图合成语料与 `verify_cross_lingual.py` 独立核验）及 6 组确定性对抗消融探针（`benchmarks/run_ablation.py`：精确重复件虚增作品计数拦截、同 DOI 跨作品重复计数拦截、`english_abstract_only` 越界宣称全文拦截、缺失 DOI/归属溯源拦截、伪造原文短引拦截、未否定实时覆盖/未见语种/新研究过宣称拦截），所有本地演示语料均明确标为合成示例，不冒充平台评测分数。
