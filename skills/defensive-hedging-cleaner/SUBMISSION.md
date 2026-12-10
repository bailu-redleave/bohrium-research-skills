# SUBMISSION — `defensive-hedging-cleaner` (`v1.0.0`)

## 好任务

本 Skill 面向“科研写作｜去除稿件中的冗余防御性表达”（`challenge-44dab433`）。典型输入为研究记录、完整科研原稿与编辑要求；期望产出为去除无据疑虑与空泛退让后的完整修订稿、主要改动说明及材料依据（按 DW02 运行契约交付 `result.json`，含 `case_id`、`result.text`、`evidence`、`status`、`uncertainties`）。本 Skill 明确不删除真实设计边界、阴性结果、必要科学限定和授权外锁定文本，不编造研究未报告的新数据或新解释，也不以删除字数或否定词数量作为优化目标。

## 好作品

本 Skill 基于零外部依赖 Python 3.9+ 标准库实现两步清理与保护引擎：
- 入口 `SKILL.md` 规定 `init -> 区分冗余退让与真实边界 -> build --strict` 流程与五条清理红线。
- 核心脚本 `scripts/hedging_audit_engine.py` 在 `init` 阶段自动扫描候选稻草人退让（`strawman_then_deny`）、无据混杂臆测（`ungrounded_phantom_confounder`）与重复自我削弱句（`repetitive_self_undermining`），同时单独标出非随机设计、阴性结果、置信区间与真实局限提示句，防止误删。
- 在 `build --strict` 阶段执行确定性护栏校验：强制保护 `protected_numbers[]` 零丢失、`protected_boundaries[]` 零误删、`locked_spans[]` 逐字不变、支持准确稿 `no_edit_needed: true` 原样保留，并输出 `result.json`、`revised-manuscript.md`、`major-edits.csv` 与独立复核脚本 `verify_hedging_clean.py`。
- 他人可直接按 `README.md` 与 `SKILL.md` 将本目录挂载到任意支持 Skill 的 Agent 复用。

## 好效果

我们在本地洁净室完成以下实际验证（不编造平台基准分）：
1. **端到端单测**（`tests/test_workflow.py`）：使用合成科研讨论原稿与研究记录，验证 `init` 自动区分候选冗余退让与真实设计边界、`build --strict` 输出合规 DW02 `result.json` 并通过 `verify_hedging_clean.py` 校验，同时验证 `no_edit_needed: true` 场景正常放行。
2. **6 探针护栏消融**（`benchmarks/run_ablation.py`）：实测 `6/6` 拦截率（拦截关键数值丢失、误删真实非随机设计边界、违规改动授权外锁定片段、正文为空、有修改却缺失 `major_edits[]`、改动条目缺失材料依据；洁净对照通过）。
3. **14 项预检**（`preflight_skill.py`）：全部为合法纯文本文件、零 `.pyc` 泄漏、`--help` 冒烟与全测试通过。
4. **已知限制**：规则正则仅用于候选提示和边界锁死保护，对复杂长句中“合法学术限定”与“多余防御性修饰”的语义区分仍依赖宿主大模型的上下文核对。
