# SUBMISSION — `ai-feature-fidelity-rewriter` (`v2.0.0`)

## 好任务

本 Skill 面向“科研写作｜保真改写：AI 特征如何改得更好”（`ai-e194e609`）。典型输入为包含作者编辑要求、黄色高亮锚点、原生批注与编号段落（`E01–E08`）的完整科研 Word（`.docx`）原稿及 `input.json`；期望产出为可直接替换原文的逐段成稿与保真核对表（统一外层字段 `case_id`、`result`、`evidence`、`status`、`uncertainties`）。本 Skill 明确不改动未编号段落、不补造实验事实、不把计划/假设/示例改写成已完成研究，也不联网查询外部资料。该任务解决了通用模型去 AI 味时常见的数字改写、引文脱落、锁定术语破坏和论断力度漂移问题。

## 好作品

本 Skill 基于零外部依赖 Python 3.9+ 标准库实现两步保真引擎：
- 入口 `SKILL.md` 定义 `init -> 逐段重写与保真核对 -> build --strict` 工作流及五条保真红线。
- 核心脚本 `scripts/fidelity_rewrite_engine.py` 直接读取 `.docx` 正文、表格、`<w:highlight>` 高亮与 `word/comments.xml` 批注，自动识别合法编辑编号及 `case_specific_instruction`（支持对已清晰句段采用 `keep_as_is`）。
- 护栏模块在 `build --strict` 阶段执行确定性校验：字面数值集合零漂移（`check_literal_numbers_preserved`）、引文标记零丢失、锁定术语零篡改、计划/假设向“已完成/已证实”非法升级阻断、编辑范围越界/遗漏阻断，并生成独立校验脚本 `verify_fidelity_rewrite.py`。
- 按 `README.md` 与 `SKILL.md` 可直接复用到任何同类科研 Word 局部改写任务。

## 好效果

我们在本地洁净室完成以下实测验证（不编造任何平台分数）：
1. **端到端单测**（`tests/test_workflow.py`）：使用动态构造的含原生批注、高亮与编号目标的 `.docx` 样例，验证 `init` 提取、`rewrite`/`keep_as_is` 混合构建、`result.json` 统一外层字段合规及 `verify_fidelity_rewrite.py` 独立通过。
2. **6 探针保真护栏消融**（`benchmarks/run_ablation.py`）：实测 `6/6` 拦截率（拦截数字篡改、引文脱落、锁定术语破坏、将拟开展计划违规升级为已证实结论、越界修改未授权目标、漏改目标编号；洁净对照通过）。
3. **14 项预检**（`preflight_skill.py`）：纯文本文件类型、零 `.pyc` 泄漏、`--help` 冒烟与全测试通过。
4. **已知限制**：自动规则可稳定锁死数字、引文、锁定术语与显性阶段升级词，但段落行文流畅度与深层学科表达自然度仍依赖宿主模型的语义改写质量。

- **v2.0.0 升级**：默认非阻断收敛，保持锁定段逐字符保护、数字/引文/否定/条件零漂移校验与统一外层契约。
