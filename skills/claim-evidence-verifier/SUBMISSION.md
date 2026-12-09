# 作品说明（SUBMISSION）— `claim-evidence-verifier` v1.0.0

## 一、好任务：解决什么真实科研问题，为什么值得做

科研阅读、同行评审与论文引用核查中，最隐蔽且高频的错误并非“完全找不到论文”，而是四类结构性误判：
1. **把“主题相关”当成“文献支持”**：段落提到同一基因、材料或方法，但未真正蕴含论断中的比较方向、统计显著性或适用条件。
2. **复合论断笼统给单一结论**：一句话同时包含事实、比较、因果与范围外推（如“体外降低过电位 45 mV 且保证 100 小时临床级稳定性”），基础 Agent 容易直接判 `supported` 或笼统判 `contradicted`。
3. **混淆“无证据外推”与“实验反驳”**：原文从未测试某人群或更长周期时，基础 Agent 常误判为 `contradicted`，而科学核验要求严格归入 `insufficient_evidence` 或 `partially_supported`。
4. **忽略否定词、单位量级漂移、转引与多源冲突**：漏看 `not significant` / `p > 0.05`、`mg/L` vs `µg/L`、摘要与正文/表格差异或两篇文献的直接冲突。

本 Skill 将科研论断核验收敛为可复核、可独立重跑的“论断拆解 → 段落级原话定位 → 四级支持度判定 → 冲突与局限显式登记”闭环。

## 二、好作品：核心流程、输入输出与适用条件

- **极简两步工作流**（Python 3.9+ 纯标准库核心，可选静默导入 `PyMuPDF`/`python-docx`）：
  1. `verify_engine.py init`：优先读取 `/input/claims-to-verify.json`（视作待审计问题而非既定事实），扫描并切分 `/input/` 全部文献（MD/TXT/JSON/CSV/TSV/JATS XML/DOCX/PDF）为带 `paragraph_id`、`section`、`page` 的全文索引，自动检测复合句/否定/显著性/比较/因果/范围/数值信号并跨章节预排 Top-5 候选证据，输出 `case-brief.md`、`verify-spec.starter.json` 与早期 `partial` 检查点。
  2. Agent 精读全文语境编写 `verify-spec.json`，运行 `verify_engine.py build`：执行 **10 项确定性审计**（100% 论断覆盖、四级标签归一化、复合子项父子汇总一致性、5 级无损原话对齐、无证据外推误判反驳拦截、否定/显著性/比较方向反转拦截、数值单位量级漂移拦截、多源冲突双位置原话校验、转引孤证拦截、严格 `output_contract` 校验），交付 `result.json`、`verification-report.md`（证据卡片）、`evidence-cards.csv`、`subclaims-audit.csv`、`conflicts-and-limits.md` 与 `validation.json`。
- **适用边界**：面向带固定文献材料与明确待核验论断的科研事实核验与引用核查；扫描件无文本层时显式告警并诚实判 `insufficient_evidence`；不适用于无材料支撑的开放问答或纯润色改写。

## 三、好效果：本地合成对抗探针与方法验证

> 说明：以下仅为本包自带合成对抗探针（`benchmarks/run_ablation.py` 与 `tests/test_workflow.py`）的确定性自检结果，非平台正式测评分数；正式评分由平台在固定隐藏案例上自动运行产生。

在 6 组针对科研核验高频失误设计的合成对抗探针中（涵盖：无证据外推误判反驳、非显著/否定原话误判支持、比较方向反转、单位量级漂移、`supported+insufficient_evidence` 父子汇总矛盾、多源冲突缺位与无限定 `supported`），`verify_engine.py build` 均实现 **100% 确定性拦截（6/6 PASS）**，并在严格 `additionalProperties=false` 契约下通过全量端到端单元测试。
