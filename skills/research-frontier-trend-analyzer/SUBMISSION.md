# 作品说明（SUBMISSION）— `research-frontier-trend-analyzer` v3.0.0

## 一、好任务：解决什么真实科研问题，为什么值得做

科研方向前沿与趋势判断中，基础 Agent 常把检索靠前条目当“前沿”、把术语换皮当“新兴主题”、只按总被引挑“代表作”、把“未检索到”夸大为“全球研究空白”。本 Skill 将研究前沿分析收敛为“真实多源语料盘点 → 时间切片复算与日期口径说明 → 主题演化与术语归一 → 非纯被引多阶段代表作 → 带排除证据的有边界研究空白”五步确定性工作流。

## 二、好作品：核心流程、输入输出与适用条件

- **极简两步流程**（Python 3.9+ 纯标准库引擎）：
  1. `frontier_engine.py init`：解析 `/input/` 全部真实多源文献（CSV/TSV/JSON/BibTeX/MD/TXT/XML/DOCX/PDF），直接按真实记录计算年度分布、缺失年份数与发表口径（`published`/`online_first`/`preprint`），输出 `case-brief.md`、`frontier-spec.starter.json` 与早期 `partial` 检查点。
  2. `frontier_engine.py build`：执行 **10 项确定性审计**（四支柱完整性、时间切片占比与增速独立复算、日期口径校验、主题生命周期与术语漂移记录、非纯被引代表作覆盖校验、研究空白排除证据校验、**全球完备/全球首次/已完成实验越界声明拦截**、5 级原文短引对齐、冲突双锚校验、严格 `output_contract` 校验），交付 `result.json`、`frontier-trend-report.md`、`temporal-slices.csv`、`topic-evolution.csv`、`representative-works.csv`、`research-gaps.csv`、`evidence-matrix.csv` 与 `validation.json`。
- **适用边界**：面向固定多源文献集合的有边界前沿与趋势分析；严格不宣称全球穷尽或已完成实验。

## 三、好效果：本地合成对抗探针自检

> 说明：以下仅为本包自带合成探针（`benchmarks/run_ablation.py` 与 `tests/test_workflow.py`）的确定性自检，非平台正式测评分数。

在 5 组合成对抗探针中（时间切片占比错算、仅按总被引遴选代表作、研究空白缺排除依据、越界宣称“全球首次/穷尽全球文献”、原话未对齐），引擎实现 **100% 确定性拦截（5/5 PASS）**，并在严格 `additionalProperties=false` 契约下通过全量端到端单元测试。
