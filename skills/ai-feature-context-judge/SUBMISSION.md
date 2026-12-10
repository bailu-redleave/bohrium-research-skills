# SUBMISSION — `ai-feature-context-judge` (`v1.0.0`)

## 好任务

本 Skill 面向“科研写作｜语境判别：AI 特征是否构成编辑问题”（`ai-53cb5f80`）。典型输入为包含候选锚点高亮、表格与原生批注的 Word（`.docx`）科研原稿以及 `input.json`（含 `candidate_groups[]` 分组规则和作者编辑范围）；期望产出为逐候选编号的结构化判断表（含观察特征、严格二元结论 `应修改`/`应保留`、语境功能、可回查依据与处理方向）。本 Skill 明确**不执行**原文改写、不扩增候选清单、不联网检索或替作者编造未报告信息。该任务的核心科研价值在于将“表层规则触发”与“真正需要修改的编辑问题”解耦，避免误伤承担定义、方法顺序、证据限定与结论边界的正常学术表达。

## 好作品

本 Skill 采用零外部依赖的 Python 3.9+ 标准库两步工作流：
- 入口 `SKILL.md` 规定 `init -> 精读语境与批注 -> build --strict` 流程与五条语境判别红线。
- 核心脚本 `scripts/docx_candidate_judge.py` 直接解析 `.docx` 中的 `word/document.xml`、`<w:highlight>`、表格与 `word/comments.xml` 原生批注及范围锚点，并原生读取 `input.json` 中的 `candidate_groups[]`，确保同段多处序数高亮合并为单一候选判断。
- 护栏模块 `scripts/core_guardrails.py` 在 `build --strict` 阶段自动拦截：漏判或越界新增候选编号、非二元结论、违规改写原文、缺失语境功能/依据/处理方向、重复判别分组候选以及外层契约（`case_id`、`result`、`evidence`、`status`、`uncertainties`）缺失，并输出独立复核脚本 `verify_context_judgment.py`。
- 任何人均可按 `README.md` 与 `SKILL.md` 将本目录挂载到支持 Skill 的 Agent 环境并在新 `.docx` 案例上直接复用。

## 好效果

我们在本地洁净室环境中通过以下实际验证（不编造任何平台基准分）：
1. **端到端单测**（`tests/test_workflow.py`）：动态构造含原生 Word 批注（`word/comments.xml`）、高亮锚点与 `candidate_groups[]` 分组序数的 `.docx` 样例，验证 `init` 完整提取批注/高亮/分组编号、`build --strict` 生成合规 `result.json` 与 `judgments.csv`，且 `verify_context_judgment.py` 独立复核通过。
2. **6 探针确定性护栏消融**（`benchmarks/run_ablation.py`）：实测 `6/6` 拦截率（拦截非二元结论、漏判候选、越界新增候选、违规填写改写正文、分组候选重复输出、缺失语境功能字段；洁净对照通过）。
3. **14 项预检**（`preflight_skill.py`）：纯文本合规、零 `.pyc` 泄漏、命令行 `--help` 冒烟与全部测试通过。
4. **已知限制**：本脚本依赖 `.docx` 中的标准 OOXML 批注/高亮结构；若待审文件为扫描图片 PDF 或损坏 ZIP，系统会诚实记录在 `uncertainties` 中而不猜测内容；最终学术语境功能判定仍需结合宿主大模型的语义阅读能力完成。
