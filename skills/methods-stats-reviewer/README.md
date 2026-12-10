# Research Methods & Statistics Reviewer (`methods-stats-reviewer` v1.0.0)

Zero-dependency Python 3.9+ skill for full-text research design, variable definition, statistical methodology, sample-size/power, and result-reporting review with dual-anchor quote grounding and substantive-vs-reporting-vs-normative classification (no forced/planted defect verdicts).

## Quickstart

```bash
python3 scripts/quality_review_engine.py init --case examples/minimal-demo/sample-case.json --input examples/minimal-demo --work /tmp/msr_work --output /tmp/msr_out
python3 tests/test_workflow.py
python3 benchmarks/run_ablation.py
```
