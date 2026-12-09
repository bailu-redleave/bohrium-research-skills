# 作品说明（SUBMISSION）— `versioned-kb-qa` v2.0.0

## 一、好任务：解决什么真实科研问题，为什么值得做

科研知识库中常混杂多版本草稿/正式版、重复副本、别名与不可读扫描件。基础 Agent 问答常出现“文字通顺但引文版本与段落错位”、忽略版本更新导致引用过期数值，或对知识库中确实缺失的内容硬编答案。本 Skill 建立带文件哈希、版本号、段落坐标与诚实拒答守卫的可复核知识库问答闭环。

## 二、好作品：核心流程、输入输出与适用条件

- **极简两步流程**（Python 3.9+ 纯标准库引擎）：
  1. `kb_qa_engine.py init`：盘点 `/input/` 全部真实文件（SHA-256、重复簇、近标题版本簇、不可读异常），按 `(source_id, version_tag, sha256_prefix, paragraph_id, page)` 建立段落索引，写出完整 `corpus-digest.md`（含 `case.json` 契约与全量文档正文）、候选检索排序 `case-brief.md` 与早期 `partial` 检查点。
  2. `kb_qa_engine.py build`：执行 **8 项确定性审计**（问题 100% 覆盖、规范四级状态、5 级无损原话对齐、版本号完备校验、无引文乱答与空缺口拒答守卫、跨版本冲突双锚并列、不可读文件诚实隔离、严格 `output_contract` + `contract_fields` 适配），交付 `result.json`、`kb-qa-report.md`、`citations-matrix.csv`、`file-version-inventory.csv`、`kb-index.json` 与 `validation.json`。
- **适用边界**：面向固定本地多版本科研资料库的带引用问答与证据回链；绝不编造未提供的外部 PDF、Zotero 或出版商记录。

## 三、好效果：本地合成对抗探针自检

> 说明：以下仅为本包自带合成探针（`benchmarks/run_ablation.py` 与 `tests/test_workflow.py`）的确定性自检，非平台正式测评分数。

在 5 组合成对抗探针中（无引文硬标 `answered`、拒答未写明缺失证据、跨版本冲突缺双边版本/原话、原话未对齐、漏答问题），引擎实现 **100% 确定性拦截（5/5 PASS）**，并在严格 `additionalProperties=false` 契约下通过全量单元测试。
