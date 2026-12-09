# 作品说明（SUBMISSION）— `semantic-file-retriever` v1.0.0

## 一、好任务：解决什么真实科研问题，为什么值得做

科研项目目录中常分散着实验方案、补充材料、仪器导出、改名副本与多版本修订稿。基础 Agent 往往只做文件名关键词搜索、只给整篇文件名不给章节与页码坐标、遇到不满足年份/版本/类型过滤条件的查询时暗中放宽条件凑结果，或把副本与旧版本当成独立证据。本 Skill 构建“六维文件盘点 → 跨文件语义/同义检索 → 章节与页码精确定位 → 硬过滤约束校验 → 可复跑检索脚本”闭环。

## 二、好作品：核心流程、输入输出与适用条件

- **极简两步流程**（Python 3.9+ 纯标准库引擎）：
  1. `search_engine.py init`：盘点 `/input/` 全部真实文件（类型、目录层级、八进制权限、SHA-256、完全重复簇、版本簇、不可读异常），按章节/物理页/印刷页线索/段落首句建立索引，输出 32 KB 全语境 `corpus-digest.md`（含精确 `case.json` 契约）、候选排序 `case-brief.md` 与早期 `partial` 检查点。
  2. `search_engine.py build`：执行 **8 项确定性审计**（问题 100% 覆盖、规范状态枚举、**硬过滤约束真实核验与禁止暗中放宽**、章节级定位完备、5 级无损原话对齐、空结果诚实守卫、异常隔离诚实性、严格 `output_contract` + `contract_fields` 适配），交付六维台账 `file-version-inventory.csv`、`retrieval-hits.csv`、`file-index.json`、`operations-log.json`、可独立运行的 `search_files.py` 与 `result.json`。
- **适用边界**：面向本地多目录多版本科研文件库检索与章节定位；绝不编造未提供的外部 PDF 或记录。

## 三、好效果：本地合成对抗探针与检索 CLI 验证

> 说明：以下仅为本包自带合成探针（`benchmarks/run_ablation.py` 与 `tests/test_workflow.py`）的确定性自检，非平台正式测评分数。

在 5 组合成对抗探针中（命中违背 `year=2024` 硬过滤、暗中放宽过滤开关、缺少章节级定位、原话未对齐、空结果未写明约束失败原因），引擎实现 **100% 确定性拦截（5/5 PASS）**，且生成的 `search_files.py` 通过硬过滤实时 CLI 检索测试。
