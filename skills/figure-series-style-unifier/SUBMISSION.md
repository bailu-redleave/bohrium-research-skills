# SUBMISSION — `figure-series-style-unifier` (`v1.0.0`)

## 好任务

本 Skill 面向“科研绘图｜G01 系列图的素材与风格统一”（`challenge-c6011c12`）。典型输入为一组待统一或增补的科研系列图稿（SVG/PNG）、`style.json`、`assets_map.json`、共享图标素材与 `terms.csv`；期望产出为风格统一的系列图稿、可继续复用的样式配置与素材映射文件，以及符合 `output_contract` 的 `result.json`。本 Skill 不捏造未提供的实验数据，也不以文字建议代替真实生成的图稿文件。

## 好作品

本 Skill 基于零外部依赖 Python 3.9+ 标准库实现 `init -> build --strict` 双模式引擎（`scripts/series_style_engine.py`）：
- `init` 自动扫描系列图稿、样式表、素材映射与术语表并输出 32 KB 摘要及预填配置。
- `build --strict` 支持对 SVG 系列图执行确定性字体/色值/术语统一与 XML 合法性校验，同时兼容生图模型生成的 PNG/PDF 系列图产物校验，强制校验 `preserved_scientific_items[]` 零丢失，并输出可复用的 `unified-style-config.json`、`assets-mapping.json`、`result.json` 与独立核验脚本 `verify_series_style.py`。
- 他人按 `SKILL.md` 与 `README.md` 即可直接复用于新的科研系列图案例。

## 好效果

我们在本地洁净室完成以下实测验证（不编造平台分数）：
1. **端到端单测**（`tests/test_workflow.py`）：构造两张样式与术语不一致的 SVG 系列图及 `style.json`，验证统一后两图共享同一字体与配色、术语规范同步、科学标识零丢失，且 `verify_series_style.py` 独立通过。
2. **6 探针护栏消融**（`benchmarks/run_ablation.py`）：实测 `6/6` 拦截率（拦截缺失字体样式配置、拦截缺失目标图稿、拦截声明交付图不存在、拦截科学保留项丢失、拦截空交付列表、拦截非法 SVG 损坏输出；洁净对照通过）。
3. **14 项预检**（`preflight_skill.py`）：纯文本资源合规、零 `.pyc` 泄漏、`--help` 冒烟与全测试通过。
4. **已知限制**：对纯位图重绘类案例的视觉一致性细微差异仍需结合沙箱生图模型多图参考与目视复核。
