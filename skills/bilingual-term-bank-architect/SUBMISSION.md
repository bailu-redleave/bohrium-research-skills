# SUBMISSION — `bilingual-term-bank-architect` (`v2.0.0`)

## 好任务

本 Skill 面向“科研写作｜专业领域中英术语库建设”（`challenge-4ca18f1d`，`writing25-input@1.0`）。典型输入为含 `mode`（`build`/`audit`/`maintain`）、领域与子领域范围、`target_term_count`、`source_index`、`existing_library`、`evidence_file` 及 `change_requests` 的 `input.json` 与离线文献摘录；期望产出为可编辑且彼此关联的 7 份标准文件（`terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json`、`summary.md`）。本 Skill 明确不联网抓取未授权资料、不为凑足目标条数编造定义，也不把整理者 `collected` 状态冒充第三方评审结果。

## 好作品

本 Skill 采用零外部依赖 Python 3.9+ 标准库实现全生命周期术语库引擎：
- 入口 `SKILL.md` 定义 `init -> 逐条溯源建表/审计/维护 -> build --strict` 流程与四条核心红线。
- 核心脚本 `scripts/term_bank_engine.py` 原生读取 `writing25-input@1.0` 全部关联材料，在 `build --strict` 阶段执行确定性护栏校验：校验 10 项术语字段与 8 项证据字段完备性、通过 `snap_quote_5level` 拦截编者转述混入 `quote`、强制 `support_type` 合法枚举、阻止无证据支撑条目进入 `terms.json`（引导至 `pending.json`）、保护旧表 `term_id` 谱系并核验 `changes.json` 的 `before`/`after` 记录，且在数组为空时仍规范落盘空数组 JSON 文件，同时生成独立校验脚本 `verify_term_bank.py`。
- 他人可按 `README.md` 与 `SKILL.md` 直接复用于任意学科领域的新建、审计与维护任务。

## 好效果

我们在本地洁净室完成以下实际验证（不编造平台分数）：
1. **端到端单测**（`tests/test_workflow.py`）：使用合成材料科学多孔吸附术语场景覆盖 `audit`/`maintain` 流程，验证 7 份契约文件落盘、`terms.json` 与 `pending.json` 正确分流、旧 `term_id` 保留与 `changes.json` 追溯，以及 `verify_term_bank.py` 独立通过。
2. **6 探针确定性消融**（`benchmarks/run_ablation.py`）：实测 `6/6` 拦截率（拦截编者转述混入 `quote`、拦截无证据支撑条目违规放入 `terms.json`、拦截非法 `support_type`、拦截 `pending.json` 中错填 `status=collected`、拦截旧表 `term_id` 被静默删除、拦截 `changes.json` 缺失 `before`/`after`；洁净对照通过）。
3. **14 项预检**（`preflight_skill.py`）：纯文本合规、零 `.pyc` 泄漏、`--help` 冒烟与全测试通过。
4. **已知限制**：脚本可在结构、逐字引文与 ID 谱系层面严格把关，但跨学科同义词归并边界与细微语义辨析仍需结合宿主大模型对原始文献语境的准确理解。

- **v2.0.0 升级**：内置多孔材料气体吸附与孔结构表征参考术语库（`data/` 8 文件，6 条 IUPAC 2015 逐字证据术语 + 1 条待补证）、`audit`/`maintain` 自动预填旧表与证据、自动镜像 `/app/output/raw/` 及默认非阻断收敛。
