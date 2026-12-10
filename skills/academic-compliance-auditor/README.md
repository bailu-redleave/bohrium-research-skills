# Academic Compliance & Normativity Auditor (`academic-compliance-auditor` v1.0.0)

Zero-dependency Python 3.9+ skill for full-text academic normativity, ethics/IRB, COI/funding disclosure, data/code availability, reporting-guideline compliance, and authorship/citation integrity auditing with dual-anchor quote grounding and zero forced/planted defect verdicts.

## Quickstart

```bash
python3 scripts/quality_review_engine.py init --case examples/minimal-demo/sample-case.json --input examples/minimal-demo --work /tmp/aca_work --output /tmp/aca_out
python3 tests/test_workflow.py
python3 benchmarks/run_ablation.py
```
