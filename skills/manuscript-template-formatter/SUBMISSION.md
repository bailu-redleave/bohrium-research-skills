# Submission Summary — `manuscript-template-formatter` (`v2.0.0`)

- **Target Challenge**: `challenge-96263d10` — Formatting Academic Manuscripts to Match a Template (学术格式与模板适配)
- **Architecture**: Zero-dependency Python 3.9+ engine (`scripts/format_engine.py`, `scripts/core_guardrails.py`) supporting `.md`/`.txt`/`.tex`/`.docx` manuscript & template inspection, pure-stdlib openable OpenXML `.docx` generation using supplied **`Liberation Serif`** (per organizer template font revision 3), automatic headless LibreOffice PDF/PNG preview rendering when available, 100% literal numeric preservation (`check_literal_numbers_preserved`), content-truncation & cross-reference checks, and standalone `verify_formatting.py`.
- **Verification**: Clean-room 14-gate `preflight_skill.py`, E2E unit tests (`tests/test_workflow.py` including dynamic `.docx` round-trip verification), and 6-probe guardrail ablation (`benchmarks/run_ablation.py`).

- **v2.0.0 升级**：默认非阻断构建避免硬中断，保持 Liberation Serif rev3 真 OOXML `.docx` + LibreOffice 预览 + 数值零漂移校验。
