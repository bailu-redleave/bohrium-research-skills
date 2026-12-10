# SUBMISSION — `paper-from-materials-architect` (`v1.0.0`)

## 好任务（Problem Worth Solving）

依据原始实验数据、图表、代码输出和文献底稿撰写学术论文时，基础 Agent 常出现四类硬伤：仅输出泛泛提纲而非可编辑章节稿、在转写图表与结果段时静默改写或四舍五入数值/单位/样本量、把相关性趋势夸大为确凿因果、以及编造不存在的参考文献或错配引文论断。

## 好作品（Architecture & Usage）

`paper-from-materials-architect` 提供零外部依赖 Python 3.9+ 研究材料转写论文与三向一致性审计引擎（`scripts/paper_writer_engine.py`）：

1. **`init`**：全量盘点 `/input/` 实验表格、图表资源、图注、代码输出、实验记录与文献底稿，自动抽取原始数值 token，输出 32 KB `corpus-digest.md`、`materials-inventory.csv`、预填 `paper-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性门禁——100% 材料溯源建账（`material-evidence-map.csv`）、9 节完整可编辑 Markdown 成稿落盘（`manuscript-draft.md`，缺失项显式标 `[MISSING_MATERIAL_FLAG]`）、表格/图注/正文三向数值字面保真校验（`check_literal_numbers_preserved` + 5 级无损原文回贴）、论断-引文绑定核验（`citation-claim-audit.csv`）、作者待复核清单（`consistency-audit.json`）、子句级防因果拔高与防编造门禁、不可读文件隔离以及独立核验脚本 `verify_paper_draft.py`。

## 好效果（Verification & Ablation Evidence）

通过端到端单元测试（`tests/test_workflow.py`，含 `verify_paper_draft.py` 独立核验）及 6 组确定性对抗消融探针（`benchmarks/run_ablation.py`：材料漏账拦截、缺失必选论文章节拦截、表格与正文数值漂移拦截、伪造文献引文支撑拦截、未在稿件中反映声明数值拦截、未否定因果夸大/外部补实验过宣称拦截），本地演示均为合成夹具。
