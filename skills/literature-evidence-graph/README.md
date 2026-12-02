# Literature Evidence Graph (`literature-evidence-graph` v4.0.0)

> 面向科研文献阅读、知识图谱构建与证据核验的极速可回查技能（Skill）。
> **核心理念**：通过 **2 命令统一引擎（`kg_engine.py init → build`）+ 预填 `Paper`/`Researcher` 脚手架与确定性自动预抽取 + 8 信号对齐与同名冲突预警 + JATS 上下标空格回贴 + 跨篇冲突审计 + 确定性查询重放**，在大幅降低 Agent 轮次与返工成本的同时，系统解决科研图谱四大痛点：**抽得准、连得对、对得齐、查得到/回得去**。

---

## 架构亮点（v4.0.0）

1. **两步极速流水线（`scripts/kg_engine.py`）**：
   - **`init`**：1 秒完成多格式索引（JATS JSON / JSONL / 非 JATS 章节兜底 / 摘要 / 表格 / 图注 / 补充 XML 防重 / 独立 XML / MD / TXT / PDF）、参考文献表 DOI 防串用、已有图谱检测（增量模式识别）、确定性自动预抽取（作者、论文、中英缩略语表、同名缩写碰撞预警、量化指标+单位+表格行、`[NUM]/[CMP]/[CITE]/[HEDGE]` 信号）、**开箱即用的 `kg-spec.starter.json`（预填 `Paper`、`Researcher` 与 `authored_by` 锚点）**、分篇阅读单与早期 `partial` 检查点。
   - **`build`**：编译 1 份紧凑声明 `kg-spec.json`（支持 `--answer-file /app/work/answer.md` 写入长篇结构化研报），一步完成元数据与 SHA-256 水合、JATS 上下标空格/Unicode/微米符号短引精准回贴与同源段落自动定位、8 信号跨篇候选覆盖核验（抑制数值差异与模糊 Jaccard 误阻断）、N 篇/已有图谱链式增量合并（ID 零重编）、跨篇相反谓词/数值差异/未落地实体/转述误标审计、8 类确定性查询（含跨篇 `compare` 兜底与高信息量摘要）与重放哈希、GraphML/Markdown 仪表盘/防重叠带图例 SVG 与 PNG 导出、任意 `output_contract` 自适应组装与终验。
   - **`verify`**：独立复验已有输出目录的图谱、引文、查询重放与输出契约一致性。
2. **模块化兼容**：保留全部 12 个底层单功能脚本（`material_index.py`、`analyze_corpus.py`、`prepare_fragment.py`、`suggest_alignments.py`、`merge_graphs.py`、`audit_graph.py`、`query_graph.py`、`export_graph.py`、`validate_graph.py`、`assemble_result.py`、`validate_result.py`、`bootstrap_case.py`），既可被 `kg_engine.py` 一键编排，也可独立按需调用。
3. **内置可复现对照基准**：`benchmarks/run_ablation.py` 提供完全离线、可独立复跑的 6 维度同输入对照实验，量化验证本技能相对基础/朴素方案的召回、精度、边界诚实性与流程效率提升。

---

## 目录结构

```text
literature-evidence-graph/
├── SKILL.md                                   # Agent 2-命令极速执行剧本
├── README.md                                  # 项目说明、依赖、架构与复用指南
├── GITHUB_URL.txt                             # 公开仓库链接
├── assets/
│   ├── graph-schema.json                      # 图谱交换 JSON Schema（v1.0 兼容）
│   └── query-templates.json                   # 10 类可复用科研查询模板
├── references/
│   ├── method.md                              # 实体/关系/归因/对齐/冲突方法论
│   ├── usage.md                               # 统一引擎与单脚本 CLI 调用指南
│   └── annotation-guide.md                    # 科研文献图谱标注经验与常见陷阱
├── scripts/
│   ├── kg_engine.py                           # v3.0 统一引擎（init / build / verify）
│   ├── bootstrap_case.py                      # 兼容引导入口
│   ├── material_index.py                      # 多格式索引与 DOI 隔离
│   ├── analyze_corpus.py                      # 语料摘要、分篇阅读单与信号挖掘
│   ├── prepare_fragment.py                    # 元数据水合与原文短引精准校准
│   ├── suggest_alignments.py                  # 8 信号跨篇对齐候选与同名风险预警
│   ├── merge_graphs.py                        # N 篇链式增量合并（ID 零重编）
│   ├── audit_graph.py                         # 跨篇冲突、词面落地与归因质量审计
│   ├── query_graph.py                         # 8 类确定性证据查询引擎
│   ├── export_graph.py                        # GraphML / Markdown / SVG / PNG 导出
│   ├── validate_graph.py                      # 图谱、引文与查询重放校验器
│   ├── assemble_result.py                     # output_contract 自适应组装器
│   └── validate_result.py                     # 最终结果与契约校验器
├── benchmarks/
│   ├── run_ablation.py                        # 可复现同输入对照评测脚本
│   └── BENCHMARK.md                           # 评测设计、指标与实测结果说明
├── examples/
│   └── synthetic-electrocatalysis-demo/       # 明确标明的 3 篇合成增量完整演示与参考样例
└── tests/
    └── test_workflow.py                       # 离线回归与端到端测试套件（70+ 测试）
```

---

## 依赖与快速验证

- **核心依赖**：Python 3.9+ 标准库（零网络调用）。
- **可选依赖**：`pymupdf`（SVG→PNG 高保真渲染 & PDF 提取）、`matplotlib` 3.x（PNG 备选）、`pypdf`（PDF 备选）。

```bash
# 1. 运行全量离线回归测试
python3 -B -m unittest discover -s tests -v

# 2. 运行 3 篇合成增量演示（2 命令极速工作流）
python3 -B examples/synthetic-electrocatalysis-demo/run_demo.py

# 3. 运行离线同输入对照基准
python3 -B benchmarks/run_ablation.py
```

---

## 适用范围与客观边界

- **适用**：单篇、双篇及 N 篇科研文献的证据知识图谱构建、跨篇实体消歧与同名冲突保护、在已有图谱上的增量更新、科研问答与证据可回查验证。
- **边界**：确定性脚本确保来源隔离、逐字引文匹配、候选覆盖、防幻觉审计与查询重放，但不替代人类或 Agent 的深层领域语义判断；纯扫描图片型 PDF 在无 OCR 环境下将诚实记录 `parse_failure` 并指明人工接管位置。
