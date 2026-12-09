# 作品说明（SUBMISSION）— `annotation-knowledge-vault` v2.0.0

## 一、好任务：解决什么真实科研问题，为什么值得做

科研阅读中的高亮、划线、页边批注、剪藏与手写标记离开原文件后常丢失页码、颜色语义与版本归属，笔记退化为无结构摘抄，知识关联仅靠关键词重合导致过度连接，且难以按主题/实体/来源精准检索。本 Skill 建立“批注提取—结构化笔记—有依据关联—多维可检索入库”的确定性沉淀闭环。

## 二、好作品：核心流程、输入输出与适用条件

- **极简两步流程**（Python 3.9+ 纯标准库核心，遇 PDF 静默启用 `PyMuPDF` 抽真实批注坐标与颜色）：
  1. `annot_engine.py init`：全量盘点 `/input/` 文件哈希、重复副本与异常文件，抽取 PDF/MD 原始批注并输出完整 `corpus-digest.md`（含 `case.json` 契约与全量正文）、`case-brief.md` 与早期 `partial` 检查点。
  2. `annot_engine.py build`：执行 **7 项确定性审计**（批注类型与坐标保留、5 级无损原话对齐、结构化笔记分类与批注回链校验、有依据知识关联与防过度连接拦截、不可读文件诚实隔离、多维索引 `vault-index.json` + 可运行 `search_vault.py` 生成、严格 `output_contract` + `contract_fields` 适配），交付全套 CSV/JSON/Markdown 与可执行检索入口。
- **适用边界**：面向本地多载体科研阅读材料与批注沉淀；严禁为损坏/无文本层文件编造批注或外部 Zotero 记录。

## 三、好效果：本地合成对抗探针与检索脚本验证

> 说明：以下仅为本包自带合成探针（`benchmarks/run_ablation.py` 与 `tests/test_workflow.py`）的确定性自检，非平台正式测评分数。

在 5 组合成对抗探针中（非法批注类型、笔记引用不存在批注 ID、知识关联缺明确依据、原话未对齐、过度连接预警），引擎实现 **100% 确定性拦截（5/5 PASS）**，且生成的 `search_vault.py` 通过多条件真实 CLI 检索测试。
