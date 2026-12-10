---
name: literature-evidence-graph
description: 从两篇或多篇（含增量新增或已有图谱更新）科研论文材料（支持含 JATS 段落 ID 的 JSON、无 manifest 仅含 DOI 的 JSON、JSONL、摘要/表格/图注、JATS XML、Markdown/文本与 PDF）构建可回查的证据知识图谱；支持零转义多文件 === 块协议（--blocks，按篇分写、同名 ID 幂等覆写）与 JSON 规格（--spec），基于原文引用/推测/相关性措辞自动计算证据强度（绝不盲信自报 direct、拦截因果夸大与被动反向边）、执行跨篇别名对齐与同名碰撞守卫、N 篇零重编增量合并、多格式导出（交互式 HTML/Markdown 报告/CSV/GraphML/SVG/PNG）及带 undetermined 边界清单与 not-in-this-graph 诚实标注的真实图谱查询（含 compare/path/unsupported/min_strength）。不适用于仅需单篇摘要、普通翻译或文献计量共现绘图。
metadata:
  version: "6.0.0"
---

# 文献证据知识图谱（Literature Evidence Graph v6.0）

用 **1 轮收敛的 2 条核心命令（`init` → 零转义多文件 `===` 块文件建模 + `answer.md` → `build`）** 构建**高覆盖、证据强度自动计算、带 `undetermined` 边界与交互探索器**的科研证据知识图谱。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎仅需 Python 3.9+ 标准库（完全离线）；可选 PyMuPDF/Matplotlib 渲染 PNG、PyMuPDF/pypdf 解析 PDF。详细规则见 `references/method.md`、`references/annotation-guide.md`、`assets/graph-schema.json`。

---

## 第一步：一键初始化与自动预抽取（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`（确认全部任务问题、定制交付物与 `output_contract`），再运行：

```bash
python3 "$SKILL_ROOT/scripts/kg_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

非默认文件名可重复加 `--material /input/paper-a.json`。自动完成：
1. **多格式隔离索引**（`/app/work/material-index.json`）：支持 N 篇论文、JATS JSON / 无 manifest DOI JSON / JSONL / 摘要表格图注 / XML / MD / PDF，跳过参考文献表防 DOI 串用，检测已有图谱并记录 `missing_materials` / `parse_failures` / `duplicate_conflicts`。
2. **零转义脚手架与跨篇候选预扫**：生成 `/app/work/case-brief.md`、逐篇阅读单 `/app/work/sources/source-<SID>.md`、预填 `Paper`/`Researcher`/`authored_by` 的 **`/app/work/kg-blocks.starter.txt`** 与 `kg-spec.starter.json`，并预检共著作者、跨篇同义缩写与**同名碰撞预警 `homonym_alerts`**。
3. **契约解析与诚实检查点**：写出 `/app/work/contract-summary.json` 与不覆盖式早期 `partial` 检查点 `/app/output/result.json`。

---

## 第二步：用零转义多文件 `===` 块协议深度科研建模 + `answer.md`

通读 `/app/work/case-brief.md` 与逐篇阅读单 `sources/source-<SID>.md`，将知识图谱拆写为 **2–3 个小巧零转义块文件**（如 `/app/work/p1.txt`、`/app/work/p2.txt`、`/app/work/align_q.txt`，直接复制 `/app/work/kg-blocks.starter.txt` 的元数据与论文节点起步），并撰写详实科研答复 `/app/work/answer.md`：
- **零 JSON 转义痛点**：支持 `=== meta`、`=== entity <id>`、`=== edge <id>`、`=== align <id>`、`=== conflict <id>`、`=== uncertainty <id>`、`=== query <id>`（字段白名单保护，引文内含冒号/双引号/单位绝不破坏解析；后续文件同名 ID 幂等覆写）。

### 四条质量红线（直接决定 40 分实际效果与 25 分质量增益）

1. **抽得准且全（6 类核心科研对象，严禁常识臆造）**：完整覆盖原文实际出现的 `Researcher`、`Paper`、`Material`/`Sample`/`Dataset`、`Method`、`Task`、`Metric`、`Result`、`Condition`、`Concept`（完整论文每篇通常 10–25+ 实质节点与 12–30+ 条有向边；精确数值结论建独立 `Result` 节点并带 `attrs`）。每个实体名称/别名必须在源论文原文中真实出现。
2. **证据强度由文本自动计算，严防三大关系失真**：
   - 每条边必须带 `cond`（未说明写“所供正文未报告”），引擎结合 `claim`/`origin`/`modality` 与原文逐字短引**自动计算证据强度**：含他引特征（`[12]`/`et al.`/`previously reported`）强制降为 `cited_report`/`secondary`；含推测词（`may/might/suggest/hypothesize`）强制降为 `tentative`；**仅基于相关性/共现短引（`associated with`/`correlated with`）却标因果谓词（`causes/increases/inhibits`）自动降级并告警**；`outperforms` 边引文出现被动/劣于措辞（`outperformed by`/`worse than`）自动触发方向复核告警。
3. **跨篇对齐克制守边界（1 轮安全收敛）**：共著作者与原文明确展开的同义概念在 `=== align` 标 `merged`；**同名异义（`homonym_alerts`）与不同物理样品/实验实例必标 `kept_distinct` 并登记 `identity` 冲突**；跨篇数值/结论分歧双边保留（`both_retained`）。
4. **查得到、带 `undetermined` 边界与诚实无命中**：在 `=== query` 编写 **4–6 个紧扣 `task.md` 的真实查询**（必含跨篇 `compare`，推荐覆盖 `relation`、`path`、`subgraph`/`attribute`、`conflicts_and_uncertainties` 及缺证检验 `unsupported`，支持 `min_strength: direct` 过滤）。每条查询结果自动附带 **`undetermined` 边界清单**（非直接边、关联冲突与不确定性），无命中明确返回 **`not in this graph`**（绝不宣称文献中不存在）。

---

## 第三步：一键构建、多维导出、审计与终验（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/kg_engine.py" build \
  --blocks /app/work/kg-blocks.starter.txt /app/work/p1.txt /app/work/p2.txt /app/work/align_q.txt \
  --answer-file /app/work/answer.md \
  --case /input/case.json --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

（同样兼容 `--spec /app/work/kg-spec.json`、增量更新 `--base-graph /input/<graph>.json`、严格对齐拦截 `--strict-alignments` 与 `--answers` 填充动态契约字段。）自动完成 5 级无损原句对齐、增量零重编合并、质量与冲突/因果/方向审计、确定性查询执行与回放校验，并导出：
- `result.json`、`knowledge-graph.json`、`.graphml`、`.md`、`.svg`、`.png`、`knowledge-graph.html`（离线交互探索器）、`-nodes.csv`/`-edges.csv`、`knowledge-graph-report.md`、`query-results.*`、`validation.json`、`result-validation.json`。

检查 `/app/work/build-report.json`（确认 `valid=true`、审阅 `quality_metrics`、`causal_overclaim_alerts`、`direction_alerts` 与 `deferred_alignment_candidates`，如需微调追加小修复块 `fix.txt` 重跑一次即可）；最终回复直陈带 `(source_id / paragraph_id)` 定位的完整任务结论、跨篇对比、对齐与冲突处置、`undetermined`/未报告边界、评分卡及 `/app/output/` 文件清单。

---

## 异常处理原则

- **材料缺失或 PDF 无法解析**：记录 `missing_material`/`parse_failure`，保留可读论文图谱并诚实设 `partial`（全不可读则 `failed`/`unable_to_judge`）。
- **段落文本冲突 / 查询无命中 / 校验报错**：双变体保留并记 `source_conflict`；无命中返回 `not_reported_in_supplied_corpus`（not in this graph）；出错按 `build-report.json` 追加修复块重跑，全程保证 `/app/output/result.json` 保留诚实检查点。
