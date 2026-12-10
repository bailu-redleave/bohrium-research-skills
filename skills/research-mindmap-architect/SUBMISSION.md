# SUBMISSION — `research-mindmap-architect` (`v1.0.0`)

## 好任务（Problem Worth Solving）

科研文献梳理、实验规划与会议决策生成思维导图时，通用 Agent 常陷入层级混乱、节点堆砌、捏造材料中不存在的因果连线、把推断混同于原文事实，以及只交付一段不可继续编辑的纯文本清单等问题。

## 好作品（Architecture & Usage）

`research-mindmap-architect` 提供零外部依赖 Python 3.9+ 科研思维导图结构化建模与可编辑矢量导出引擎（`scripts/mindmap_engine.py`）：

1. **`init`**：全量盘点 `/input/` 科研材料并输出 32 KB `corpus-digest.md`、`inputs-inventory.csv`、预填 `mindmap-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行确定性门禁——唯一根节点与无环无孤立节点树校验、8 类有向关系边校验（`contains`/`causes`/`depends_on`/`supports`/`contrasts`/`temporal`/`cites`/`conflicts_with`）、节点认知类型显式分层（`fact`/`summary`/`inference`/`question_or_gap`）、所有事实节点 5 级无损原文回贴，并同步输出分层可编辑矢量 `mindmap.svg`（含认知图例 + 可选 PNG/PDF 渲染预览）、Mermaid `mindmap.mmd`、结构化大纲 `mindmap-outline.md`、`nodes-ledger.csv`、`edges-ledger.csv` 及独立核验脚本 `verify_mindmap.py`。

## 好效果（Verification & Ablation Evidence）

通过端到端单元测试（`tests/test_workflow.py`，含 `verify_mindmap.py` 独立核验）及 6 组确定性对抗消融探针（`benchmarks/run_ablation.py`：双根节点拦截、孤立父节点/环路拦截、悬空关系边拦截、非法认知标签拦截、事实节点伪造引文拦截、未否定外部捏造过宣称拦截），本地演示均标为合成夹具。
