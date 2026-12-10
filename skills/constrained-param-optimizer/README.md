# Constrained Parameter Optimizer (`constrained-param-optimizer` v1.0.0)

Zero-dependency Python 3.9+ skill for bounded experimental parameter optimization under explicit prospective resource/price/booking contracts, comparing 3 versioned candidate plans (`v1/v2/v3`) with real arithmetic, finite parameter domains, confounder-mapped controls, and executable stop-loss fallbacks.

## Quickstart

```bash
python3 scripts/plan_gen_engine.py init --case examples/minimal-demo/sample-case.json --input examples/minimal-demo --work /tmp/cpo_work --output /tmp/cpo_out
python3 tests/test_workflow.py
python3 benchmarks/run_ablation.py
```
