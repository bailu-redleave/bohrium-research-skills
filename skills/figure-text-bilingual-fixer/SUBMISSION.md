# SUBMISSION — `figure-text-bilingual-fixer` (`v1.0.0`)

## 好任务

本 Skill 面向“科研绘图｜G04 文字修正与中英双语排版”（`challenge-f2630d48`）。典型输入为原图 `original.png`、`font_rules.json`、可选确认词表 `terms.json`、`capability_scope.json` 与修改要求 `task.md`；期望产出为严格符合目标语言版本和字号排版规则的 `figure.png`、逐条核对清单 `labels_check.json` 及满足 `output_contract` 的 `result.json`。本 Skill 重点解决图内文字定点修正错字、词表翻译不统一、排版重叠遮挡以及误改原有图形结构的问题。

## 好作品

本 Skill 通过零外部依赖 Python 3.9+ 核验引擎 `scripts/label_fix_guard.py` 实现两步闭环：
- `init` 自动提取 `font_rules.json` 与 `terms.json` 全部权威术语映射，生成预填逐条标签核对规格。
- `build --strict` 核验真实 `figure.png` 落盘，强制逐条比对 `terms.json` 覆盖率（拦截遗漏或擅自改译）、校验语言版本枚举（`zh`/`en`/`bilingual`）与非目标图形保护声明，输出结构化 `labels_check.json`、契约适配 `result.json` 与独立核验脚本 `verify_labels_fix.py`。
- 他人按 `SKILL.md` 即可直接复用到各类科研图定点改字、公式修订与中英双语切换任务。

## 好效果

我们在本地洁净室完成以下实测验证（不编造平台分数）：
1. **端到端单测**（`tests/test_workflow.py`）：使用含 `font_rules.json` 与 `terms.json` 的合成测试案例，验证 `init -> build --strict` 生成合规 `labels_check.json` 与 `result.json` 且 `verify_labels_fix.py` 独立通过。
2. **6 探针护栏消融**（`benchmarks/run_ablation.py`）：实测 `6/6` 拦截率（拦截词表映射被擅自改译或遗漏、拦截缺失真实 `figure.png`、拦截非法语言版本、拦截未声明保护非目标图形、拦截存在未核验标签 `verified_in_figure=false`、验证独立脚本拦截空标签清单）。
3. **14 项预检**（`preflight_skill.py`）：纯文本资源合规、零 `.pyc` 泄漏、`--help` 冒烟与全测试通过。
4. **已知限制**：自动核验覆盖词表映射与交付契约完整性，最终渲染位图内细小字迹清晰度与换行间距仍需结合目视复核确认。
