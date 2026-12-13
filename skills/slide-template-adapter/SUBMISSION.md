# Submission Summary — `slide-template-adapter` (`v1.0.0`)

- **Target Challenge**: `ppt-710fbc72` — Academic Presentation Template and Layout Adaptation
- **Architecture**: Zero-dependency Python 3.9+ core (`scripts/ppt_engine.py`, `scripts/core_guardrails.py`) opening organizer `.pptx` master/layout templates directly via `python-pptx` (with pure-stdlib OpenXML `.pptx` fallback), migrating existing slide/paper content onto native placeholder layouts without overwriting master fonts/colors/footers, locking figure aspect ratios, enforcing verbatim metric & `snap_quote_5level` source-anchor preservation, rendering LibreOffice PDF/PNG previews, and emitting standalone `verify_pptx_deck.py`.
- **Verification**: Clean-room 14-gate `preflight_skill.py`, E2E unit tests (`tests/test_workflow.py`), and 6-probe guardrail ablation (`benchmarks/run_ablation.py`).

## v3.0.0 增量升级说明

- v3.0.0 迭代：基于轻量稳定核心升级非阻断模板适配、自动对齐契约 `.pptx` 文件名、完整母版占位符坐标画像、不重叠双栏与原生图/表/图表适配、两轮 PDF 溢出 `fixfit`，以及独立母版继承与零拉伸失真审计 `template-adaptation-audit.json`（2/2 单元测试通过）。
