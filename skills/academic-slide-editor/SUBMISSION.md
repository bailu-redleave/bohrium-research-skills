# Submission Summary — `academic-slide-editor` (`v1.0.0`)

- **Target Challenge**: `ppt-6ad93034` — Academic Presentation Generation and Editing
- **Architecture**: Zero-dependency Python 3.9+ core (`scripts/ppt_engine.py`, `scripts/core_guardrails.py`) supporting both `edit_existing` (preserving untouched slides, masters, and footers intact with `slide-diff-ledger.json`) and `from_template` generation via `python-pptx` (with pure-stdlib OpenXML `.pptx` fallback), anti-wall-of-text readability guards, verbatim numeric & `snap_quote_5level` source-anchor verification, real `/input/` figure placement, LibreOffice PDF/PNG rendering, and standalone `verify_pptx_deck.py`.
- **Verification**: Clean-room 14-gate `preflight_skill.py`, E2E unit tests (`tests/test_workflow.py`), and 6-probe guardrail ablation (`benchmarks/run_ablation.py`).

## v3.0.0 增量升级说明

- v3.0.0 迭代：基于轻量稳定核心升级非阻断交付、自动对齐契约 `.pptx` 文件名、新增 `starting_deck_backup.pptx` 回退快照、`shape_patches` 局部微调、不重叠双栏原生图/表/PDF 裁图、结构化讲稿、两轮 PDF 溢出 `fixfit` 与 `slide-diff-report.md`（2/2 单元测试通过）。
