# Literature Evidence Graph (`literature-evidence-graph` v2.0.0)

> 面向科研文献阅读与知识结构化的可回查证据知识图谱构建技能（Skill）。
> 聚焦四大核心问题：**抽得准、连得对、对得齐、查得到/回得去**，覆盖实体识别、跨篇实体对齐、有向关系与条件约束、来源证据绑定、N 篇增量更新、跨篇冲突审计与确定性图谱查询。

---

## 核心特性与能力矩阵

| 模块 | 脚本 / 资源 | 核心能力 |
|---|---|---|
| **一键引导** | `scripts/bootstrap_case.py` | 一步完成多格式索引、语料信号挖掘、输出契约解析与早期 `partial` 检查点写入 |
| **多格式来源索引** | `scripts/material_index.py` | 支持含 JATS `paragraph_id` 的 JSON（含摘要/表格/图注）、JATS XML、Markdown/TXT 与可选 PDF；严格执行 DOI ↔ `source_id` 隔离、冲突文本变体保留、缺失文件与 PDF 解析失败诊断 |
| **语料信号挖掘** | `scripts/analyze_corpus.py` | 离线纯标准库生成可读 `corpus-digest.md` 与 `extraction-hints.json`：自动挖掘缩略语全称表、跨篇同名缩写碰撞预警、量化指标 `[NUM]`、比较/因果/矛盾 `[CMP]`、引用转述 `[CITE]`、推测/未报告 `[HEDGE]` |
| **草稿水合与引文校准** | `scripts/prepare_fragment.py` | 从索引自动水合来源元数据与 SHA-256，消除手抄错误；支持 Unicode 标点等价精准回贴原文（不篡改原文），并在失配时提示精确段落定位 |
| **多信号跨篇对齐** | `scripts/suggest_alignments.py` | 融合规范标签、化学/LaTeX 上下标与希腊字母归一、单复数、停用词感知首字母缩写、语料缩略语展开、研究者姓名与首字母碰撞、词元 Jaccard 与同名冲突风险预警；生成双篇对照审读表与预填引文的决策模板（绝不自动合并） |
| **N 篇增量合并** | `scripts/merge_graphs.py` | 支持 2 篇至 N 篇链式增量合并，严格保留既有节点/边 ID 不重编号，执行 `study_instance` 合并保护与未审读 `REVIEW_REQUIRED` 拦截 |
| **跨篇冲突与质量审计** | `scripts/audit_graph.py` | 自动扫描跨篇相反谓词（如 `increases` vs `decreases`、反向 `outperforms`）、同节点跨篇属性数值差异、平行边条件差异、实体引文词面落地检查、转述/推测误标检查与孤立节点统计 |
| **确定性证据查询** | `scripts/query_graph.py` | 支持 8 类查询（`find_entity`、`neighbors`、`relation`、`attribute`、`compare`、`path`、`subgraph`、`conflicts_and_uncertainties`），返回结果子图、按来源分组对照、证据强度分布、关联冲突/不确定性、确定性摘要与 Mermaid 报告 |
| **可视化与多格式导出** | `scripts/export_graph.py` | 导出 GraphML、带总览仪表盘与 Mermaid 图的 Markdown、带图例/跨篇合并双环/边语义色与虚线的 SVG 及 PNG 预览（PyMuPDF 渲染同一 SVG，备选曲线 Matplotlib） |
| **联合校验与契约组装** | `scripts/validate_graph.py`, `scripts/assemble_result.py`, `scripts/validate_result.py` | 校验 Schema、元数据哈希、逐字引文、实体落地、候选覆盖、确定性查询重放；自动按原 `output_contract` 组装并校验 `result.json` |

---

## 目录结构

```text
literature-evidence-graph/
├── SKILL.md                                   # Agent 调用与五阶段执行指令本体
├── README.md                                  # 项目说明、依赖、架构与复用指南
├── GITHUB_URL.txt                             # 公开仓库链接
├── assets/
│   ├── graph-schema.json                      # 图谱交换 JSON Schema（v1.0 兼容）
│   └── query-templates.json                   # 10 类可复用科研查询模板
├── references/
│   ├── method.md                              # 实体/关系/证据/对齐/冲突判定方法论
│   ├── usage.md                               # 完整 CLI 调用说明与最小合成示例
│   └── annotation-guide.md                    # 科研文献知识图谱标注经验与陷阱指南
├── scripts/
│   ├── bootstrap_case.py                      # 一键引导入口
│   ├── material_index.py                      # 多格式材料索引与 DOI 隔离
│   ├── analyze_corpus.py                      # 语料摘要与缩略语/量化/引用/同名信号挖掘
│   ├── prepare_fragment.py                    # 单篇草稿元数据水合与原文引文校准
│   ├── suggest_alignments.py                  # 多信号跨篇候选与同名风险检测
│   ├── merge_graphs.py                        # N 篇增量合并（ID 永不重排）
│   ├── audit_graph.py                         # 跨篇冲突、落地与归因质量审计
│   ├── query_graph.py                         # 8 类确定性证据查询引擎
│   ├── export_graph.py                        # GraphML / Markdown / SVG / PNG 导出
│   ├── validate_graph.py                      # 图谱、引文与查询重放校验器
│   ├── assemble_result.py                     # output_contract 自动组装器
│   └── validate_result.py                     # 最终结果与契约校验器
├── examples/
│   └── synthetic-electrocatalysis-demo/       # 明确标注的 3 篇合成增量更新完整样例
└── tests/
    └── test_workflow.py                       # 离线回归测试套件
```

---

## 依赖与安装

- **核心依赖**：仅需 **Python 3.9+** 标准库，完全离线运行，不调用外部网络服务。
- **可选依赖**：
  - `PyMuPDF`（`pymupdf`）：优先用于将 SVG 高保真渲染为 PNG，以及解析 PDF 文本。
  - `Matplotlib`（`matplotlib` ≥ 3.x）：PNG 预览备选渲染后端。
  - `pypdf`：PDF 文本解析备选后端。
- **安装方式**：将整个 `literature-evidence-graph/` 目录放入 Agent 的 Skills 加载路径（评测环境通常为 `/skills/weekly-skill`），通过 `SKILL_ROOT` 引用脚本即可，无需额外配置。

---

## 快速验证与本地测试

在技能根目录运行离线回归测试套件：

```bash
python3 -B -m unittest discover -s tests -v
```

也可以直接运行合成示例的完整流程验证（详见 [references/usage.md](references/usage.md) 与 [examples/synthetic-electrocatalysis-demo/README.md](examples/synthetic-electrocatalysis-demo/README.md)）。

---

## 适用范围与限制

- **适用**：2 篇、3 篇及更多篇同主题科研文献的证据图谱构建、跨篇别名/缩写消歧、同名对象区分、冲突保留、增量更新与结构化问答核验；亦支持单篇或部分缺失材料下的诚实降级输出。
- **限制**：所有确定性脚本保障结构、来源隔离、逐字引文匹配、候选覆盖与查询可重现性，但不替代阅读者/Agent 对科学语义与实验条件的最终判断；纯扫描图片型 PDF 在无 OCR 环境下将优雅记录 `parse_failure` 并提示人工接管。
