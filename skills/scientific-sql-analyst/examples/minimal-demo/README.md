# Minimal Demo — Scientific SQL & Cross-Table Analysis

Synthetic 2-table 1-to-many schema (`samples.csv`, `measurements.csv`, `data-dictionary.md`) illustrating:
- Read-only SQLite execution (and real `.sqlite` DB test in `tests/test_workflow.py`)
- Coded categorical column protection (`status_code`)
- Pre-aggregated CTE join avoiding 1-to-many row inflation
- Explicit NULL counting (`COUNT(*)` vs `COUNT(strength_mpa)`)

Note: Synthetic example for unit tests only; not a formal evaluation case.
