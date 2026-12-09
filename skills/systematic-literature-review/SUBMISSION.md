# SUBMISSION — 系统性文献综述与 PRISMA 可复核引擎（`systematic-literature-review` v2.0.0）

## 1. 好任务

系统性文献综述要求**可复跑、可追溯、计数守恒、不越界**，而不是“检索一次 + 写一段总结”。通用基础 Agent 在真实多源文献综述任务中反复暴露六类高发缺陷：
1. **检索式退化**：仅给出一串松散关键词，缺少布尔逻辑、括号校验、字段限定与时间/语言边界，甚至漏检最终纳入的核心文献；
2. **纳排漂移与无理由排除**：筛选途中悄悄放宽标准，排除记录缺少条款编号或与纳入结论自相矛盾；
3. **PRISMA 计数不守恒**：识别数、去重数、题录排除数、未获全文数、全文排除数与最终纳入数前后对不上；
4. **质量评价空泛**：只写一句“质量较高”，缺少分维度判定、原文定位及对综合结论的敏感性影响说明；
5. **证据断链与单位漂移**：综述论断无法回链到具体 `source_id`/`paragraph_id`，或保留数字却错换单位/主语；
6. **越界夸大与抹平冲突**：在有限本地语料上声称“穷尽全球文献/首次证明”，或回避研究间相互矛盾的结果。

本 Skill 面向 `系统性文献综述 Skill`（`challenge-51977f9b`），构建零硬依赖、纯离线可复核的端到端系统综述引擎。

## 2. 好作品

- **零依赖确定性核心**：[scripts/review_engine.py](scripts/review_engine.py) 与 [scripts/core_guardrails.py](scripts/core_guardrails.py) 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True` 兼容只读 `/skills/weekly-skill`），原生解析 JSON/CSV/TSV/BibTeX/RIS/JATS XML/DOCX/MD/TXT；可选 `pymupdf` 静默读取 PDF 并安全降级。
- **2 命令紧凑闭环**（适配 64 请求 / 900s / 16,384 tokens 硬预算，紧凑 `SKILL.md`）：
  1. `init`：扫描 `/input/` 真实文件并计算 SHA-256，原生解析 JSON/CSV/TSV/Markdown 表与分节记录/BibTeX/RIS/JATS XML/DOCX/PDF，执行 DOI/PMID/arXiv/标题精确与序列相似度去重预检，自动生成**全量语料一页读通摘要 `corpus-digest.md`**（大幅降低逐文件翻找步数与 Token 消耗）、精简 `review-spec.starter.json`（支持 `decision/stage/clauses/reason` 简写）及带 `.checkpoint_sha` 防绕过的早期 `partial` 检查点；
  2. `build`：使用纯 Python 递归下降解析器（零 `eval()`）校验布尔检索式语法并执行**本地语料干跑召回率检验**，检查版本化 `IC/EC` 条款可追溯性与逻辑冲突，**确定性重算 PRISMA 2020 守恒等式并生成 Mermaid 流程图**，核算双人筛选分歧与 **Cohen's $\kappa$**，拦截空泛质量评价，执行 **5 级无损原文短引对齐 + 单位漂移检查 + 有界范围越界检测**，严格适配 `output_contract` 后输出 `result.json`、`systematic-review-report.md`、`prisma-flow.json`、`screening-log.csv`、`evidence-matrix.csv`、`quality-appraisal.csv`、`conflict-matrix.csv` 与 `validation.json`。
- **适用边界**：适用于多源文献筛选综述、前瞻性综述方案设计及题录级受限语料综合；不替代在线联网数据库抓取、单篇全文翻译或论文语言润色。

## 3. 好效果

内置离线可复跑合成消融基准 [benchmarks/run_ablation.py](benchmarks/run_ablation.py)（基于合成对照样本，非官方正式评测案例），在 **6 类**基础 Agent 高发失败模式上实测验证（**6/6 PASS**）：
- **精确 + 近似去重**：DOI 重复与标题轻微差异记录自动识别为同一规范研究，防止 PRISMA 重复计数；
- **布尔检索式语法与漏检拦截**：拦截未闭合括号/引号错误，并在本地干跑中准确报告漏检的已纳入研究 ID；
- **PRISMA 2020 计数守恒校验**：自动揪出手工汇报与逐条筛选日志之间的计数偏差；
- **纳排条款矛盾与空理由拦截**：检出无理由排除、未知条款编号以及“同时命中 `EC*` 却被纳入”的逻辑冲突；
- **双人筛选分歧与 Cohen's $\kappa$**：精确计算两轮一致率与 $\kappa$ 并列出待仲裁条目；
- **单位漂移与越界夸大拦截**：检出保数字换单位（`15 mg/L` vs `15 ug/L`）以及“穷尽全球文献/已完成实验”等越界表述。

完整离线单元测试见 [tests/test_workflow.py](tests/test_workflow.py)，覆盖多格式语料（10 条记录含去重与缺全文）、前瞻方案零记录降级、对抗性语义反例、严格 `output_contract`、`--help` 冒烟与零 `__pycache__` 检查。
