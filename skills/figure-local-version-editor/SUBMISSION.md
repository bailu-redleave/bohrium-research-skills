# SUBMISSION — `figure-local-version-editor` (`v2.0.0`)

## 好任务

本 Skill 面向“科研绘图｜G03 局部修改与连续版本保护”（`challenge-0000dcf9`）。典型输入为指定版本底图（如 `current.png`）、可选替换参考图（`reference.png`）、`versions.json`、`capability_scope.json` 与 `task.md`；期望产出为真实局部修改后的 `figure.png`、修改前后并排对照图 `before_after.png`、简明版本修改记录 `changes.md` 及满足 `output_contract` 的 `result.json`。本 Skill 重点防止多轮改图选错底图丢弃历史确认改动以及非目标保护区产生意外漂移。

## 好作品

本 Skill 通过零外部依赖核心 + 可选 Pillow/NumPy 像素比对脚本 `scripts/local_edit_guard.py` 实现两步闭环：
- `init` 读取 `versions.json` 与全部输入图 SHA-256/分辨率，显式锁定基准底图版本与受保护区域。
- `build --strict` 核验真实 `figure.png` 落盘，支持可选 `composite_edit_bbox` 将受保护区像素与底图无损回贴，自动合成并排 `before_after.png` 并计算受保护区像素差异统计，生成完整版本谱系 `changes.md`、契约适配 `result.json` 及独立校验脚本 `verify_local_edit.py`。
- 他人按 `SKILL.md` 与 `README.md` 即可直接复用到任意单轮/多轮局部改图任务。

## 好效果

我们在本地洁净室完成以下实际验证（不编造平台分数）：
1. **端到端单测**（`tests/test_workflow.py`）：动态构造模拟底图与局部编辑图，验证 `init` 版本锁定、`build --strict` 局部框回贴融合、自动产出 `before_after.png` 与 `changes.md` 及 `verify_local_edit.py` 独立通过。
2. **6 探针护栏消融**（`benchmarks/run_ablation.py`）：实测 `6/6` 拦截率（拦截缺失底图、拦截缺失真实 `figure.png`、拦截缺失受保护区域声明、拦截缺失目标编辑说明、验证局部框回贴使框外像素差精确为 0、验证 `verify_local_edit.py` 拦截缺失 `before_after.png`）。
3. **14 项预检**（`preflight_skill.py`）：全部为纯文本文件、零 `.pyc` 泄漏、`--help` 冒烟与全测试通过。
4. **已知限制**：不规则复杂遮挡边缘的局部无缝融合效果仍取决于沙箱生图编辑模型的视觉生成能力，需结合 `before_after.png` 目视复核。

- **v2.0.0 升级**：新增 `scripts/zero_drift_compositor.py`（坐标网格图、分辨率自动对齐、框内羽化零漂移回贴数学保证 `outside_changed_pixels == 0` 及 `Before|After|Diff(×6)` 审核板）与默认非阻断构建。
