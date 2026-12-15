# Reviewer Guide — `scientific-data-cleaner` v1.1.0

## Architecture Overview

| Component | Purpose |
|---|---|
| `SKILL.md` | Agent 2-command execution protocol (`init` -> declarative rule design -> `build`) |
| `scripts/clean_engine.py` | Pure stdlib minimal-core engine: byte/encoding/zero-width/mojibake/cell profiling, deterministic inline & paired `unit_column` conversion (synchronized with `target_unit`), non-guessing ISO-8601 `role: "date"` normalization, `BDL`/`BQL`/`<LOD`/`ND` tagging, cleaned CSV writer (+ optional `cleaned_table.csv` mirror), zero-drift post-clean re-read statistics, `cleaning-audit-log.csv/.json`, `reproduce_clean.py` generator, and 9 deterministic guardrails |
| `scripts/core_guardrails.py` | Shared strict JSON I/O, SHA-256 helpers, non-overwriting early partial checkpoint, strict `output_contract` (`properties` & `required_fields`) adapter & validator |
| `references/domain-rules.md` | Missing-value taxonomy (`true_zero` vs `missing_entry`/`invalid_sentinel`/`not_detected`/`below_LOD`), encoding/date/unit conversion, deduplication, and physical QC policies |
| `assets/clean-spec-template.json` | Reusable declarative `clean-spec.json` template |
| `examples/minimal-demo/` | Synthetic dirty published aggregate table with UTF-8 BOM, mojibake `Âµg/mL`, full-width digits, `-999` sentinel, `<LOD`, true `0`, mixed `mg/L` vs `ug/L` units, physical outlier, and case/space near-duplicate primary key + data dictionary |
| `tests/` | Strict E2E verification (`test_workflow.py` + `test_v11_minimal_core.py`) covering zero imputation, true-zero + unmapped unit, paired unit sync, `BDL`, UTF-16, ISO/ambiguous dates, input immutability, and live `reproduce_clean.py` CLI |
| `benchmarks/run_ablation.py` | 6 adversarial probes confirming guardrail detection |

## Independent Verification Checklist

1. Run `python3 -B -m unittest discover -s tests -v` — verifies strict `init -> build -> reproduce_clean.py` pass with zero `.pyc` leakage.
2. Run `python3 -B benchmarks/run_ablation.py` — confirms 6/6 adversarial probes trigger exact expected warnings.
3. Inspect `/app/output/cleaning-audit-log.csv`, `cleaning-audit-log.json`, and `/app/output/cleaned/*_cleaned.csv` — verifies cell-level provenance and exact numeric identity with `data-quality-report.md`.
