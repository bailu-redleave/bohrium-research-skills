# `study-quality-assessor` (`v1.0.0`)

Evidence-anchored literature study quality appraisal, 4-level bias classification, deterministic threshold grading, honest abstention, and human-review adjudication for scientific documents and local metadata/reference-graph snapshots.

## Key Capabilities

- **4 Mandatory Quality Dimensions**: Enforces coverage of `study_design`, `evidence_sufficiency`, `bias_risk`, and `reporting_completeness`, paired with explicit `study_type`.
- **Strict 4-Level Bias Taxonomy**: Distinguishes `explicitly_present`, `possibly_present`, `no_indication`, and `insufficient_evidence` — blocking fabricated "passes" on abstract-only or unreadable sources.
- **Sentence/Table-Level Verbatim Grounding**: Verifies every non-abstained judgment against `/input/` files via 5-level lossless quote matching (`snap_quote_5level`) with explicit page/section/table `locator`.
- **Explainable Deterministic Overall Grades**: Recomputes `overall_grade` from item-level ratings using transparent threshold rules (`abstained_insufficient_evidence`, `critical_or_ungradable`, `low`, `moderate`, `high`) and requires explicit `grade_rationale`.
- **Human-Review Adjudication Hooks**: Emits structured `human_review_hooks[]` capturing disagreement triggers, reviewer override slots, adjudication rules, and rubric feedback actions.
- **Standalone Verification CLI**: Emits `verify_study_quality.py` to independently audit dimension coverage, bias enums, threshold grade closure, quote presence, and SHA-256 input immutability.

## Directory Layout

- `SKILL.md` — Operational instructions for the agent
- `scripts/quality_eval_engine.py` — Pure-stdlib 2-step engine (`init`, `build --strict`)
- `scripts/core_guardrails.py` — Lossless quote snapping, contract adaptation, atomic LF I/O
- `references/domain-rules.md` — Dimension checkpoints, bias taxonomy, deterministic grading thresholds, and source-bound scope rules
- `assets/appraisal-spec-template.json` — Reusable JSON template
- `examples/minimal-demo/` — Self-contained 2-study demo (1 full-text local paper + 1 abstract/metadata-only Crossref snapshot)
- `benchmarks/run_ablation.py` & `benchmarks/BENCHMARK.md` — 6 deterministic adversarial guardrail probes
- `tests/test_workflow.py` — End-to-end integration test (`init -> build --strict -> verify_study_quality.py`)

## Quick Verification

```bash
python3 tests/test_workflow.py
python3 benchmarks/run_ablation.py
```
