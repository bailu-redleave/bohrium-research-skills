# Literature Evidence Graph (`literature-evidence-graph` v5.0.0)

> 面向科研文献阅读、知识图谱构建与证据核验的可回查 Agent 技能（Skill）。
> **核心理念**：通过 **1 轮收敛 2 命令统一引擎（`kg_engine.py init → build`）+ 预填锚点与跨篇候选脚手架 + 自然本体别名自动归一 + 5 级无损原句对齐 + 溯源评分卡与跨篇对照矩阵 + 交互式离线 HTML 探索器/CSV/出版级报告导出**，系统解决科研图谱四大痛点：**抽得准、连得对、对得齐、查得到/回得去**。

---

## 架构亮点（v5.0.0）

1. **1 轮收敛两步极速引擎（`scripts/kg_engine.py`）**：
   - **`init`**：多格式索引（JATS JSON / **无 manifest 仅含 DOI 多篇 JSON** / JSONL / 非 JATS 章节兜底 / 摘要 / 表格 / 图注 / 补充 XML 防重 / 独立 XML / MD / TXT / PDF / 最深 3 层子目录）、参考文献表 DOI 防串用、已有图谱增量感知、确定性自动预抽取（作者、论文、缩略语、同名碰撞预警 `homonym_alerts`、量化指标+单位+表格行）、**`kg-spec.starter.json`（预填 `Paper` + `scope="concept"` 的 `Researcher` + `authored_by` + 共著/缩略语/同名候选提示）**、分篇阅读单与精准 `contract-summary.json`（过滤 `format`/`notes`/`output_file` 等说明键）。
   - **`build`**：
     - **自然本体同义映射**：支持 `Model`/`Algorithm`/`Catalyst`/`Conclusion` 与 `improves`/`achieves`/`cites` 等常见科研表达自动映射为规范图谱本体（自定义动词自动安全映射为 `other` + `predicate_label`），大幅减少 Schema 报错返工；
     - **5 级无损原句校准**：精确匹配 → Unicode 标点/连字符 → JATS 上下标空格（含短化学式 `CO2`↔`CO 2` 与 `10 mA cm −2`）→ 省略号锚点（`...`）→ 保数值段内句锚点，100% 回填原文逐字切片；
     - **安全合并与非阻断收敛**：类型/作用域/实例保护在合并前自动安全降级为 `kept_distinct` 避免崩溃；默认模式下未审读候选保守延后为 `candidate_unresolved` + `unresolved_identity` 记入不确定性（可选 `--strict-alignments` 开启强拦截）；支持查询参数实体名自动自愈解析与跨篇 `compare` 兜底；
     - **全套科研交付物**：`result.json`（自适应任意 `output_contract`）、`knowledge-graph.json`、`.graphml`、`.md`、`.svg`、`.png`、**离线交互式 `knowledge-graph.html` 探索器**、**`-nodes.csv` / `-edges.csv` 结构化表格**与 **出版级 `knowledge-graph-report.md`（含溯源评分卡与跨篇对照矩阵）**。
   - **`verify`**：独立复验已有输出目录的图谱、引文、查询重放与契约一致性。
2. **模块化兼容**：保留全部 12 个底层单功能脚本，既可被 `kg_engine.py` 编排，也可独立按需调用。
3. **内置可复现对照基准**：`benchmarks/run_ablation.py` 提供 7 组完全离线、可独立复跑的同输入对照场景，量化验证本技能相对朴素基线在多格式解析、对齐召回、幻觉/归因/冲突拦截、契约适应、无损引文对齐与 1 轮收敛上的增益。

---

## 目录结构

```text
literature-evidence-graph/
├── SKILL.md                                   # Agent 1-轮收敛 2-命令执行剧本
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
│   ├── kg_engine.py                           # v5.0 统一引擎（init / build / verify）
│   ├── bootstrap_case.py                      # 兼容引导入口
│   ├── material_index.py                      # 多格式索引、DOI 隔离与无 manifest 兼容
│   ├── analyze_corpus.py                      # 语料摘要、分篇阅读单与信号挖掘
│   ├── prepare_fragment.py                    # 元数据水合与 5 级原文短引精准校准
│   ├── suggest_alignments.py                  # 8 信号跨篇对齐候选与同名风险预警
│   ├── merge_graphs.py                        # N 篇链式增量合并（ID 零重编）
│   ├── audit_graph.py                         # 跨篇冲突、溯源评分卡与对照矩阵审计
│   ├── query_graph.py                         # 8 类确定性证据查询引擎
│   ├── export_graph.py                        # HTML 交互探索器 / CSV / 报告 / GraphML / MD / SVG / PNG
│   ├── validate_graph.py                      # 图谱、引文与查询重放校验器
│   ├── assemble_result.py                     # output_contract 自适应组装器
│   └── validate_result.py                     # 最终结果与契约校验器
├── benchmarks/
│   ├── run_ablation.py                        # 7 场景离线同输入对照评测脚本
│   └── BENCHMARK.md                           # 评测设计、指标与实测结果说明
├── examples/
│   └── synthetic-electrocatalysis-demo/       # 明确标明的 3 篇合成增量完整演示与参考样例
└── tests/
    └── test_workflow.py                       # 离线回归与端到端测试套件（75 项测试）
```

---

## 依赖与快速验证

- **核心依赖**：Python 3.9+ 标准库（零网络调用）。
- **可选依赖**：`pymupdf`（SVG→PNG 高保真渲染 & PDF 提取）、`matplotlib` 3.x（PNG 备选）、`pypdf`（PDF 备选）。

```bash
# 1. 运行全量离线回归测试
python3 -B -m unittest discover -s tests -v

# 2. 运行 3 篇合成增量演示（2 命令完整工作流 + HTML/CSV/报告导出）
python3 -B examples/synthetic-electrocatalysis-demo/run_demo.py

# 3. 运行 7 场景离线同输入对照基准
python3 -B benchmarks/run_ablation.py
```

---

## 适用范围与客观边界

- **适用**：单篇、双篇及 N 篇科研文献的证据知识图谱构建、跨篇实体消歧与同名冲突保护、在已有图谱上的增量更新、科研问答、交互探索与证据可回查验证。
- **边界**：确定性脚本确保来源隔离、逐字引文匹配、候选覆盖、防幻觉审计与查询重放，但不替代人类或 Agent 的深层领域语义判断；纯扫描图片型 PDF 在无 OCR 环境下将诚实记录 `parse_failure` 并指明人工接管位置。
