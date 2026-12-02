# 合成示例：三篇电催化文献增量知识图谱构建（仅接口演示）

> **声明**：本目录全部文献数据（DOI `10.0000/demo-oer-*`）均为人工构造的合成示例，仅用于展示 `literature-evidence-graph` v3.0.0 的 **2 命令统一引擎（`kg_engine.py init → build`）**、三篇增量更新、同名缩写冲突检测、引用/推测区分与确定性查询验证流程，**并非官方正式测试案例或预制答案**。

## 包含文件

- `case.json` / `corpus-manifest.json` / `paper1.json` / `paper2.json` / `paper3.json`：合成 3 篇电催化材料。
- `sample-questions.json`：5 类可复用科研问答模板示例。
- `EXAMPLE_REPORT.md`：明确标明为合成示意输出的可读图谱与查询证据样例。
- `run_demo.py`：一键离线运行 `kg_engine.py init → build → verify`。

## 涵盖场景

1. **多字段索引**：含 JATS `paragraph_id`、`abstract` 与 `tables` 结构化数值。
2. **缩写归一与同名碰撞**：
   - `Oxygen Evolution Reaction (OER)` ↔ `OER`（跨篇概念合并）；
   - `NiFe-LDH` ↔ `NiFe LDH`（连字符变体概念合并）；
   - **`SC` 同名异义碰撞**：Paper 1 为 `single crystal (SC)`，Paper 2 为 `spin coating (SC)` — 自动预警并保持 `kept_distinct` + `identity` 冲突。
3. **归因与强度分层**：同图谱内清晰区分 `author_result` (`direct`)、`cited_report` (`secondary`) 与 `author_hypothesis` (`tentative`)。
4. **N 篇增量更新**：先合并 Paper 1 + Paper 2，再增量合入 Paper 3（不重编既有节点/边 ID），并记录直接矛盾（`numeric`/`qualitative` 冲突）与身份未决（`candidate_unresolved`）。
5. **5 类真实查询**：有向关系、跨篇 `compare`、关系过滤 `path`、冲突与不确定性审计 `conflicts_and_uncertainties`、以及未报告关系的负向边界检查。

## 一键运行

```bash
python3 -B examples/synthetic-electrocatalysis-demo/run_demo.py
```
